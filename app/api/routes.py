import logging
import re
from typing import List
from fastapi import APIRouter, UploadFile, HTTPException, Query, File, Form
from fastapi.responses import JSONResponse
from ..core.firebase import firebase_handler
from ..core.file_processor import save_temp_file, generate_unique_filename
from ..utils.validators import validate_file
from ..utils.ocr_processor import process_file
import os

# Set up logging
logger = logging.getLogger(__name__)

# User ID validation pattern (numbers and hyphens only)
USER_ID_PATTERN = re.compile(r'^[0-9-]+$')

def validate_user_id(user_id: str) -> bool:
    """Validate user ID format (only numbers and hyphens allowed)"""
    if not user_id:
        return True  # Empty is OK for upload endpoint
    return bool(USER_ID_PATTERN.match(user_id))

router = APIRouter()

@router.post("/upload")
async def upload_files(
    user_id: str = Query(None, description="Optional user ID (only numbers and hyphens allowed, e.g., 123456 or 123-456)"),
    files: List[UploadFile] = File(..., description="Select multiple files by holding Ctrl or Shift")
):
    """
    Upload and process multiple files.
    
    - Click 'Try it out'
    - Click 'Choose Files' button
    - Hold Ctrl (or Shift) to select multiple files
    - Click 'Execute' to upload
    """
    if not files:
        raise HTTPException(status_code=400, detail="No files were uploaded")

    if user_id and not validate_user_id(user_id):
        raise HTTPException(
            status_code=400, 
            detail="Invalid user ID format. Only numbers and hyphens are allowed (e.g., 123456, 123-456, 789-101-112)"
        )

    try:
        results = []
        first_user_id = None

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

                try:
                    # Process file with OCR
                    result = await process_file(str(temp_path))
                    
                    # Upload to Firebase Storage
                    cloud_path = f"uploads/{current_user_id}/{unique_filename}"
                    download_url = firebase_handler.upload_file(str(temp_path), cloud_path)
                    
                    # Delete temporary file
                    os.remove(temp_path)
                    
                    # Extract text from OCR result
                    extracted_text = ""
                    if "error" not in result:
                        if "text" in result:
                            extracted_text = result["text"]
                        elif "content" in result:
                            # Combine text from all content items
                            text_parts = []
                            for item in result["content"]:
                                if isinstance(item, dict) and "content" in item:
                                    text_parts.append(item["content"])
                            extracted_text = "\n\n".join(text_parts)
                    
                    results.append({
                        "filename": file.filename,
                        "saved_as": unique_filename,
                        "text": extracted_text,
                        "storage_url": download_url,
                        "status": "success",
                        "ocr_details": result  # Include full OCR details
                    })
                    
                except Exception as e:
                    # Clean up temporary file in case of error
                    if temp_path.exists():
                        os.remove(temp_path)
                    
                    results.append({
                        "filename": file.filename,
                        "error": str(e),
                        "status": "error"
                    })
                    
            except Exception as e:
                results.append({
                    "filename": file.filename,
                    "error": str(e),
                    "status": "error"
                })

        return {
            "user_id": first_user_id,
            "total_files": len(files),
            "successful": len([r for r in results if r["status"] == "success"]),
            "failed": len([r for r in results if r["status"] == "error"]),
            "results": results
        }
            
    except Exception as e:
        logger.error(f"Unexpected error: {str(e)}", exc_info=True)
        return JSONResponse(
            status_code=500,
            content={"error": f"An unexpected error occurred: {str(e)}"}
        )

@router.get("/files")
async def list_files(user_id: str = Query(..., description="User ID to filter files (only numbers and hyphens allowed, e.g., 123456 or 123-456)")):
    """List all files for a specific user"""
    if not validate_user_id(user_id):
        return JSONResponse(
            status_code=400,
            content={"error": "Invalid user ID format. Only numbers and hyphens are allowed (e.g., 123456, 123-456, 789-101-112)"}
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