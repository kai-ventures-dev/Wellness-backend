import logging
from fastapi import APIRouter, UploadFile, HTTPException, Query
from fastapi.responses import JSONResponse
from ..core.firebase import firebase_handler
from ..core.file_processor import save_upload_file, generate_unique_filename, get_local_files
from ..utils.validators import validate_file
from ..utils.ocr_processor import process_file
from ..utils.user import get_or_create_user_folder

# Set up logging
logger = logging.getLogger(__name__)

router = APIRouter()

@router.post("/upload")
async def upload_file(file: UploadFile, user_id: str = Query(None, description="Optional user ID. If not provided, a new one will be generated")):
    """Upload and process a file"""
    try:
        logger.info(f"Starting upload process for file: {file.filename}")
        
        # Validate file
        logger.info("Validating file...")
        validate_file(file)
        logger.info("File validation successful")
        
        # Generate unique filename and save file
        unique_filename = generate_unique_filename(file.filename)
        temp_path = save_upload_file(file, unique_filename, user_id)
        user_id = temp_path.parent.name  # Get the user_id from the path
        logger.info(f"File saved to: {temp_path}")
        
        try:
            # Process file with OCR
            logger.info("Processing file with OCR...")
            result = await process_file(temp_path)
            logger.info("OCR processing complete")
            
            # Check for error in result
            if "error" in result:
                logger.error(f"Error in OCR result: {result['error']}")
                return JSONResponse(
                    status_code=400,
                    content={
                        "filename": file.filename,
                        "saved_as": unique_filename,
                        "user_id": user_id,
                        "error": result["error"]
                    }
                )
            
            # Check for empty text
            if not result.get("text"):
                logger.warning("No text content found in document")
                return JSONResponse(
                    status_code=400,
                    content={
                        "filename": file.filename,
                        "saved_as": unique_filename,
                        "user_id": user_id,
                        "error": "No text content found in the document"
                    }
                )
            
            # Upload to Firebase Storage
            logger.info("Uploading to Firebase Storage...")
            cloud_path = f"uploads/{user_id}/{unique_filename}"
            download_url = firebase_handler.upload_file(str(temp_path), cloud_path)
            logger.info("Firebase upload complete")
            
            # Return result
            return {
                "filename": file.filename,
                "saved_as": unique_filename,
                "user_id": user_id,
                "text": result["text"],
                "file_path": str(temp_path),
                "storage_url": download_url
            }
            
        except Exception as e:
            logger.error(f"Error during file processing: {str(e)}", exc_info=True)
            raise
            
    except HTTPException as he:
        logger.error(f"HTTP Exception: {he.detail}")
        return JSONResponse(
            status_code=he.status_code,
            content={"filename": file.filename, "error": he.detail}
        )
    except Exception as e:
        logger.error(f"Unexpected error: {str(e)}", exc_info=True)
        return JSONResponse(
            status_code=500,
            content={"filename": file.filename, "error": f"An unexpected error occurred: {str(e)}"}
        )

@router.get("/files")
async def list_files(user_id: str = Query(None, description="Optional user ID to filter files")):
    """List all files in temp directory and Firebase Storage"""
    try:
        # Get local files
        local_files = get_local_files(user_id)
        
        # Get Firebase Storage files
        storage_files = firebase_handler.list_files(f"uploads/{user_id}" if user_id else "uploads/")
        
        return {
            "local_files": local_files,
            "local_count": len(local_files),
            "storage_files": storage_files,
            "storage_count": len(storage_files)
        }
    except Exception as e:
        return JSONResponse(
            status_code=500,
            content={"error": f"Failed to list files: {str(e)}"}
        ) 