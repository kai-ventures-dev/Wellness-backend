import pyrebase
import logging
from ..config import FIREBASE_CONFIG
from firebase_admin import credentials, storage
import firebase_admin

logger = logging.getLogger(__name__)

# Initialize Firebase Admin SDK only if not already initialized
def _initialize_firebase_admin():
    """Initialize Firebase Admin SDK if not already initialized."""
    try:
        if len(firebase_admin._apps) > 0:
            logger.debug("Firebase Admin SDK already initialized, skipping")
            return
        
        storage_bucket = FIREBASE_CONFIG.get('storageBucket')
        if not storage_bucket:
            raise ValueError("FIREBASE_STORAGE_BUCKET not found in FIREBASE_CONFIG")
        
        # Try Application Default Credentials first (for Cloud Run)
        try:
            cred = credentials.ApplicationDefault()
            firebase_admin.initialize_app(cred, {
                'storageBucket': storage_bucket
            })
            logger.info(f"Firebase Admin SDK initialized using Application Default Credentials")
        except Exception as adc_error:
            # If ApplicationDefault fails, it's likely already initialized by main.py
            # or we're in a context where it's not available
            logger.debug(f"Application Default Credentials not available (may already be initialized): {str(adc_error)}")
            # Don't raise - Firebase may have been initialized elsewhere (e.g., in main.py)
            if len(firebase_admin._apps) == 0:
                raise
    except Exception as e:
        logger.error(f"Error initializing Firebase Admin SDK: {str(e)}")
        # Don't raise here - allow the module to load even if initialization fails
        # The error will surface when firestore.client() or storage.bucket() is called

# Initialize Firebase Admin SDK
_initialize_firebase_admin()

# Get bucket, but handle errors gracefully
try:
    bucket = storage.bucket()
    logger.debug("Firebase Storage bucket initialized")
except Exception as e:
    logger.warning(f"Could not initialize Firebase Storage bucket: {str(e)}")
    bucket = None

class FirebaseHandler:
    def __init__(self):
        self.firebase = pyrebase.initialize_app(FIREBASE_CONFIG)
        self.storage = self.firebase.storage()

    def upload_file(self, local_path: str, cloud_path: str) -> str:
        """Upload a file to Firebase Storage and return its URL"""
        try:
            if bucket is None:
                raise RuntimeError("Firebase Storage bucket is not initialized")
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
            if bucket is None:
                logger.warning("Firebase Storage bucket is not initialized, returning empty list")
                return []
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