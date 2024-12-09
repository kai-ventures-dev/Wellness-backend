import shutil
from pathlib import Path
from datetime import datetime
from fastapi import UploadFile
from ..config import TEMP_DIR

def save_upload_file(upload_file: UploadFile, filename: str) -> Path:
    """Save an uploaded file to the temporary directory"""
    temp_path = TEMP_DIR / filename
    with open(temp_path, "wb") as buffer:
        shutil.copyfileobj(upload_file.file, buffer)
    return temp_path

def generate_unique_filename(original_filename: str) -> str:
    """Generate a unique filename with timestamp"""
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    name, ext = Path(original_filename).stem, Path(original_filename).suffix
    return f"{name}_{timestamp}{ext}"

def get_local_files():
    """Get list of files in temporary directory"""
    local_files = []
    for file_path in TEMP_DIR.glob("*"):
        if file_path.is_file():
            local_files.append({
                "filename": file_path.name,
                "size": file_path.stat().st_size,
                "created": datetime.fromtimestamp(file_path.stat().st_ctime).isoformat(),
                "path": str(file_path)
            })
    return local_files 