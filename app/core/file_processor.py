import shutil
from pathlib import Path
from datetime import datetime
from fastapi import UploadFile
from ..config import TEMP_DIR
from ..utils.user import get_or_create_user_folder

def save_temp_file(upload_file: UploadFile, filename: str, user_id: str = None) -> tuple[str, Path]:
    """Temporarily save a file before uploading to Firebase"""
    # Get or create user folder
    user_id, temp_folder = get_or_create_user_folder(user_id)
    
    # Save file temporarily
    temp_path = temp_folder / filename
    with open(temp_path, "wb") as buffer:
        shutil.copyfileobj(upload_file.file, buffer)
    
    return user_id, temp_path

def generate_unique_filename(original_filename: str) -> str:
    """Generate a unique filename with timestamp"""
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    name, ext = Path(original_filename).stem, Path(original_filename).suffix
    return f"{timestamp}_{name}{ext}" 