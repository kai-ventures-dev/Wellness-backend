import logging
from pathlib import Path
from typing import List, Dict, Optional
from fastapi import APIRouter, UploadFile, HTTPException, Query, File, Header
from fastapi.responses import JSONResponse
from app.core.firebase import firebase_handler
from app.core.file_processor import save_temp_file, generate_unique_filename
from app.utils.validators import validate_file
from app.utils.ocr_processor.ocr_processor_m import process_file
from app.utils.lab_analyzer.lab_analyzer_m import lab_analyzer
from app.utils.ocr_processor.vital_signs_standardizer import standardize_units
import os
from .helper_functions import cleanup_temp_folder, validate_user, has_medical_data
from pydantic import BaseModel
from datetime import datetime
from openai import OpenAI
import firebase_admin
from firebase_admin import auth, firestore
from ...config import FIREBASE_CONFIG
from flask import Blueprint, request, jsonify, send_from_directory
from werkzeug.utils import secure_filename
import tempfile

# Set up logging
logger = logging.getLogger(__name__)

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
        client = OpenAI(api_key=os.getenv('OPENAI_API_KEY'))
        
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

@router.post("/track-action/{user_id}")
async def track_user_action(
    user_id: str,
    action: UserAction
):
    """Track user actions and analyze their potential health impact."""
    try:
        if not validate_user(user_id):
            raise HTTPException(
                status_code=400,
                detail="Invalid user ID format"
            )

        # Get user's recent medical data from Firebase
        # This should match the structure from the /upload endpoint
        try:
            # TODO: Replace with actual Firebase query
            # For now, using placeholder data
            medical_data = {
                "test_results": [
                    {"name": "Blood Pressure", "value": "120/80", "unit": "mmHg"},
                    {"name": "Heart Rate", "value": "72", "unit": "bpm"}
                ],
                "vital_signs": [
                    {"name": "Weight", "value": "70", "unit": "kg"},
                    {"name": "BMI", "value": "22", "unit": "kg/m2"}
                ]
            }
        except Exception as e:
            logger.error(f"Error fetching medical data: {str(e)}")
            medical_data = {}

        # Analyze the impact of this action
        analysis = await analyze_action_impact(user_id, action, medical_data)

        # TODO: Store the action in Firebase
        # For now, just returning the analysis
        
        return {
            "status": "success",
            "user_id": user_id,
            "tracked_action": action.dict(),
            "impact_analysis": analysis
        }

    except Exception as e:
        logger.error(f"Error tracking action: {str(e)}")
        raise HTTPException(
            status_code=500,
            detail=f"Failed to track action: {str(e)}"
        )

# @router.post("/upload")
# async def upload_files(
#     files: List[UploadFile] = File(..., description="Select multiple files by holding Ctrl or Shift"),
#     authorization: str = Header(None)
# ):
#     """
#     Upload and process multiple files with user authentication
#     """
#     if not files:
#         raise HTTPException(status_code=400, detail="No files were uploaded")

#     # Verify user authentication
#     try:
#         decoded_token = await verify_firebase_token(authorization)
#         user_id = decoded_token['uid']
#     except HTTPException as he:
#         raise he
#     except Exception as e:
#         raise HTTPException(status_code=401, detail=f"Authentication failed: {str(e)}")

#     temp_path = None
#     try:
#         combined_text = []
#         cloud_paths = []
#         skipped_files = []
#         medical_files = []

#         # Process all files and collect their text
#         for file in files:
#             try:
#                 logger.info(f"Processing file: {file.filename}")
                
#                 # Validate file
#                 validate_file(file)
                
#                 # Generate unique filename and save file temporarily
#                 unique_filename = generate_unique_filename(file.filename)
#                 current_user_id, temp_path = save_temp_file(file, unique_filename, user_id)
                
#                 try:
#                     # Process file with OCR
#                     ocr_result = await process_file(str(temp_path))

#                     # Extract text from OCR result
#                     extracted_text = ""
#                     if isinstance(ocr_result, dict) and "text" in ocr_result:
#                         extracted_text = ocr_result["text"]

#                     if extracted_text:
#                         # Check if the file contains medical data
#                         if await has_medical_data(extracted_text):
#                             if "TYPE: TEXT" in extracted_text:
#                                 logger.info("Text document detected")
#                             combined_text.append(extracted_text)
                            
#                             # Upload to Firebase Storage
#                             cloud_path = f"uploads/{user_id}/{unique_filename}"
#                             download_url = firebase_handler.upload_file(str(temp_path), cloud_path)
                            
#                             # Store document info in Firestore
#                             doc_ref = db.collection('users').document(user_id).collection('documents').add({
#                                 'filename': file.filename,
#                                 'savedAs': unique_filename,
#                                 'uploadDate': firestore.SERVER_TIMESTAMP,
#                                 'extractedText': extracted_text,
#                                 'storageUrl': download_url,
#                                 'status': 'processed'
#                             })
                            
#                             cloud_paths.append({
#                                 "filename": file.filename,
#                                 "saved_as": unique_filename,
#                                 "storage_url": download_url,
#                                 "doc_id": doc_ref.id
#                             })
#                             medical_files.append(file.filename)
#                         else:
#                             skipped_files.append(file.filename)

#                     # Delete temporary file
#                     if temp_path and Path(temp_path).exists():
#                         os.remove(temp_path)
                    
#                 except Exception as e:
#                     if temp_path and Path(temp_path).exists():
#                         os.remove(temp_path)
#                     logger.error(f"Error processing file {file.filename}: {str(e)}")
#                     skipped_files.append(file.filename)
                    
#             except Exception as e:
#                 logger.error(f"Error handling file {file.filename}: {str(e)}")
#                 skipped_files.append(file.filename)

#         # Analyze the combined text
#         analysis_result = None
#         if combined_text:
#             logger.info("Medical data found, starting analysis")
#             merged_text = "\n\n=== Next Document ===\n\n".join(combined_text)
#             logger.info("Calling lab_analyzer.analyze_text")
#             analysis_result = lab_analyzer.analyze_text(merged_text)
#             logger.info(f"Analysis result received: {analysis_result}")
            
#             # Store lab results in Firestore
#             if analysis_result.get("status") == "success":
#                 try:
#                     logger.info("Analysis successful, preparing to store lab results")
#                     # Create a new lab result document
#                     lab_result_data = {
#                         'uploadDate': firestore.SERVER_TIMESTAMP,
#                         'sourceDocuments': medical_files,
#                         'testResults': analysis_result.get("analysis", {}).get("test_results", []),
#                         'abnormalValues': analysis_result.get("analysis", {}).get("abnormal_values", []),
#                         'vitalSigns': analysis_result.get("analysis", {}).get("vital_signs", []),
#                         'summary': analysis_result.get("analysis", {}).get("summary", []),
#                         'status': 'processed',
#                     }
#                     logger.info(f"Lab result data to store: {lab_result_data}")
                    
#                     # Add to labResults collection
#                     lab_ref = db.collection('users').document(user_id).collection('labResults').add(lab_result_data)
#                     logger.info(f"Lab results stored with ID: {lab_ref.id}")
                    
#                     # Update the analysis result with the document reference
#                     analysis_result["lab_result_id"] = lab_ref.id
#                 except Exception as e:
#                     logger.error(f"Error storing lab results: {str(e)}")
#                     analysis_result["lab_storage_error"] = str(e)
#             else:
#                 logger.warning(f"Analysis not successful. Status: {analysis_result.get('status')}")

#         # Initialize response data first
#         response_data = {
#             "user_id": user_id,
#             "total_files": len(files),
#             "medical_files": medical_files if combined_text else [],
#             "skipped_files": skipped_files,
#             "files": cloud_paths
#         }

#         # Add analysis result or message based on whether medical data was found
#         if combined_text:
#             response_data["analysis"] = analysis_result
#         else:
#             response_data["message"] = "No medical data found in the uploaded files"
#             response_data["analysis"] = {
#                 "status": "success",
#                 "message": "No medical data found to analyze",
#                 "analysis": {
#                     "test_results": [],
#                     "abnormal_values": [],
#                     "vital_signs": [],
#                     "summary": []
#                 }
#             }

#         return response_data
            
#     except Exception as e:
#         # Clean up temp folder in case of error
#         if temp_path:
#             cleanup_temp_folder(Path(temp_path))
            
#         logger.error(f"Unexpected error: {str(e)}", exc_info=True)
#         raise HTTPException(status_code=500, detail=f"An unexpected error occurred: {str(e)}")

@router.get("/files")
async def list_files(user_id: str = Query(..., description="User ID to list files for")):
    """List all files for a specific user"""
    try:
        # First check if user exists in Firebase Auth
        try:
            auth.get_user(user_id)
        except auth.UserNotFoundError:
            return JSONResponse(
                status_code=404,
                content={"error": f"User not found with ID: {user_id}"}
            )
        except Exception as auth_error:
            logger.error(f"Error verifying user: {str(auth_error)}")
            return JSONResponse(
                status_code=500,
                content={"error": f"Error verifying user: {str(auth_error)}"}
            )

        # Get Firebase Storage files
        files = firebase_handler.list_files(f"uploads/{user_id}")
        
        if not files:
            return JSONResponse(
                status_code=200,  # Changed to 200 as empty result is not an error
                content={
                    "message": f"No files found for user ID: {user_id}",
                    "files": [],
                    "count": 0
                }
            )
        
        return {
            "files": files,
            "count": len(files)
        }
    except Exception as e:
        logger.error(f"Error listing files: {str(e)}")
        return JSONResponse(
            status_code=500,
            content={"error": f"Failed to list files: {str(e)}"}
        ) 

@router.post("/standardize-vital-signs")
async def standardize_vital_signs_route(vital_signs: List[Dict[str, str]]):
    """
    Standardize the units of vital signs measurements
    """
    try:
        logger.info("Standardizing vital signs units")
        result = standardize_units(vital_signs)  # Direct function call instead of class method
        
        if result["status"] == "error":
            logger.error(f"Error standardizing vital signs: {result['error']}")
            return JSONResponse(
                status_code=500,
                content={"error": result["error"]}
            )
            
        logger.info("Vital signs standardization completed")
        return result
        
    except Exception as e:
        logger.error(f"Unexpected error in vital signs standardization: {str(e)}", exc_info=True)
        return JSONResponse(
            status_code=500,
            content={"error": f"An unexpected error occurred: {str(e)}"}
        ) 

@router.get("/lab-results")
async def get_lab_results(
    authorization: str = Header(None),
    limit: int = Query(10, description="Number of results to return"),
    start_date: Optional[str] = Query(None, description="Filter results from this date (ISO format)"),
    end_date: Optional[str] = Query(None, description="Filter results until this date (ISO format)")
):
    """
    Get lab results for the authenticated user
    """
    # Verify user authentication
    try:
        decoded_token = await verify_firebase_token(authorization)
        user_id = decoded_token['uid']
    except HTTPException as he:
        raise he
    except Exception as e:
        raise HTTPException(status_code=401, detail=f"Authentication failed: {str(e)}")

    try:
        # Start with base query
        query = db.collection('users').document(user_id).collection('labResults')\
            .order_by('uploadDate', direction=firestore.Query.DESCENDING)

        # Apply date filters if provided
        if start_date:
            query = query.where('uploadDate', '>=', start_date)
        if end_date:
            query = query.where('uploadDate', '<=', end_date)

        # Limit the number of results
        query = query.limit(limit)
        
        # Execute query
        docs = query.stream()
        
        # Convert to list of dictionaries
        results = []
        for doc in docs:
            data = doc.to_dict()
            # Convert timestamps to ISO format strings
            if 'uploadDate' in data and isinstance(data['uploadDate'], datetime):
                data['uploadDate'] = data['uploadDate'].isoformat()
            results.append({
                "id": doc.id,
                **data
            })
        
        return {
            "count": len(results),
            "results": results
        }
    except Exception as e:
        logger.error(f"Error retrieving lab results: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Failed to retrieve lab results: {str(e)}")

@router.get("/lab-results/{result_id}")
async def get_lab_result(
    result_id: str,
    authorization: str = Header(None)
):
    """
    Get a specific lab result by ID
    """
    # Verify user authentication
    try:
        decoded_token = await verify_firebase_token(authorization)
        user_id = decoded_token['uid']
    except HTTPException as he:
        raise he
    except Exception as e:
        raise HTTPException(status_code=401, detail=f"Authentication failed: {str(e)}")

    try:
        # Get the specific lab result
        doc_ref = db.collection('users').document(user_id).collection('labResults').document(result_id)
        doc = doc_ref.get()
        
        if not doc.exists:
            raise HTTPException(status_code=404, detail="Lab result not found")
        
        data = doc.to_dict()
        # Convert timestamps to ISO format strings
        if 'uploadDate' in data and isinstance(data['uploadDate'], datetime):
            data['uploadDate'] = data['uploadDate'].isoformat()
        
        return {
            "id": doc.id,
            **data
        }
    except HTTPException as he:
        raise he
    except Exception as e:
        logger.error(f"Error retrieving lab result: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Failed to retrieve lab result: {str(e)}")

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
                        
                        # Update the document
                        latest_doc.reference.update({
                            'testResults': list(merged_tests.values()),
                            'abnormalValues': new_lab_data.get('abnormal_values', []),
                            'vitalSigns': new_lab_data.get('vital_signs', []),
                            'summary': new_lab_data.get('summary', []),
                            'lastUpdated': firestore.SERVER_TIMESTAMP,
                            'sourceDocuments': firestore.ArrayUnion(medical_files)
                        })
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
