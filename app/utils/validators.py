import magic
from pathlib import Path
from fastapi import UploadFile, HTTPException
from ..config import ALLOWED_EXTENSIONS, ALLOWED_MIME_TYPES

def validate_file(file: UploadFile) -> bool:
    """Validate uploaded file for size and type"""
    try:
        # Check if file is empty
        first_chunk = file.file.read(2048)
        if not first_chunk:
            raise HTTPException(
                status_code=400,
                detail="The uploaded file is empty. Please upload a valid file with content."
            )
        
        file.file.seek(0)  # Reset file pointer
        
        # Check file extension
        file_ext = Path(file.filename).suffix.lower()
        if file_ext not in ALLOWED_EXTENSIONS:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"File type '{file_ext}' is not supported. "
                    f"Supported file types are: {', '.join(ALLOWED_EXTENSIONS)}"
                )
            )
        
        # Check mime type
        mime_type = magic.from_buffer(first_chunk, mime=True)
        if mime_type == 'application/x-empty':
            raise HTTPException(
                status_code=400,
                detail="The uploaded file is empty. Please upload a valid file with content."
            )
            
        if mime_type not in ALLOWED_MIME_TYPES:
            readable_mime = {
                'image/jpeg': 'JPEG image',
                'image/png': 'PNG image',
                'application/pdf': 'PDF document',
                'text/plain': 'Text file',
                'application/msword': 'Word document (.doc)',
                'application/vnd.openxmlformats-officedocument.wordprocessingml.document': 'Word document (.docx)'
            }
            supported_types = ', '.join(readable_mime.values())
            detected_type = readable_mime.get(mime_type, mime_type)
            
            raise HTTPException(
                status_code=400,
                detail=(
                    f"Invalid file type detected: {detected_type}. "
                    f"Supported file types are: {supported_types}"
                )
            )
        
        return True
        
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=400,
            detail=f"Error validating file: {str(e)}"
        ) 