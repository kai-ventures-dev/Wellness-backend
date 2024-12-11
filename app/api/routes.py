import logging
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

router = APIRouter()

@router.post("/upload")
async def upload_files(
    user_id: str = Query(None, description="Optional user ID. If not provided, a new one will be generated"),
    files: list[UploadFile] = File(..., description="Upload multiple files")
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
                    result = await process_file(temp_path)
                    
                    # Upload to Firebase Storage
                    cloud_path = f"uploads/{current_user_id}/{unique_filename}"
                    download_url = firebase_handler.upload_file(str(temp_path), cloud_path)
                    
                    # Delete temporary file
                    os.remove(temp_path)
                    
                    results.append({
                        "filename": file.filename,
                        "saved_as": unique_filename,
                        "text": result.get("text", ""),
                        "storage_url": download_url,
                        "status": "success"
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
async def list_files(user_id: str = Query(None, description="Optional user ID to filter files")):
    """List all files in Firebase Storage"""
    try:
        # Get Firebase Storage files
        files = firebase_handler.list_files(f"uploads/{user_id}" if user_id else "uploads/")
        
        return {
            "files": files,
            "count": len(files)
        }
    except Exception as e:
        return JSONResponse(
            status_code=500,
            content={"error": f"Failed to list files: {str(e)}"}
        ) 