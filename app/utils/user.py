import uuid
from pathlib import Path
from ..config import TEMP_DIR

def get_or_create_user_folder(user_id: str = None) -> tuple[str, Path]:
    """
    Get or create a user's upload folder.
    If no user_id is provided, generates a temporary one.
    Returns tuple of (user_id, folder_path)
    """
    if not user_id:
        user_id = str(uuid.uuid4())
    
    # Ensure temp directory exists
    TEMP_DIR.mkdir(exist_ok=True)
    
    # Create user's temp folder
    user_folder = TEMP_DIR / str(user_id)
    user_folder.mkdir(parents=True, exist_ok=True)
    
    return user_id, user_folder 