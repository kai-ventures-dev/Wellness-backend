import logging
from app.core.firebase import firebase_handler
from app.core.file_processor import generate_unique_filename
from app.utils.ocr_processor.ocr_processor_m import process_file
from app.utils.lab_analyzer.lab_analyzer_m import lab_analyzer
import os
from .helper_functions import has_medical_data
from openai import OpenAI
from firebase_admin import auth, firestore
from flask import Blueprint, request, jsonify
from werkzeug.utils import secure_filename
import tempfile
import json
import uuid
from datetime import datetime, timezone
from .services.guest_services import generate_ai_response
from .models.chat_models import ChatSession
import re
from app.api.routes.models.activity_models import ActivitySession

logger = logging.getLogger(__name__)

client = OpenAI(api_key=os.getenv('OPENAI_API_KEY'))

db = firestore.client()

routes_blueprint = Blueprint('routes', __name__)

@routes_blueprint.route('/upload', methods=['POST'])
async def upload_files():
    response_data = {
        "user_id": None,
        "total_files": 0,
        "medical_files": [],
        "skipped_files": [],
        "files": [],
        "analysis": None,
        "message": None,
        "file_details": []
    }

    auth_header = request.headers.get('Authorization')
    if not auth_header:
        return jsonify({"error": "No authorization header"}), 401

    try:
        token = auth_header.split(' ')[1]
        decoded_token = auth.verify_id_token(token)
        user_id = decoded_token['uid']
        response_data["user_id"] = user_id

        if 'files' not in request.files:
            return jsonify({"error": "No files uploaded"}), 400

        # Get custom prompt if provided
        custom_prompt = None
        if request.form and 'custom_prompt' in request.form:
            custom_prompt = request.form.get('custom_prompt')
            logger.info(f"Custom prompt received: {custom_prompt[:50]}...")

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
                temp_dir = tempfile.mkdtemp()
                temp_path = os.path.join(temp_dir, secure_filename(file.filename))
                file.save(temp_path)
                
                # Check file size before processing (5MB limit)
                file_size = os.path.getsize(temp_path)
                if file_size > 1 * 1024 * 1024:  # 1MB limit
                    response_data["message"] = "File is too large. Please try uploading a smaller file or splitting your document into smaller parts."
                    response_data["skipped_files"] = [file.filename]
                    return jsonify(response_data), 400
                
                ocr_result = await process_file(temp_path)

                extracted_text = ""
                if isinstance(ocr_result, dict) and "text" in ocr_result:
                    extracted_text = ocr_result["text"]

                if extracted_text:
                    if has_medical_data(extracted_text):
                        combined_text.append(extracted_text)
                        
                        unique_filename = generate_unique_filename(file.filename)
                        
                        cloud_path = f"uploads/{user_id}/{unique_filename}"
                        download_url = firebase_handler.upload_file(temp_path, cloud_path)
                        
                        doc_ref = db.collection('users').document(user_id).collection('documents').add({
                            'filename': file.filename,
                            'savedAs': unique_filename,
                            'uploadDate': firestore.SERVER_TIMESTAMP,
                            'extractedText': extracted_text,
                            'storageUrl': download_url,
                            'status': 'processed'
                        })
                        medical_files.append(file.filename)
                        
                        # Add the document ID to the response
                        response_data["file_details"].append({
                            "filename": file.filename,
                            "storageUrl": download_url,
                            "extractedText": extracted_text,
                            "documentId": doc_ref.id  # Include document ID in response
                        })
                        
                    else:
                        skipped_files.append(file.filename)
            except Exception as e:
                error_message = str(e)
                logger.error(f"Error processing file: {error_message}")
                
                # Check for Firestore size limit error
                if "longer than 1048487 bytes" in error_message:  # 1MB in bytes
                    skipped_files.append(file.filename)
                    response_data["message"] = "File is too large. Please try uploading a smaller file or splitting your document into smaller parts."
                else:
                    skipped_files.append(file.filename)
            finally:
                if temp_path and os.path.exists(temp_path):
                    try:
                       os.remove(temp_path)
                    except Exception as e:
                        print ("Errrrr",e)
                if temp_dir and os.path.exists(temp_dir):
                    os.rmdir(temp_dir)

        response_data["medical_files"] = medical_files
        response_data["skipped_files"] = skipped_files
        response_data["files"] = cloud_paths

        if combined_text:
            logger.info("Medical data found, starting analysis")
            merged_text = "\n\n=== Next Document ===\n\n".join(combined_text)
            logger.info("Calling lab_analyzer.analyze_text")
            analysis_result = lab_analyzer.analyze_text(merged_text, custom_prompt=custom_prompt)
            logger.info(f"Analysis result received: {analysis_result}")
            
            if analysis_result.get("status") == "success":
                try:
                    logger.info("Analysis successful, preparing to store lab results")
                    new_lab_data = analysis_result.get("analysis", {})
                    
                    lab_results_ref = db.collection('users').document(user_id).collection('labResults')\
                        .order_by('uploadDate', direction=firestore.Query.DESCENDING).limit(1)
                    
                    lab_docs = lab_results_ref.get()
                    
                    if len(list(lab_docs)) > 0:
                        latest_doc = list(lab_docs)[0]
                        existing_data = latest_doc.to_dict()
                        
                        existing_tests = {test.get('name'): test for test in existing_data.get('testResults', [])}
                        new_tests = {test.get('name'): test for test in new_lab_data.get('test_results', [])}
                        
                        merged_tests = {**existing_tests, **new_tests}
                        
                        update_data = {
                            'testResults': list(merged_tests.values()),
                            'abnormalValues': new_lab_data.get('abnormal_values', []),
                            'vitalSigns': new_lab_data.get('vital_signs', []),
                            'summary': new_lab_data.get('summary', []),
                            'lastUpdated': firestore.SERVER_TIMESTAMP,
                        }
                        
                        if medical_files:
                            update_data['sourceDocuments'] = firestore.ArrayUnion(medical_files)
                        
                        latest_doc.reference.update(update_data)
                        logger.info("Updated existing lab results document")
                        lab_ref = latest_doc.reference
                    else:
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
                    
                    analysis_result["lab_result_id"] = lab_ref.id
                    
                    # Generate AI response
                    bot_response = generate_ai_response(file, analysis_result)
                    
                    # Generate chart data from lab results
                    chart_data = None
                    try:
                        # Get test data from the analysis result
                        test_data = new_lab_data.get('test_results', [])
                        
                        if test_data:
                            # Process test data for chart
                            chart_data = {
                                'labels': [],
                                'values': [],
                                'references': [],
                                'inRange': [],
                                'originalValues': []
                            }

                            for test in test_data:
                                try:
                                    value_str = str(test.get('value', '0')).split()[0]
                                    if value_str.replace('.', '').replace('-', '').isdigit():
                                        value = float(value_str)
                                        range_str = test.get('range', '')
                                        
                                        # Process range string
                                        range_match = re.search(r'(\d+\.?\d*)\s*-\s*(\d+\.?\d*)', range_str)
                                        if range_match:
                                            min_val = float(range_match.group(1))
                                            max_val = float(range_match.group(2))
                                            
                                            # Determine if value is in range
                                            in_range = min_val <= value <= max_val
                                            
                                            # Add to chart data
                                            chart_data['labels'].append(test.get('name', ''))
                                            chart_data['values'].append(value)
                                            chart_data['references'].append(range_str)
                                            chart_data['inRange'].append(in_range)
                                            chart_data['originalValues'].append(value)
                                except (ValueError, AttributeError) as e:
                                    logger.warning(f"Error processing test data: {str(e)}")
                                    continue

                            # Only validate if we have data
                            if chart_data['labels']:
                                # Validate chart data before using it
                                if not all(len(chart_data[key]) == len(chart_data['labels']) for key in ['values', 'references', 'inRange', 'originalValues']):
                                    logger.error("Chart data arrays have inconsistent lengths")
                                    chart_data = None
                    except Exception as e:
                        logger.error(f"Error processing chart data: {str(e)}")
                        chart_data = None
                    
                    # Store the chat response in user's chat history
                    chat_doc = {
                        'timestamp': firestore.SERVER_TIMESTAMP,
                        'userMessage': f"[Uploaded files: {', '.join(medical_files)}]",
                        'assistantResponse': bot_response,
                        'userId': user_id,
                        'fileUpload': {
                            'files': medical_files,
                            'documentIds': [detail['documentId'] for detail in response_data['file_details']]
                        }
                    }
                    
                    # Add chart data to chat document if available
                    if chart_data and chart_data['labels']:
                        chat_doc['chartData'] = chart_data
                    
                    db.collection('users').document(user_id).collection('chatHistory').add(chat_doc)
                    
                    # Add the bot response and chart data to the response data
                    response_data["bot_response"] = bot_response
                    if chart_data and chart_data['labels']:
                        response_data["chartData"] = chart_data
                    
                    response_data["analysis"] = analysis_result
                    response_data["message"] = "Files processed successfully with medical data analysis"
                except Exception as e:
                    logger.error(f"Error storing lab results: {str(e)}")
                    analysis_result["lab_storage_error"] = str(e)
            else:
                logger.warning(f"Analysis not successful. Status: {analysis_result.get('status')}")
                response_data["analysis"] = analysis_result
                
                # Add user-friendly error message
                if analysis_result.get("type") == "file_too_large":
                    response_data["message"] = "File is too large. Please try uploading a smaller file or splitting your document into smaller parts."
                else:
                    response_data["message"] = "Analysis was not successful"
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
            # Add a generic response for non-medical files
            # response_data["bot_response"] = "No medical data found in the uploaded files. Try uploading any other file."
            response_data["bot_response"] = "I've reviewed the uploaded files but couldn't find any medical data to analyze. Please make sure to upload medical documents such as lab reports, test results, or medical records for analysis."

        return jsonify(response_data), 200

    except Exception as e:
        logger.error(f"Error in upload_files: {str(e)}")
        return jsonify({"error": str(e)}), 500

@routes_blueprint.route('/documents', methods=['GET'])
def get_user_documents():
    try:
        # Get authorization header
        authorization = request.headers.get('Authorization')
        if not authorization or not authorization.startswith('Bearer '):
            return jsonify({'error': 'No valid authorization header'}), 401

        # Verify Firebase token
        token = authorization.split(' ')[1]
        try:
            decoded_token = auth.verify_id_token(token)
            user_id = decoded_token['uid']
        except Exception as e:
            return jsonify({'error': f'Invalid token: {str(e)}'}), 401
            
        # Query all user documents ordered by upload date (newest first)
        docs = db.collection('users').document(user_id).collection('documents')\
            .order_by('uploadDate', direction=firestore.Query.DESCENDING).stream()
            
        documents = []
        for doc in docs:
            doc_data = doc.to_dict()
            # Add the document ID to each document
            doc_data['id'] = doc.id
            
            # Convert Firebase timestamp to string if needed
            upload_date = doc_data.get('uploadDate')
            date_str = None
            
            if upload_date:
                try:
                    # Convert to datetime if it has the datetime attribute
                    if hasattr(upload_date, 'datetime'):
                        date_str = upload_date.datetime().strftime('%B %d, %Y')
                    # If it's already a datetime object
                    elif hasattr(upload_date, 'strftime'):
                        date_str = upload_date.strftime('%B %d, %Y')
                    else:
                        date_str = str(upload_date)
                except Exception as e:
                    logger.error(f"Error formatting date: {str(e)}")
                    date_str = str(upload_date)
            
            # Add all needed fields for frontend display
            documents.append({
                'id': doc.id,
                'name': doc_data.get('filename', ''),
                'type': 'pdf' if doc_data.get('filename', '').lower().endswith('.pdf') else 'image',
                'date': date_str,
                'status': doc_data.get('status', 'Processed'),
                'storageUrl': doc_data.get('storageUrl', ''),
                'extractedText': doc_data.get('extractedText', '')
            })
            
        return jsonify({
            'status': 'success',
            'documents': documents
        }), 200
            
    except Exception as e:
        logger.error(f"Error fetching documents: {str(e)}")
        return jsonify({
            'status': 'error',
            'error': f'Error fetching documents: {str(e)}'
        }), 500

@routes_blueprint.route('/documents/<document_id>', methods=['DELETE'])
def delete_document(document_id):
    try:
        # Get authorization header
        authorization = request.headers.get('Authorization')
        if not authorization or not authorization.startswith('Bearer '):
            return jsonify({'error': 'No valid authorization header'}), 401

        # Verify Firebase token
        token = authorization.split(' ')[1]
        try:
            decoded_token = auth.verify_id_token(token)
            user_id = decoded_token['uid']
        except Exception as e:
            return jsonify({'error': f'Invalid token: {str(e)}'}), 401
            
        # First, query to check if document exists and belongs to user
        doc_ref = db.collection('users').document(user_id).collection('documents').document(document_id)
        doc = doc_ref.get()
        
        if not doc.exists:
            return jsonify({'error': 'Document not found or you do not have permission to delete it'}), 404
            
        # Get document data before deletion (for file storage path)
        doc_data = doc.to_dict()
        storage_url = doc_data.get('storageUrl')
        
        # Delete document from Firestore
        doc_ref.delete()
        
        # If there's a storage file associated, delete it too
        if storage_url:
            try:
                # Extract the path from the storage URL
                # This assumes URL format like: https://storage.googleapis.com/your-bucket/uploads/user_id/filename
                # Adjust parsing logic based on your actual URL format
                path = storage_url.split('uploads/')[1] if 'uploads/' in storage_url else None
                
                if path:
                    storage_path = f"uploads/{path}"
                    firebase_handler.delete_file(storage_path)
                    logger.info(f"Deleted file from storage: {storage_path}")
            except Exception as storage_error:
                logger.error(f"Error deleting file from storage: {str(storage_error)}")
                # Continue with the response even if storage deletion fails
        
        # Return success response
        return jsonify({
            'status': 'success',
            'message': 'Document deleted successfully',
            'documentId': document_id
        }), 200
            
    except Exception as e:
        logger.error(f"Error deleting document: {str(e)}")
        return jsonify({
            'status': 'error',
            'error': f'Error deleting document: {str(e)}'
        }), 500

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
        print("getting lab results for user: ", user_id)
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
        authorization = request.headers.get('Authorization')
        if not authorization or not authorization.startswith('Bearer '):
            return jsonify({'error': 'No valid authorization header'}), 401

        token = authorization.split(' ')[1]
        try:
            decoded_token = auth.verify_id_token(token)
        except Exception as e:
            return jsonify({'error': f'Invalid token: {str(e)}'}), 401

        abnormal_tests = request.json.get('abnormal_tests', [])
        if not abnormal_tests:
            return jsonify({'error': 'No abnormal tests provided'}), 400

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

        response = client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt}
            ],
            temperature=0.7
        )
        
        response_text = response.choices[0].message.content
        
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
        authorization = request.headers.get('Authorization')
        if not authorization or not authorization.startswith('Bearer '):
            return jsonify({'error': 'No valid authorization header'}), 401

        token = authorization.split(' ')[1]
        try:
            decoded_token = auth.verify_id_token(token)
            if decoded_token['uid'] != user_id:
                return jsonify({'error': 'User ID mismatch'}), 403
        except Exception as e:
            return jsonify({'error': f'Invalid token: {str(e)}'}), 401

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

        combined_medical_text = "\n\n=== Next Document ===\n\n".join(all_medical_texts)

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

@routes_blueprint.route('/upload-session', methods=['POST'])
async def upload_file_with_session():
    """Upload a file and create a session with the response"""
    auth_header = request.headers.get('Authorization')
    if not auth_header:
        return jsonify({"error": "No authorization header"}), 401

    try:
        token = auth_header.split(' ')[1]
        decoded_token = auth.verify_id_token(token)
        user_id = decoded_token['uid']

        if 'file' not in request.files:
            return jsonify({"error": "No file uploaded"}), 400

        file = request.files['file']
        if not file or not file.filename:
            return jsonify({"error": "Invalid file"}), 400

        # Get user message if provided
        user_message = request.form.get('message', '')
        custom_prompt = request.form.get('custom_prompt')
        
        # Get session ID if provided (for adding to existing session)
        existing_session_id = request.form.get('sessionId')

        # Generate unique session ID (use existing one if provided)
        if existing_session_id:
            session_id = existing_session_id
            logger.info(f"Using existing session ID: {session_id}")
        else:
            session_id = f"session_{uuid.uuid4().hex}"
            logger.info(f"Creating new session ID: {session_id}")
            
        timestamp = datetime.now(timezone.utc)

        try:
            temp_dir = tempfile.mkdtemp()
            temp_path = os.path.join(temp_dir, secure_filename(file.filename))
            file.save(temp_path)
            
            # Check file size
            file_size = os.path.getsize(temp_path)
            if file_size > 1 * 1024 * 1024:  # 1MB limit
                return jsonify({
                    "error": "File is too large. Please try uploading a smaller file.",
                    "session_id": session_id
                }), 400
            
            # Process file with OCR
            ocr_result = await process_file(temp_path)
            extracted_text = ""
            
            if isinstance(ocr_result, dict) and "text" in ocr_result:
                extracted_text = ocr_result["text"]

            if not extracted_text:
                return jsonify({
                    "error": "Could not extract text from the file",
                    "session_id": session_id
                }), 400

            if not has_medical_data(extracted_text):
                return jsonify({
                    "error": "No medical data found in the file",
                    "session_id": session_id
                }), 400

            # Generate unique filename and upload to Firebase
            unique_filename = generate_unique_filename(file.filename)
            cloud_path = f"sessions/{user_id}/{session_id}/{unique_filename}"
            download_url = firebase_handler.upload_file(temp_path, cloud_path)
            
            # Store document info
            doc_ref, doc_id = db.collection('users').document(user_id).collection('documents').add({
                'filename': file.filename,
                'savedAs': unique_filename,
                'uploadDate': firestore.SERVER_TIMESTAMP,
                'extractedText': extracted_text,
                'storageUrl': download_url,
                'status': 'processed',
                'sessionId': session_id
            })

            # Extract the actual string ID from the DocumentReference
            actual_doc_id = doc_id.id if hasattr(doc_id, 'id') else str(doc_id)

            # Analyze the extracted text
            analysis_result = lab_analyzer.analyze_text(extracted_text, custom_prompt=custom_prompt)
            
            # Debug: Check analysis_result
            logger.info(f"Analysis result type: {type(analysis_result)}")
            if isinstance(analysis_result, dict):
                logger.info(f"Analysis result keys: {list(analysis_result.keys())}")
            
            # Generate AI response
            bot_response = generate_ai_response(file, analysis_result)
            
            # Generate chart data from lab results
            chart_data = None
            try:
                # Get test data from the analysis result
                new_lab_data = analysis_result.get("analysis", {})
                test_data = new_lab_data.get('test_results', [])
                
                if test_data:
                    # Process test data for chart
                    chart_data = {
                        'labels': [],
                        'values': [],
                        'references': [],
                        'inRange': [],
                        'originalValues': []
                    }

                    for test in test_data:
                        try:
                            value_str = str(test.get('value', '0')).split()[0]
                            if value_str.replace('.', '').replace('-', '').isdigit():
                                value = float(value_str)
                                range_str = test.get('range', '')
                                
                                # Process range string
                                range_match = re.search(r'(\d+\.?\d*)\s*-\s*(\d+\.?\d*)', range_str)
                                if range_match:
                                    min_val = float(range_match.group(1))
                                    max_val = float(range_match.group(2))
                                    
                                    # Determine if value is in range
                                    in_range = min_val <= value <= max_val
                                    
                                    # Add to chart data
                                    chart_data['labels'].append(test.get('name', ''))
                                    chart_data['values'].append(value)
                                    chart_data['references'].append(range_str)
                                    chart_data['inRange'].append(in_range)
                                    chart_data['originalValues'].append(value)
                        except (ValueError, AttributeError) as e:
                            logger.warning(f"Error processing test data: {str(e)}")
                            continue

                    # Only validate if we have data
                    if chart_data['labels']:
                        # Validate chart data before using it
                        if not all(len(chart_data[key]) == len(chart_data['labels']) for key in ['values', 'references', 'inRange', 'originalValues']):
                            logger.error("Chart data arrays have inconsistent lengths")
                            chart_data = None
            except Exception as e:
                logger.error(f"Error processing chart data: {str(e)}")
                chart_data = None
            
            # Store the chat response in user's chat history
            chat_doc = {
                'timestamp': firestore.SERVER_TIMESTAMP,
                'userMessage': f"[Uploaded file: {file.filename}]",
                'assistantResponse': bot_response,
                'userId': user_id,
                'fileUpload': {
                    'filename': file.filename,
                    'documentId': actual_doc_id,
                    'storageUrl': download_url,
                    'sessionId': session_id
                },
                'sessionId': session_id
            }
            
            # Add chart data to chat document if available
            if chart_data and chart_data['labels']:
                chat_doc['chartData'] = chart_data
            
            db.collection('users').document(user_id).collection('chatHistory').add(chat_doc)

            # Create final response data
            final_response = {
                'status': 'success',
                'session_id': session_id,
                'chat_session_id': session_id,
                'response': bot_response,
                'file_info': {
                    'filename': file.filename,
                    'documentId': actual_doc_id,
                    'storageUrl': download_url
                },
                'timestamp': timestamp.isoformat()
            }
            
            # Add chart data if available
            if chart_data and chart_data['labels']:
                final_response['chartData'] = chart_data

            return jsonify(final_response), 200

        except Exception as e:
            error_message = str(e)
            logger.error(f"Error processing file: {error_message}")
            
            # Store failed session
            failed_session_data = {
                'sessionId': session_id,
                'userId': user_id,
                'timestamp': timestamp.isoformat(),
                'file': {
                    'filename': file.filename,
                    'originalName': file.filename,
                    'error': error_message
                },
                'status': 'failed',
                'error': error_message
            }
            
            session_ref = db.collection('users').document(user_id).collection('sessions').document(session_id)
            session_ref.set(failed_session_data)
            
            return jsonify({
                'error': f'Error processing file: {error_message}',
                'session_id': session_id
            }), 500

        finally:
            # Clean up temporary files
            if 'temp_path' in locals() and os.path.exists(temp_path):
                os.remove(temp_path)
            if 'temp_dir' in locals() and os.path.exists(temp_dir):
                os.rmdir(temp_dir)

    except Exception as e:
        logger.error(f"Upload session error: {str(e)}")
        return jsonify({"error": str(e)}), 500

@routes_blueprint.route('/sessions/<session_id>', methods=['GET'])
def get_session(session_id):
    """Get a specific session by ID"""
    auth_header = request.headers.get('Authorization')
    if not auth_header:
        return jsonify({"error": "No authorization header"}), 401

    try:
        token = auth_header.split(' ')[1]
        decoded_token = auth.verify_id_token(token)
        user_id = decoded_token['uid']

        # Get session from Firestore
        session_ref = db.collection('users').document(user_id).collection('sessions').document(session_id)
        session_doc = session_ref.get()

        if not session_doc.exists:
            return jsonify({"error": "Session not found"}), 404

        session_data = session_doc.to_dict()
        return jsonify({
            'status': 'success',
            'session': session_data
        }), 200

    except Exception as e:
        logger.error(f"Get session error: {str(e)}")
        return jsonify({"error": str(e)}), 500

@routes_blueprint.route('/sessions', methods=['GET'])
def get_user_sessions():
    """Get all sessions for a user"""
    auth_header = request.headers.get('Authorization')
    if not auth_header:
        return jsonify({"error": "No authorization header"}), 401

    try:
        token = auth_header.split(' ')[1]
        decoded_token = auth.verify_id_token(token)
        user_id = decoded_token['uid']

        # Get all sessions for the user
        sessions_ref = db.collection('users').document(user_id).collection('sessions')
        sessions_docs = sessions_ref.order_by('timestamp', direction=firestore.Query.DESCENDING).get()

        sessions = []
        for doc in sessions_docs:
            session_data = doc.to_dict()
            sessions.append(session_data)

        return jsonify({
            'status': 'success',
            'sessions': sessions
        }), 200

    except Exception as e:
        logger.error(f"Get sessions error: {str(e)}")
        return jsonify({"error": str(e)}), 500

@routes_blueprint.route('/sessions/<session_id>', methods=['DELETE'])
def delete_session(session_id):
    """Delete a specific session"""
    auth_header = request.headers.get('Authorization')
    if not auth_header:
        return jsonify({"error": "No authorization header"}), 401

    try:
        token = auth_header.split(' ')[1]
        decoded_token = auth.verify_id_token(token)
        user_id = decoded_token['uid']

        # Delete session from Firestore
        session_ref = db.collection('users').document(user_id).collection('sessions').document(session_id)
        session_doc = session_ref.get()

        if not session_doc.exists:
            return jsonify({"error": "Session not found"}), 404

        # Delete the session
        session_ref.delete()

        return jsonify({
            'status': 'success',
            'message': 'Session deleted successfully'
        }), 200

    except Exception as e:
        logger.error(f"Delete session error: {str(e)}")
        return jsonify({"error": str(e)}), 500

@routes_blueprint.route('/chart-data/<user_id>/<message_id>', methods=['GET'])
def get_chart_data(user_id, message_id):
    try:
        # Verify authorization
        authorization = request.headers.get('Authorization')
        if not authorization or not authorization.startswith('Bearer '):
            return jsonify({'error': 'No valid authorization header'}), 401

        token = authorization.split(' ')[1]
        try:
            decoded_token = auth.verify_id_token(token)
            if decoded_token['uid'] != user_id:
                return jsonify({'error': 'User ID mismatch'}), 403
        except Exception as e:
            return jsonify({'error': f'Invalid token: {str(e)}'}), 401

        # Get the specific chat message
        chat_doc = db.collection('users').document(user_id)\
            .collection('chatHistory').document(message_id).get()
        
        if not chat_doc.exists:
            return jsonify({
                'status': 'error',
                'error': 'Message not found'
            }), 404

        chat_data = chat_doc.to_dict()
        chart_data = chat_data.get('chartData')

        if not chart_data:
            return jsonify({
                'status': 'error',
                'error': 'No chart data available for this message'
            }), 404

        return jsonify({
            'status': 'success',
            'data': chart_data
        }), 200

    except Exception as e:
        logger.error(f"Error fetching chart data: {str(e)}")
        return jsonify({
            'status': 'error',
            'error': str(e)
        }), 500

@routes_blueprint.route('/chat-history/<user_id>', methods=['GET'])
def get_chat_history(user_id):
    try:
        # Verify authorization
        authorization = request.headers.get('Authorization')
        if not authorization or not authorization.startswith('Bearer '):
            return jsonify({'error': 'No valid authorization header'}), 401

        token = authorization.split(' ')[1]
        try:
            decoded_token = auth.verify_id_token(token)
            if decoded_token['uid'] != user_id:
                return jsonify({'error': 'User ID mismatch'}), 403
        except Exception as e:
            return jsonify({'error': f'Invalid token: {str(e)}'}), 401

        # Get user's documents first
        docs = db.collection('users').document(user_id).collection('documents')\
            .order_by('uploadDate', direction=firestore.Query.DESCENDING)\
            .stream()
        
        available_documents = {}
        for doc in docs:
            doc_data = doc.to_dict()
            available_documents[doc.id] = {
                'filename': doc_data.get('filename', ''),
                'uploadDate': doc_data.get('uploadDate'),
                'storageUrl': doc_data.get('storageUrl', '')
            }

        # Get chat history
        chat_docs = db.collection('users').document(user_id).collection('chatHistory')\
            .order_by('timestamp', direction=firestore.Query.ASCENDING)\
            .limit(50)\
            .stream()

        chat_history = []
        for doc in chat_docs:
            chat_data = doc.to_dict()
            timestamp = chat_data.get('timestamp')
            if timestamp:
                timestamp = timestamp.strftime('%Y-%m-%d %H:%M:%S') if hasattr(timestamp, 'strftime') else None
            
            # Include chart data in history entry
            history_entry = {
                'id': doc.id,
                'userMessage': chat_data.get('userMessage', ''),
                'assistantResponse': chat_data.get('assistantResponse', ''),
                'timestamp': timestamp,
                'hasDocuments': chat_data.get('hasDocuments', False),
                'fileContext': chat_data.get('fileContext', {}),
                'chartData': chat_data.get('chartData', None)  # Include chart data
            }
            chat_history.append(history_entry)

        return jsonify({
            'status': 'success',
            'data': {
                'history': chat_history,
                'hasDocuments': bool(available_documents),
                'availableDocuments': list(available_documents.values())
            }
        }), 200

    except Exception as e:
        logger.error(f"Error fetching chat history: {str(e)}")
        return jsonify({
            'status': 'error',
            'error': str(e)
        }), 500

@routes_blueprint.route('/activity-sessions/', methods=['POST'])
def create_activity_session():
    data = request.get_json()
    user_id = data['user_id']
    activity_type = data['activity_type']
    title = data.get('title')
    original_session_id = data.get('original_session_id')

    print(f"[DEBUG] Creating activity session for user: {user_id}, activity: {activity_type}, title: {title}, original_session_id: {original_session_id}")

    session_id = ActivitySession.create_session(user_id, activity_type, title)
    print(f"[DEBUG] Created activity session with ID: {session_id}")

    # Copy messages from original session if provided, but only if not already present
    if original_session_id:
        session_ref = db.collection('activity_sessions').document(session_id)
        session_doc = session_ref.get()
        existing_data = session_doc.to_dict() if session_doc.exists else {}
        # Only copy if 'messages' is not present or is empty
        if ('messages' not in existing_data) or (not existing_data['messages']):
            # Try root-level chat_sessions first
            original_session_ref = db.collection('chat_sessions').document(original_session_id)
            original_session = original_session_ref.get()
            print(f"[DEBUG] Root-level chat_sessions exists: {original_session.exists}")
            if not original_session.exists:
                # Try under users/{user_id}/chat_sessions
                original_session_ref = db.collection('users').document(user_id).collection('chat_sessions').document(original_session_id)
                original_session = original_session_ref.get()
                print(f"[DEBUG] users/{{user_id}}/chat_sessions exists: {original_session.exists}")
            if original_session.exists:
                # Fetch messages from subcollection
                messages = []
                messages_collection = original_session_ref.collection('messages').order_by('timestamp').stream()
                for msg_doc in messages_collection:
                    msg_data = msg_doc.to_dict()
                    messages.append(msg_data)
                print(f"[DEBUG] Copying {len(messages)} messages to activity session (from subcollection)")
                session_ref.update({'messages': messages})
            else:
                print("[DEBUG] Original session not found in chat_sessions collection (root or under user)")
        else:
            print("[DEBUG] Activity session already has messages, not overwriting.")

    return jsonify({"session_id": session_id})

@routes_blueprint.route('/activity-sessions/<user_id>', methods=['GET'])
def get_user_activity_sessions(user_id):
    sessions = ActivitySession.get_user_sessions(user_id)
    return jsonify(sessions)

@routes_blueprint.route('/activity-session/<session_id>', methods=['GET'])
def get_activity_session(session_id):
    session = ActivitySession.get_session(session_id)
    if not session:
        return jsonify({"error": "Activity session not found"}), 404
    return jsonify(session)

@routes_blueprint.route('/activity-session/<session_id>', methods=['DELETE'])
def delete_activity_session(session_id):
    ActivitySession.delete_session(session_id)
    return jsonify({"detail": "Activity session deleted"})

@routes_blueprint.route('/activity-sessions/<user_id>', methods=['DELETE'])
def delete_user_activity_sessions(user_id):
    ActivitySession.delete_user_sessions(user_id)
    return jsonify({"detail": "All activity sessions for user deleted"})