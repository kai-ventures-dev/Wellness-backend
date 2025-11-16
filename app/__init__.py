"""
Document OCR API application package
"""

from flask import Flask, request
from flask_cors import CORS
from firebase_admin import credentials, initialize_app, storage
import os
import logging

logger = logging.getLogger(__name__)

def create_app():
    app = Flask(__name__)
    
    # Allow all origins with CORS
    CORS(app, 
        origins="*",  # Allow all origins
        allow_headers=["Content-Type", "Authorization"],
        methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
        supports_credentials=True
    )

    # Add CORS headers to all responses
    @app.after_request
    def after_request(response):
        # Get the origin from the request and allow it
        origin = request.headers.get('Origin', '*')
        response.headers.add('Access-Control-Allow-Origin', origin)
        response.headers.add('Access-Control-Allow-Headers', 'Content-Type,Authorization')
        response.headers.add('Access-Control-Allow-Methods', 'GET,PUT,POST,DELETE,OPTIONS')
        response.headers.add('Access-Control-Allow-Credentials', 'true')
        return response

    # Initialize Firebase if not already initialized
    try:
        if not len(firebase_admin._apps):
            storage_bucket = os.getenv('FIREBASE_STORAGE_BUCKET')
            if not storage_bucket:
                raise ValueError("FIREBASE_STORAGE_BUCKET environment variable is not set")

            cred = credentials.Certificate({
                "type": "service_account",
                "project_id": os.getenv('GOOGLE_CLOUD_PROJECT'),
                "private_key_id": os.getenv('FIREBASE_PRIVATE_KEY_ID'),
                "private_key": os.getenv('FIREBASE_PRIVATE_KEY').replace('\\n', '\n'),
                "client_email": os.getenv('FIREBASE_CLIENT_EMAIL'),
                "client_id": os.getenv('FIREBASE_CLIENT_ID'),
                "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                "token_uri": "https://oauth2.googleapis.com/token",
                "auth_provider_x509_cert_url": "https://www.googleapis.com/oauth2/v1/certs",
                "client_x509_cert_url": os.getenv('FIREBASE_CLIENT_CERT_URL')
            })
            
            # Initialize Firebase with storage bucket
            firebase_app = initialize_app(cred, {
                'storageBucket': storage_bucket
            })
            
            # Test storage bucket access
            try:
                bucket = storage.bucket()
                logger.info(f"Successfully initialized Firebase Storage bucket: {bucket.name}")
            except Exception as e:
                logger.error(f"Failed to access storage bucket: {str(e)}")
                raise
    except Exception as e:
        logger.error(f"Firebase initialization error: {str(e)}")
        raise

    return app 