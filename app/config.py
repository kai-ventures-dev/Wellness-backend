import os
from pathlib import Path

# Firebase configuration
FIREBASE_CONFIG = {
    "apiKey": "AIzaSyAnvesyBPkOGXMuyrCPkdstisPKeP5GtTA",
    "authDomain": "wellness-app-a00a6.firebaseapp.com",
    "databaseURL": "https://wellness-app-a00a6-default-rtdb.firebaseio.com",
    "projectId": "wellness-app-a00a6",
    "storageBucket": "wellness-app-a00a6.firebasestorage.app",
    "messagingSenderId": "390247680499",
    "appId": "1:390247680499:web:fb777ff53fe45bc576ea86",
    "measurementId": "G-7LMES5J5QF"
}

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