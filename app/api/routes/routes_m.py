import logging
from typing import Optional
from fastapi import APIRouter, HTTPException, Header
from app.core.firebase import firebase_handler
from app.core.file_processor import generate_unique_filename
from app.utils.ocr_processor.ocr_processor_m import process_file
from app.utils.lab_analyzer.lab_analyzer_m import lab_analyzer
import os
from .helper_functions import has_medical_data
from pydantic import BaseModel
from datetime import datetime
from openai import OpenAI
from firebase_admin import auth, firestore
from flask import Blueprint, request, jsonify
from werkzeug.utils import secure_filename
import tempfile
import json

# Set up logging
logger = logging.getLogger(__name__)

# Initialize OpenAI client
client = OpenAI(api_key=os.getenv('OPENAI_API_KEY'))

router = APIRouter()
db = firestore.client()

class UserAction(BaseModel):
    action_type: str  # e.g., "exercise", "steps", "sleep", "diet"
    value: float  # e.g., number of steps, hours of sleep
    unit: str  # e.g., "steps", "hours", "minutes"
    timestamp: datetime
    details: Optional[dict] = None  # Additional details about the action

async def verify_firebase_token(authorization: str = Header(None)) -> dict:
    """Verify Firebase ID token from Authorization header"""
    if not authorization or not authorization.startswith('Bearer '):
        raise HTTPException(status_code=401, detail="No valid authorization token provided")
    
    try:
        token = authorization.split(' ')[1]
        # Verify the ID token
        decoded_token = auth.verify_id_token(token)
        return decoded_token
    except Exception as e:
        raise HTTPException(status_code=401, detail=f"Invalid token: {str(e)}")

async def analyze_action_impact(user_id: str, action: UserAction, medical_data: dict) -> dict:
    """Analyze the potential impact of user actions on their health metrics using GPT-4."""
    try:
        # Prepare the prompt for GPT
        system_prompt = """You are a healthcare expert. Based on the specific action value and current medical data:
        1. Identify specific metrics that will be most impacted
        2. Provide a clear, quantifiable improvement prediction
        3. Response format should look like this: "Your {action_value} {unit} will help improve {specific_metric} by {quantifiable_amount}."
        """
        
        user_prompt = f"""
        Current Action: {action.action_type} - {action.value} {action.unit}
        Current Medical Stats: {medical_data}
        
        Example Response: "Your 8000 steps will help reduce blood pressure by 2-3 mmHg."
        Your response for this specific case:"""

        response = client.chat.completions.create(
            model="gpt-4",
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt}
            ],
            max_tokens=40,
            temperature=0.5
        )
        
        analysis = response.choices[0].message.content.strip()
        
        return {
            "action": action.dict(),
            "analysis": analysis,
            "timestamp": datetime.now().isoformat()
        }
        
    except Exception as e:
        logger.error(f"Error in action impact analysis: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Analysis failed: {str(e)}")

routes_blueprint = Blueprint('routes', __name__)

@routes_blueprint.route('/upload', methods=['POST'])
async def upload_files():
    # Initialize response data structure
    response_data = {
        "user_id": None,
        "total_files": 0,
        "medical_files": [],
        "skipped_files": [],
        "files": [],
        "analysis": None,
        "message": None
    }

    # Get authorization header
    auth_header = request.headers.get('Authorization')
    if not auth_header:
        return jsonify({"error": "No authorization header"}), 401

    try:
        # Verify Firebase token
        token = auth_header.split(' ')[1]
        decoded_token = auth.verify_id_token(token)
        user_id = decoded_token['uid']
        response_data["user_id"] = user_id

        # Check if files were uploaded
        if 'files' not in request.files:
            return jsonify({"error": "No files uploaded"}), 400

        files = request.files.getlist('files')
        response_data["total_files"] = len(files)

        combined_text = []
        cloud_paths = []
        medical_files = []
        skipped_files = []

        for file in files:
            if not file or not file.filename:
                continue

            try:
                # Create temporary file
                temp_dir = tempfile.mkdtemp()
                temp_path = os.path.join(temp_dir, secure_filename(file.filename))
                file.save(temp_path)

                # Process file with OCR
                ocr_result = await process_file(temp_path)

                # Extract text
                extracted_text = ""
                if isinstance(ocr_result, dict) and "text" in ocr_result:
                    extracted_text = ocr_result["text"]

                if extracted_text:
                    # Check if file contains medical data
                    if await has_medical_data(extracted_text):
                        combined_text.append(extracted_text)
                        
                        # Generate unique filename
                        unique_filename = generate_unique_filename(file.filename)
                        
                        # Upload to Firebase Storage
                        cloud_path = f"uploads/{user_id}/{unique_filename}"
                        download_url = firebase_handler.upload_file(temp_path, cloud_path)
                        
                        # Store document info in Firestore
                        doc_ref = db.collection('users').document(user_id).collection('documents').add({
                            'filename': file.filename,
                            'savedAs': unique_filename,
                            'uploadDate': firestore.SERVER_TIMESTAMP,
                            'extractedText': extracted_text,
                            'storageUrl': download_url,
                            'status': 'processed'
                        })
                        
                        file_info = {
                            "filename": file.filename,
                            "saved_as": unique_filename,
                            "storage_url": download_url,
                            "doc_id": doc_ref.id
                        }
                        cloud_paths.append(file_info)
                        medical_files.append(file.filename)
                    else:
                        skipped_files.append(file.filename)
            except Exception as e:
                logger.error(f"Error processing file {file.filename}: {str(e)}")
                skipped_files.append(file.filename)
            finally:
                # Clean up temporary files
                if temp_path and os.path.exists(temp_path):
                    os.remove(temp_path)
                if temp_dir and os.path.exists(temp_dir):
                    os.rmdir(temp_dir)

        # Update response data with results
        response_data["medical_files"] = medical_files
        response_data["skipped_files"] = skipped_files
        response_data["files"] = cloud_paths

        # Analyze the combined text if medical data was found
        if combined_text:
            logger.info("Medical data found, starting analysis")
            merged_text = "\n\n=== Next Document ===\n\n".join(combined_text)
            logger.info("Calling lab_analyzer.analyze_text")
            analysis_result = lab_analyzer.analyze_text(merged_text)
            logger.info(f"Analysis result received: {analysis_result}")
            
            # Store lab results in Firestore if analysis was successful
            if analysis_result.get("status") == "success":
                try:
                    logger.info("Analysis successful, preparing to store lab results")
                    new_lab_data = analysis_result.get("analysis", {})
                    
                    # Get the latest lab results document
                    lab_results_ref = db.collection('users').document(user_id).collection('labResults')\
                        .order_by('uploadDate', direction=firestore.Query.DESCENDING).limit(1)
                    
                    lab_docs = lab_results_ref.get()
                    
                    if len(list(lab_docs)) > 0:
                        # Update existing document
                        latest_doc = list(lab_docs)[0]
                        existing_data = latest_doc.to_dict()
                        
                        # Update test results
                        existing_tests = {test.get('name'): test for test in existing_data.get('testResults', [])}
                        new_tests = {test.get('name'): test for test in new_lab_data.get('test_results', [])}
                        
                        # Merge test results, preferring newer values
                        merged_tests = {**existing_tests, **new_tests}
                        
                        # Only call ArrayUnion if medical_files is not empty
                        update_data = {
                            'testResults': list(merged_tests.values()),
                            'abnormalValues': new_lab_data.get('abnormal_values', []),
                            'vitalSigns': new_lab_data.get('vital_signs', []),
                            'summary': new_lab_data.get('summary', []),
                            'lastUpdated': firestore.SERVER_TIMESTAMP,
                        }
                        
                        # Only add sourceDocuments if medical_files is not empty
                        if medical_files:
                            update_data['sourceDocuments'] = firestore.ArrayUnion(medical_files)
                        
                        latest_doc.reference.update(update_data)
                        logger.info("Updated existing lab results document")
                        lab_ref = latest_doc.reference
                    else:
                        # Create new document if none exists
                        lab_result_data = {
                            'uploadDate': firestore.SERVER_TIMESTAMP,
                            'sourceDocuments': medical_files,
                            'testResults': new_lab_data.get('test_results', []),
                            'abnormalValues': new_lab_data.get('abnormal_values', []),
                            'vitalSigns': new_lab_data.get('vital_signs', []),
                            'summary': new_lab_data.get('summary', []),
                            'status': 'processed'
                        }
                        lab_ref = db.collection('users').document(user_id).collection('labResults').add(lab_result_data)
                        logger.info("Created new lab results document")
                    
                    # Update the analysis result with the document reference
                    analysis_result["lab_result_id"] = lab_ref.id
                except Exception as e:
                    logger.error(f"Error storing lab results: {str(e)}")
                    analysis_result["lab_storage_error"] = str(e)
            else:
                logger.warning(f"Analysis not successful. Status: {analysis_result.get('status')}")
            
            response_data["analysis"] = analysis_result
            response_data["message"] = "Files processed successfully with medical data analysis"

        else:
            response_data["message"] = "No medical data found in the uploaded files"
            response_data["analysis"] = {
                "status": "success",
                "message": "No medical data found to analyze",
                "analysis": {
                    "test_results": [],
                    "abnormal_values": [],
                    "vital_signs": [],
                    "summary": []
                }
            }

        return jsonify(response_data), 200

    except Exception as e:
        logger.error(f"Error in upload_files: {str(e)}")
        return jsonify({"error": str(e)}), 500

@routes_blueprint.route('/files/<user_id>', methods=['GET'])
def list_files(user_id):
    try:
        # Get authorization header
        authorization = request.headers.get('Authorization')
        if not authorization or not authorization.startswith('Bearer '):
            return jsonify({'error': 'No valid authorization header'}), 401

        # Verify Firebase token
        token = authorization.split(' ')[1]
        try:
            decoded_token = auth.verify_id_token(token)
            if decoded_token['uid'] != user_id:
                return jsonify({'error': 'User ID mismatch'}), 403
        except Exception as e:
            return jsonify({'error': f'Invalid token: {str(e)}'}), 401

        # Get documents from Firestore
        docs = db.collection('users').document(user_id).collection('documents').stream()
        
        files = []
        for doc in docs:
            doc_data = doc.to_dict()
            doc_data['id'] = doc.id
            files.append(doc_data)

        return jsonify({'files': files}), 200

    except Exception as e:
        return jsonify({'error': f'Error listing files: {str(e)}'}), 500

@routes_blueprint.route('/lab-results/<user_id>', methods=['GET'])
def get_lab_results(user_id):
    try:
        # Get authorization header
        authorization = request.headers.get('Authorization')
        if not authorization or not authorization.startswith('Bearer '):
            return jsonify({'error': 'No valid authorization header'}), 401

        # Verify Firebase token
        token = authorization.split(' ')[1]
        try:
            decoded_token = auth.verify_id_token(token)
            if decoded_token['uid'] != user_id:
                return jsonify({'error': 'User ID mismatch'}), 403
        except Exception as e:
            return jsonify({'error': f'Invalid token: {str(e)}'}), 401

        # Get the latest lab results document
        lab_results_ref = db.collection('users').document(user_id).collection('labResults')\
            .order_by('uploadDate', direction=firestore.Query.DESCENDING).limit(1)
        
        lab_docs = lab_results_ref.get()
        
        if len(list(lab_docs)) > 0:
            # Get the latest document
            latest_doc = list(lab_docs)[0]
            lab_data = latest_doc.to_dict()
            
            return jsonify({
                'status': 'success',
                'data': {
                    'testResults': lab_data.get('testResults', []),
                    'abnormalValues': lab_data.get('abnormalValues', []),
                    'vitalSigns': lab_data.get('vitalSigns', []),
                    'summary': lab_data.get('summary', []),
                    'uploadDate': lab_data.get('uploadDate'),
                    'id': latest_doc.id
                }
            }), 200
        else:
            return jsonify({
                'status': 'success',
                'data': {
                    'testResults': [],
                    'abnormalValues': [],
                    'vitalSigns': [],
                    'summary': [],
                    'message': 'No lab results found'
                }
            }), 200

    except Exception as e:
        logger.error(f"Error fetching lab results: {str(e)}")
        return jsonify({
            'status': 'error',
            'error': f'Error fetching lab results: {str(e)}'
        }), 500

@routes_blueprint.route('/recommendations', methods=['POST'])
def get_recommendations():
    try:
        # Get authorization header
        authorization = request.headers.get('Authorization')
        if not authorization or not authorization.startswith('Bearer '):
            return jsonify({'error': 'No valid authorization header'}), 401

        # Verify Firebase token
        token = authorization.split(' ')[1]
        try:
            decoded_token = auth.verify_id_token(token)
        except Exception as e:
            return jsonify({'error': f'Invalid token: {str(e)}'}), 401

        # Get abnormal tests from request body
        abnormal_tests = request.json.get('abnormal_tests', [])
        if not abnormal_tests:
            return jsonify({'error': 'No abnormal tests provided'}), 400

        # Create prompt for GPT with all abnormal tests
        system_prompt = """You are a healthcare expert providing recommendations for improving test results. 
        For each test result that is outside normal range, provide specific, actionable recommendations.
        
        Format your response for each test exactly as follows:
        
        ===TEST NAME: [Test Name]===
        STATUS: [HIGH/LOW]
        TIMELINE: [Expected timeline for improvement]
        
        RECOMMENDATIONS:
        Physical Activity:
        - [specific exercise recommendation]
        - [another exercise recommendation if applicable]
        
        Dietary Behaviors:
        - [specific dietary recommendation]
        - [another dietary recommendation if applicable]
        
        Lifestyle Factors:
        - [specific lifestyle recommendation]
        - [another lifestyle recommendation if applicable]
        
        ===END TEST==="""

        # Format tests info
        tests_info = []
        for test in abnormal_tests:
            tests_info.append(f"""
            Test Name: {test['name']}
            Current Value: {test['current']} {test.get('units', '')}
            Normal Range: {test['range']}
            Status: {test['status']}""")

        test_info_comp = '\n---\n'.join(tests_info)
        user_prompt = f"""Analyze and provide recommendations for the following test results:
        {test_info_comp}
        
        Provide specific, actionable recommendations for each test following the exact format specified."""

        # Get response from GPT
        response = client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt}
            ],
            temperature=0.7
        )
        
        response_text = response.choices[0].message.content
        
        # Process response
        test_sections = response_text.split('===TEST NAME:')
        recommendations_dict = {}
        
        for section in test_sections[1:]:
            try:
                test_name = section.split('===')[0].strip()
                matching_test = next((test for test in abnormal_tests 
                                   if test['name'].lower() in test_name.lower()), None)
                
                if matching_test:
                    result = {
                        "status": matching_test['status'],
                        "actions": [],
                        "timeline": "2-4 weeks for noticeable improvement",
                        "current": matching_test['current'],
                        "target_range": matching_test['range']
                    }
                    
                    if 'TIMELINE:' in section:
                        timeline = section.split('TIMELINE:')[1].split('\n')[0].strip()
                        result['timeline'] = timeline
                    
                    categories = ['Physical Activity:', 'Dietary Behaviors:', 'Lifestyle Factors:']
                    current_category = None
                    
                    for line in section.split('\n'):
                        line = line.strip()
                        if line in categories:
                            current_category = line[:-1]
                        elif line.startswith('-') and current_category:
                            action = line[1:].strip()
                            if action:
                                result['actions'].append({
                                    "category": current_category,
                                    "action": action,
                                    "impact": "Helps improve test values"
                                })
                    
                    recommendations_dict[matching_test['name']] = result
            
            except Exception as section_error:
                logger.error(f"Error processing section: {str(section_error)}")
                continue
        
        return jsonify({
            'status': 'success',
            'data': recommendations_dict
        }), 200

    except Exception as e:
        logger.error(f"Error getting recommendations: {str(e)}")
        return jsonify({
            'status': 'error',
            'error': str(e)
        }), 500

@routes_blueprint.route('/generate-questions/<user_id>', methods=['GET'])
def generate_questions(user_id):
    try:
        # Get authorization header
        authorization = request.headers.get('Authorization')
        if not authorization or not authorization.startswith('Bearer '):
            return jsonify({'error': 'No valid authorization header'}), 401

        # Verify Firebase token
        token = authorization.split(' ')[1]
        try:
            decoded_token = auth.verify_id_token(token)
            if decoded_token['uid'] != user_id:
                return jsonify({'error': 'User ID mismatch'}), 403
        except Exception as e:
            return jsonify({'error': f'Invalid token: {str(e)}'}), 401

        # Get all documents from Firestore
        docs = db.collection('users').document(user_id).collection('documents')\
            .order_by('uploadDate', direction=firestore.Query.DESCENDING).stream()
        
        all_medical_texts = []
        doc_ids = []
        
        for doc in docs:
            doc_data = doc.to_dict()
            extracted_text = doc_data.get('extractedText', '')
            if extracted_text:
                all_medical_texts.append(extracted_text)
                doc_ids.append(doc.id)

        if not all_medical_texts:
            return jsonify({
                'status': 'success',
                'data': {
                    'questions': [],
                    'message': 'No medical documents found'
                }
            }), 200

        # Combine all medical texts with document separators
        combined_medical_text = "\n\n=== Next Document ===\n\n".join(all_medical_texts)

        # System prompt for GPT
        system_prompt = """You are an expert medical assistant helping patients prepare questions for their healthcare visits. 
        Generate questions from the PATIENT'S PERSPECTIVE based on their medical records. The questions should help patients 
        better understand their condition and get the most out of their healthcare visit.

        Important Guidelines:
        1. Write questions in FIRST PERSON (using "I", "my", "me") from the patient's perspective
        2. Focus on helping patients understand their:
           - Test results and what they mean
           - Symptoms and conditions
           - Medications and side effects
           - Treatment plans and follow-ups
           - Lifestyle changes and recommendations
        3. Make questions clear and easy to understand
        4. Avoid medical jargon or explain it when necessary
        5. Context must explain the specific finding or observation that prompted the question

        Examples of good context formatting:
        ❌ "Based on your recent visit"
        ✅ "Recent visit reported ongoing headaches and high blood pressure readings of 140/90 mmHg"
        ❌ "Due to medication changes"
        ✅ "New prescription for lisinopril 10mg daily was added to manage blood pressure"
        ❌ "For follow-up care"
        ✅ "Previous visit recommended follow-up imaging for the lung nodule found on chest X-ray"

        Format the response as a JSON object with:
        {
            "questions": [
                {
                    "question": "Clear, first-person question from patient's perspective",
                    "category": "Lab Results/Symptoms/Medications/Treatment Follow-up",
                    "context": "Specific medical finding, observation, or recommendation that prompted this question",
                    "priority": "High/Medium/Low based on medical significance"
                }
            ]
        }"""

        # Get questions from GPT
        questions_response = client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": f"Generate personalized questions based on these medical records:\n\n{combined_medical_text}"}
            ],
            response_format={"type": "json_object"},
            temperature=0.7
        )
        
        questions_data = json.loads(questions_response.choices[0].message.content)
        
        # Store questions in Firestore with reference to all source documents
        questions_doc = {
            'questions': questions_data['questions'],
            'generatedAt': firestore.SERVER_TIMESTAMP,
            'sourceDocuments': doc_ids,  # Store references to all source documents
            'sourceText': combined_medical_text
        }
        
        # Store in a separate questions collection
        doc_ref = db.collection('users').document(user_id).collection('generatedQuestions').document()
        doc_ref.set(questions_doc)
        
        return jsonify({
            'status': 'success',
            'data': {
                'questions': questions_data['questions'],
                'questionId': doc_ref.id,
                'sourceDocuments': doc_ids
            }
        }), 200

    except Exception as e:
        logger.error(f"Error generating questions: {str(e)}")
        return jsonify({
            'status': 'error',
            'error': str(e)
        }), 500
