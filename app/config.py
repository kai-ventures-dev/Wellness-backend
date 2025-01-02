import os
from pathlib import Path
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

# Firebase configuration
FIREBASE_CONFIG = {
    "apiKey": os.getenv("FIREBASE_API_KEY"),
    "authDomain": os.getenv("FIREBASE_AUTH_DOMAIN"),
    "databaseURL": os.getenv("FIREBASE_DATABASE_URL"),
    "projectId": os.getenv("FIREBASE_PROJECT_ID"),
    "storageBucket": os.getenv("FIREBASE_STORAGE_BUCKET"),
    "messagingSenderId": os.getenv("FIREBASE_MESSAGING_SENDER_ID"),
    "appId": os.getenv("FIREBASE_APP_ID"),
    "measurementId": os.getenv("FIREBASE_MEASUREMENT_ID")
}

# Validate Firebase config
for key, value in FIREBASE_CONFIG.items():
    if value is None:
        raise ValueError(f"Firebase configuration error: {key} is not set in environment variables")

# File configurations
TEMP_DIR = Path("temp")  # Only for temporary storage before Firebase upload

ALLOWED_EXTENSIONS = {
    '.jpg', '.jpeg', '.png', '.pdf', '.txt', '.doc', '.docx'
}

ALLOWED_MIME_TYPES = {
    'image/jpeg', 'image/png', 'application/pdf', 'text/plain',
    'application/msword',
    'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
}

# Create temp directory if it doesn't exist
TEMP_DIR.mkdir(exist_ok=True) 