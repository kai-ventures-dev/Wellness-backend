import pyrebase
import logging
from ..config import FIREBASE_CONFIG

# Set up logging
logger = logging.getLogger(__name__)

class FirebaseHandler:
    def __init__(self):
        self.firebase = pyrebase.initialize_app(FIREBASE_CONFIG)
        self.storage = self.firebase.storage()

    def upload_file(self, local_path: str, cloud_path: str) -> str:
        """Upload a file to Firebase Storage and return its URL"""
        try:
            self.storage.child(cloud_path).put(local_path)
            return self.storage.child(cloud_path).get_url(None)
        except Exception as e:
            logger.error(f"Error uploading file to Firebase: {str(e)}")
            raise

    def list_files(self, prefix: str = 'uploads/'):
        """List all files in Firebase Storage with given prefix"""
        try:
            storage_files = []
            files = self.storage.list_files()
            
            for file in files:
                if isinstance(file, dict) and 'name' in file:
                    name = file['name']
                else:
                    name = str(file)
                
                if name.startswith(prefix):
                    filename = name.split('/')[-1]
                    user_id = name.split('/')[1] if len(name.split('/')) > 2 else None
                    storage_files.append({
                        "filename": filename,
                        "path": name,
                        "url": self.storage.child(name).get_url(None),
                        "user_id": user_id
                    })
            return storage_files
        except Exception as e:
            logger.error(f"Error listing Firebase files: {str(e)}")
            return []

# Initialize Firebase handler
firebase_handler = FirebaseHandler() 