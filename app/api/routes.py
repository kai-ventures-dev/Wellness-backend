import logging
import re
import shutil
from pathlib import Path
from typing import List
from fastapi import APIRouter, UploadFile, HTTPException, Query, File, Form
from fastapi.responses import JSONResponse
from ..core.firebase import firebase_handler
from ..core.file_processor import save_temp_file, generate_unique_filename
from ..utils.validators import validate_file
from ..utils.ocr_processor import process_file
from ..utils.lab_analyzer import lab_analyzer
from ..utils.medical_image_analyzer import medical_image_analyzer
import os

# Set up logging
logger = logging.getLogger(__name__)

# User ID validation pattern (UUID format)
USER_ID_PATTERN = re.compile(r'^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$')

def cleanup_temp_folder(temp_path: Path) -> None:
    """Clean up temporary folder and its contents"""
    try:
        if temp_path.exists():
            # Get the parent temp directory
            temp_dir = temp_path.parent
            # Remove the temp directory and all its contents
            shutil.rmtree(temp_dir)
            logger.info(f"Successfully cleaned up temp directory: {temp_dir}")
    except Exception as e:
        logger.error(f"Error cleaning up temp directory: {str(e)}")

def validate_user_id(user_id: str) -> bool:
    """Validate user ID format (UUID format or numbers and hyphens allowed)"""
    if not user_id:
        return True  # Empty is OK for upload endpoint
    return bool(USER_ID_PATTERN.match(user_id))

def has_medical_data(text: str) -> bool:
    """Check if the text contains medical lab results or healthcare-related data"""
    # Lab results indicators
    lab_indicators = [
        'TEST RESULTS:', 'LABORATORY REPORT', 'LAB RESULTS', 
        'BLOOD TEST', 'URINALYSIS', 'CHEMISTRY', 'HEMATOLOGY',
        'mg/dL', 'mmol/L', 'NORMAL RANGE', 'REFERENCE RANGE',
        'WBC', 'RBC', 'HGB', 'HCT', 'GLUCOSE', 'CHOLESTEROL',
        'TRIGLYCERIDES', 'HDL', 'LDL', 'CREATININE', 'BUN'
    ]
    
    # Healthcare and prescription indicators
    healthcare_indicators = [
        'PRESCRIPTION', 'RX:', 'DIAGNOSIS:', 'MEDICAL REPORT',
        'DOCTOR\'S NOTE', 'CLINICAL SUMMARY', 'PATIENT HISTORY',
        'PHYSICAL EXAMINATION', 'TREATMENT PLAN', 'MEDICATION',
        'DOSAGE:', 'CHIEF COMPLAINT', 'VITAL SIGNS', 'SYMPTOMS',
        'FOLLOW-UP', 'ASSESSMENT', 'MEDICAL RECORD', 'CLINIC',
        'HOSPITAL', 'PHYSICIAN', 'DR.', 'M.D.', 'HEALTHCARE',
        'PATIENT NAME:', 'DOB:', 'DATE OF BIRTH', 'ALLERGIES:',
        'PROGRESS NOTE', 'CONSULTATION NOTE', 'REFERRAL'
    ]
    
    text_lower = text.lower()
    
    # Check for both lab results and healthcare indicators
    has_lab_data = any(indicator.lower() in text_lower for indicator in lab_indicators)
    has_healthcare_data = any(indicator.lower() in text_lower for indicator in healthcare_indicators)
    
    # Log what type of medical data was found
    if has_lab_data:
        logger.info("Lab results data detected in the document")
    if has_healthcare_data:
        logger.info("Healthcare-related data detected in the document")
    
    return has_lab_data or has_healthcare_data

router = APIRouter()

@router.post("/upload")
async def upload_files(
    user_id: str = Query(None, description="Optional user ID (UUID format, e.g., d1677f8f-2f4d-410d-a17e-c2ea37b35d9a)"),
    files: List[UploadFile] = File(..., description="Select multiple files by holding Ctrl or Shift")
):
    """
    Upload and process multiple files.
    """
    if not files:
        raise HTTPException(status_code=400, detail="No files were uploaded")

    if user_id and not validate_user_id(user_id):
        raise HTTPException(
            status_code=400, 
            detail="Invalid user ID format. User ID should be in UUID format (e.g., d1677f8f-2f4d-410d-a17e-c2ea37b35d9a)"
        )

    temp_path = None  # Initialize temp_path variable
    try:
        first_user_id = None
        combined_text = []
        cloud_paths = []
        skipped_files = []
        medical_files = []
        medical_image_results = []  # Initialize here to collect all image results
        processing_errors = []  # Track any processing errors

        # First, process all files and collect their text
        for file in files:
            try:
                logger.info(f"Processing file: {file.filename}")
                
                # Validate file
                validate_file(file)
                
                # Generate unique filename and save file temporarily
                unique_filename = generate_unique_filename(file.filename)
                # Use the same user_id for all files in the batch
                current_user_id, temp_path = save_temp_file(file, unique_filename, first_user_id or user_id)
                
                # Store the first user_id for subsequent files
                if not first_user_id:
                    first_user_id = current_user_id

                # Process file with OCR
                ocr_result = await process_file(str(temp_path))
                if "error" in ocr_result:
                    logger.error(f"OCR processing error for {file.filename}: {ocr_result['error']}")
                    processing_errors.append(f"Error processing {file.filename}: {ocr_result['error']}")
                    skipped_files.append(file.filename)
                    continue

                # Try medical image analysis first for image files
                if Path(temp_path).suffix.lower() in {'.png', '.jpg', '.jpeg'}:
                    try:
                        logger.info(f"Attempting medical image analysis for {file.filename}")
                        image_result = medical_image_analyzer.analyze_image(str(temp_path))
                        if image_result and image_result.get("type") == "medical_image":
                            logger.info(f"Medical image detected: {file.filename}")
                            medical_image_results.append(image_result)
                            medical_files.append(file.filename)
                            # Upload to Firebase Storage
                            cloud_path = f"uploads/{current_user_id}/{unique_filename}"
                            download_url = firebase_handler.upload_file(str(temp_path), cloud_path)
                            cloud_paths.append({
                                "filename": file.filename,
                                "saved_as": unique_filename,
                                "storage_url": download_url
                            })
                            continue  # Skip text extraction for medical images
                    except Exception as e:
                        logger.error(f"Medical image analysis failed for {file.filename}: {str(e)}")
                        processing_errors.append(f"Medical image analysis failed for {file.filename}: {str(e)}")

                # Extract text from OCR result
                extracted_text = ""
                if "text" in ocr_result:
                    extracted_text = ocr_result["text"]
                elif "content" in ocr_result:
                    # Combine text from all content items
                    text_parts = []
                    for item in ocr_result["content"]:
                        if isinstance(item, dict) and "content" in item:
                            text_parts.append(item["content"])
                    extracted_text = "\n\n".join(text_parts)
                
                if extracted_text:
                    # Check if the file contains medical data
                    if has_medical_data(extracted_text):
                        logger.info(f"Medical data found in {file.filename}")
                        combined_text.append(extracted_text)
                        medical_files.append(file.filename)
                        
                        # Upload to Firebase Storage
                        cloud_path = f"uploads/{current_user_id}/{unique_filename}"
                        download_url = firebase_handler.upload_file(str(temp_path), cloud_path)
                        cloud_paths.append({
                            "filename": file.filename,
                            "saved_as": unique_filename,
                            "storage_url": download_url
                        })
                    else:
                        logger.info(f"No medical data found in {file.filename}")
                        skipped_files.append(file.filename)
                else:
                    logger.warning(f"No text extracted from {file.filename}")
                    skipped_files.append(file.filename)
                
                # Delete temporary file after processing
                if temp_path and Path(temp_path).exists():
                    os.remove(temp_path)
                    logger.debug(f"Temporary file removed: {temp_path}")
                
            except Exception as e:
                logger.error(f"Error processing file {file.filename}: {str(e)}")
                processing_errors.append(f"Error processing {file.filename}: {str(e)}")
                skipped_files.append(file.filename)
                # Clean up temporary file in case of error
                if temp_path and Path(temp_path).exists():
                    os.remove(temp_path)

        # Now analyze the combined text
        analysis_result = None
        if combined_text:
            logger.info(f"Processing combined text from {len(combined_text)} files")
            merged_text = "\n\n=== Next Document ===\n\n".join(combined_text)
            analysis_result = lab_analyzer.analyze_text(merged_text)
            logger.info("Lab analysis completed")
            
        # Prepare response data
        response_data = {
            "user_id": first_user_id,
            "total_files": len(files),
            "medical_files": medical_files,
            "skipped_files": skipped_files,
            "files": cloud_paths
        }

        # Add analysis results if available
        if analysis_result:
            response_data["analysis"] = analysis_result

        # Add medical image results if available
        if medical_image_results:
            response_data["medical_images"] = medical_image_results

        # Add processing errors if any occurred
        if processing_errors:
            response_data["processing_errors"] = processing_errors

        # If no medical data found at all
        if not medical_files:
            response_data["message"] = "No medical data found in the uploaded files"

        # Clean up temp folder before returning
        if temp_path:
            cleanup_temp_folder(Path(temp_path))
            logger.info("Temporary folder cleaned up")
            
        return response_data
            
    except Exception as e:
        logger.error(f"Unexpected error: {str(e)}", exc_info=True)
        # Clean up temp folder in case of error
        if temp_path:
            cleanup_temp_folder(Path(temp_path))
            
        return JSONResponse(
            status_code=500,
            content={"error": f"An unexpected error occurred: {str(e)}"}
        )

@router.get("/files")
async def list_files(user_id: str = Query(..., description="User ID to filter files (UUID format, e.g., d1677f8f-2f4d-410d-a17e-c2ea37b35d9a)")):
    """List all files for a specific user"""
    if not validate_user_id(user_id):
        return JSONResponse(
            status_code=400,
            content={"error": "Invalid user ID format. User ID should be in UUID format (e.g., d1677f8f-2f4d-410d-a17e-c2ea37b35d9a)"}
        )

    try:
        # Get Firebase Storage files
        files = firebase_handler.list_files(f"uploads/{user_id}")
        
        if not files:
            return JSONResponse(
                status_code=404,
                content={
                    "error": f"No files found for user ID: {user_id}",
                    "files": [],
                    "count": 0
                }
            )
        
        return {
            "files": files,
            "count": len(files)
        }
    except Exception as e:
        return JSONResponse(
            status_code=500,
            content={"error": f"Failed to list files: {str(e)}"}
        ) 