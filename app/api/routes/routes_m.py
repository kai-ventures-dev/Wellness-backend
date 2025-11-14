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
from .services.guest_services import generate_ai_response
import re
from app.config import FILE_SIZE_LIMIT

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

    auth_header = request.headers.get('Authorization', '')
    if not auth_header.startswith('Bearer '):
        return jsonify({"error": "Missing Bearer token"}), 401

    try:
        token = auth_header.split(' ', 1)[1]
        decoded_token = auth.verify_id_token(token)
        user_id = decoded_token['uid']
        response_data["user_id"] = user_id
    except IndexError:
        return jsonify({"error": "Invalid Authorization header format"}), 401
    except Exception as e:
        return jsonify({"error": "Invalid or expired token"}), 401

    try:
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

            temp_dir = None
            temp_path = None
            
            try:
                temp_dir = tempfile.mkdtemp()
                temp_path = os.path.join(temp_dir, secure_filename(file.filename))
                file.save(temp_path)
                file.close()  # Close the uploaded file
                
                # Check file size before processing (5MB limit)
                file_size = os.path.getsize(temp_path)
                if file_size > FILE_SIZE_LIMIT:  # 5MB limit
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
                        logger.info(f"Uploading file to Firebase: {cloud_path}")
                        
                        # Create document reference first
                        doc_ref = db.collection('users').document(user_id).collection('documents').document()
                        
                        # Set initial document data
                        doc_data = {
                            'filename': file.filename,
                            'savedAs': unique_filename,
                            'uploadDate': firestore.SERVER_TIMESTAMP,
                            'extractedText': extracted_text,
                            'status': 'processing'
                        }
                        # Save document first
                        doc_ref.set(doc_data)
                        medical_files.append(file.filename)
                        
                        # Then try upload
                        download_url = firebase_handler.upload_file(temp_path, cloud_path)
                        logger.info(f"File uploaded successfully, URL: {download_url}")
                        
                        # Update with storage URL
                        doc_ref.update({
                            'storageUrl': download_url,
                            'status': 'processed'
                        })
                        
                        response_data["file_details"].append({
                            "filename": file.filename,
                            "storageUrl": download_url,
                            "extractedText": extracted_text,
                            "documentId": doc_ref.id
                        })
                    else:
                        skipped_files.append(file.filename)
            except Exception as e:
                error_message = str(e)
                logger.error(f"Error processing file: {error_message}")
                
                if "longer than 1048487 bytes" in error_message:
                    skipped_files.append(file.filename)
                    response_data["message"] = "File is too large. Please try uploading a smaller file or splitting your document into smaller parts."
                else:
                    skipped_files.append(file.filename)
            finally:
                # Close and cleanup files
                if temp_path and os.path.exists(temp_path):
                    try:
                        os.close(os.open(temp_path, os.O_RDONLY))  # Force close any remaining file handles
                        os.remove(temp_path)
                    except Exception as e:
                        logger.error(f"Error removing temporary file: {str(e)}")
                
                if temp_dir and os.path.exists(temp_dir):
                    try:
                        os.rmdir(temp_dir)
                    except Exception as e:
                        logger.error(f"Error removing temporary directory: {str(e)}")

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
                        lab_id = latest_doc.id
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
                        result = db.collection('users').document(user_id).collection('labResults').add(lab_result_data)
                        timestamp, doc_ref = result
                        lab_id = doc_ref.id
                        logger.info("Created new lab results document")
                    
                    # Don't modify the original analysis_result object to avoid JSON serialization issues
                    lab_result_id = lab_id
                    
                    # Generate AI response based on the analysis
                    bot_response = generate_ai_response(files[0], analysis_result)  # Using first file for metadata
                    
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
                    
                    db.collection('users').document(user_id).collection('chatHistory').add(chat_doc)
                    
                    # Keep existing response data and update with new data
                    response_data.update({
                        "analysis": {
                            "analysis": {
                                "test_results": new_lab_data.get('test_results', []),
                                "abnormal_values": new_lab_data.get('abnormal_values', []),
                                "vital_signs": new_lab_data.get('vital_signs', []),
                                "summary": new_lab_data.get('summary', []),
                                "loinc_reference": new_lab_data.get('loinc_reference', []),
                                "medical_images": []
                            },
                            "lab_result_id": lab_result_id,
                            "status": "success",
                            "type": "full_analysis"
                        },
                        "bot_response": bot_response,
                        "medical_files": [file.filename for file in files],  # Add all processed files to medical_files
                        "message": bot_response,  # Use bot response as message
                        "skipped_files": [],  # Clear skipped files since we processed them
                        "total_files": len(files),
                        "user_id": user_id
                    })

                except Exception as e:
                    logger.error(f"Error storing lab results: {str(e)}")
                    response_data.update({
                        "analysis": {
                            "analysis": {
                                "test_results": [],
                                "abnormal_values": [],
                                "vital_signs": [],
                                "summary": [],
                                "loinc_reference": [],
                                "medical_images": []
                            },
                            "status": "error",
                            "type": "error",
                            "error": str(e)
                        },
                        "bot_response": f"Error processing results: {str(e)}",
                        "message": f"Error processing results: {str(e)}",
                        "medical_files": [],
                        "skipped_files": [file.filename for file in files],  # Add failed files to skipped
                        "total_files": len(files)
                    })
            else:
                response_data.update({
                    "analysis": {
                        "analysis": {
                            "test_results": [],
                            "abnormal_values": [],
                            "vital_signs": [],
                            "summary": [],
                            "loinc_reference": [],
                            "medical_images": []
                        },
                        "status": "error",
                        "type": "error",
                        "error": "Analysis not successful"
                    },
                    "bot_response": "Analysis was not successful. Please try again.",
                    "message": "Analysis was not successful, Please try uploading any other file.",
                    "medical_files": [],
                    "skipped_files": [file.filename for file in files],  # Add failed files to skipped
                    "total_files": len(files)
                })
        else:
            response_data.update({
                "analysis": {
                    "analysis": {
                        "test_results": [],
                        "abnormal_values": [],
                        "vital_signs": [],
                        "summary": [],
                        "loinc_reference": [],
                        "medical_images": []
                    },
                    "status": "success",
                    "type": "no_medical_data"
                },
                "bot_response": "I've reviewed the uploaded files but couldn't find any medical data to analyze. Please make sure to upload medical documents such as lab reports, test results, or medical records for analysis.",
                "message": "No medical data found in the uploaded files",
                "medical_files": [],
                "skipped_files": [file.filename for file in files],  # Add non-medical files to skipped
                "total_files": len(files)
            })

        return jsonify(response_data), 200

    except Exception as e:
        logger.error(f"Error in upload_files: {str(e)}")
        return jsonify({
            "analysis": {
                "analysis": {
                    "test_results": [],
                    "abnormal_values": [],
                    "vital_signs": [],
                    "summary": [],
                    "loinc_reference": [],
                    "medical_images": []
                },
                "status": "error",
                "type": "error",
                "error": str(e)
            },
            "bot_response": f"An error occurred: {str(e)}",
            "file_details": [],
            "files": [],
            "medical_files": [],
            "message": str(e),
            "skipped_files": [],
            "total_files": 0,
            "user_id": user_id
        }), 500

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

@routes_blueprint.route('/get-latest-lab-data', methods=['GET'])
def get_latest_lab_data():
    auth_header = request.headers.get('Authorization', '')
    if not auth_header.startswith('Bearer '):
        return jsonify({"error": "Missing Bearer token"}), 401

    try:
        token = auth_header.split(' ', 1)[1]
        decoded_token = auth.verify_id_token(token)
        user_id = decoded_token['uid']
    except IndexError:
        return jsonify({"error": "Invalid Authorization header format"}), 401
    except Exception as e:
        return jsonify({"error": "Invalid or expired token"}), 401

    try:
        # Get limit parameter for documents (used when called from graph requests)
        limit = request.args.get('limit', '1')
        try:
            limit = int(limit)
            # Limit to reasonable bounds
            limit = max(1, min(limit, 5))  # Between 1 and 5
        except (ValueError, TypeError):
            limit = 1

        # Get the latest lab results for the user
        lab_results_ref = db.collection('users').document(user_id).collection('labResults')\
            .order_by('uploadDate', direction=firestore.Query.DESCENDING).limit(limit)
        
        lab_docs = lab_results_ref.get()
        if not lab_docs or len(list(lab_docs)) == 0:
            return jsonify({
                "analysis": {
                    "analysis": {
                        "test_results": [],
                        "abnormal_values": [],
                        "vital_signs": [],
                        "summary": [],
                        "loinc_reference": [],
                        "medical_images": []
                    },
                    "status": "success",
                    "type": "no_data"
                },
                "bot_response": "No lab results found. Please upload your medical documents for analysis.",
                "file_details": [],
                "files": [],
                "medical_files": [],
                "message": "No lab results found",
                "skipped_files": [],
                "total_files": 0,
                "user_id": user_id
            }), 200

        latest_doc = list(lab_docs)[0]
        lab_data = latest_doc.to_dict()

        # Get only the latest source document
        source_documents = lab_data.get('sourceDocuments', [])
        latest_source = source_documents[-1] if source_documents else None

        # Format the response in the same structure as file upload response
        test_results = []
        for result in lab_data.get('testResults', []):
            test_results.append({
                "name": result.get('name', ''),
                "value": result.get('value', ''),
                "units": result.get('units', ''),
                "range": result.get('range', ''),
                "status": result.get('status', 'Normal'),
                "loinc": result.get('loinc', '')
            })

        response_data = {
            "analysis": {
                "analysis": {
                    "test_results": test_results,
                    "abnormal_values": lab_data.get('abnormalValues', []),
                    "vital_signs": lab_data.get('vitalSigns', []),
                    "summary": lab_data.get('summary', []),
                    "loinc_reference": lab_data.get('loincReference', []),
                    "medical_images": []
                },
                "lab_result_id": latest_doc.id,
                "status": "success",
                "type": "full_analysis"
            },
            "bot_response": "Here are your latest lab results.",
            "file_details": [],
            "files": [],
            "medical_files": [latest_source] if latest_source else [],
            "message": "Files processed successfully with medical data analysis",
            "skipped_files": [],  # Empty array as shown in screenshot
            "total_files": 1,
            "user_id": user_id
        }

        return jsonify(response_data), 200

    except Exception as e:
        logger.error(f"Error fetching latest lab data: {str(e)}")
        return jsonify({
            "analysis": {
                "analysis": {
                    "test_results": [],
                    "abnormal_values": [],
                    "vital_signs": [],
                    "summary": [],
                    "loinc_reference": [],
                    "medical_images": []
                },
                "status": "error",
                "type": "error",
                "error": str(e)
            },
            "bot_response": f"An error occurred: {str(e)}",
            "file_details": [],
            "files": [],
            "medical_files": [],
            "message": str(e),
            "skipped_files": [],
            "total_files": 0,
            "user_id": user_id
        }), 500