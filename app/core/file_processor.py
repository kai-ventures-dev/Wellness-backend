import shutil
from pathlib import Path
from datetime import datetime
from fastapi import UploadFile
from ..config import TEMP_DIR
from ..utils.user import get_or_create_user_folder

def save_upload_file(upload_file: UploadFile, filename: str, user_id: str = None) -> Path:
    """Save an uploaded file to the user's directory"""
    user_id, user_folder = get_or_create_user_folder(user_id)
    temp_path = user_folder / filename
    with open(temp_path, "wb") as buffer:
        shutil.copyfileobj(upload_file.file, buffer)
    return temp_path

def generate_unique_filename(original_filename: str) -> str:
    """Generate a unique filename with timestamp"""
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    name, ext = Path(original_filename).stem, Path(original_filename).suffix
    return f"{name}_{timestamp}{ext}"

def get_local_files(user_id: str = None):
    """Get list of files in user's directory"""
    if user_id:
        search_path = TEMP_DIR / user_id
        if not search_path.exists():
            return []
    else:
        search_path = TEMP_DIR
    
    local_files = []
    for file_path in search_path.glob("**/*"):
        if file_path.is_file():
            local_files.append({
                "filename": file_path.name,
                "size": file_path.stat().st_size,
                "created": datetime.fromtimestamp(file_path.stat().st_ctime).isoformat(),
                "path": str(file_path),
                "user_id": file_path.parent.name
            })
    return local_files 