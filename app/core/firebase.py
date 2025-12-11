import pyrebase
import logging
from ..config import FIREBASE_CONFIG
from firebase_admin import credentials, storage
import firebase_admin

cred = credentials.ApplicationDefault()
firebase_admin.initialize_app(cred, {
    'storageBucket': FIREBASE_CONFIG['storageBucket']
})

bucket = storage.bucket()

logger = logging.getLogger(__name__)

class FirebaseHandler:
    def __init__(self):
        self.firebase = pyrebase.initialize_app(FIREBASE_CONFIG)
        self.storage = self.firebase.storage()

    def upload_file(self, local_path: str, cloud_path: str) -> str:
        """Upload a file to Firebase Storage and return its URL"""
        try:
            blob = bucket.blob(cloud_path)
            # upload_from_filename uses a context manager internally, so it always closes the file
            blob.upload_from_filename(local_path)
            return blob.public_url
        except Exception as e:
            logger.error(f"Error uploading file to Firebase: {str(e)}")
            raise

    def list_files(self, prefix: str = 'uploads/'):
        """List all files in Firebase Storage with given prefix"""
        try:
            storage_files = []
            blobs = bucket.list_blobs(prefix=prefix)
            
            for blob in blobs:
                filename = blob.name.split('/')[-1]
                user_id = blob.name.split('/')[1] if len(blob.name.split('/')) > 2 else None
                
                url = self.storage.child(blob.name).get_url(None)
                
                storage_files.append({
                    "filename": filename,
                    "path": blob.name,
                    "url": url,
                    "user_id": user_id
                })
            return storage_files
        except Exception as e:
            logger.error(f"Error listing Firebase files: {str(e)}")
            return []

firebase_handler = FirebaseHandler() 