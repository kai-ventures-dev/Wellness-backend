"""
guest_models.py - Database models and interactions for guest users
"""

import logging
from datetime import datetime, timedelta, timezone
from firebase_admin import firestore

# Constants
DEFAULT_CREDITS = 8
GUEST_COLLECTION = 'guestUsers'
CREDIT_EXPIRY_DAYS = 7  # Credits expire after 7 days
FILE_UPLOAD_CREDITS = 5  # Cost for file uploads

logger = logging.getLogger(__name__)
db = firestore.client()

def ensure_collection_exists():
    """
    Check if the guest users collection exists and create it if not
    """
    try:
        # Check if collection exists by attempting to get one document
        docs = db.collection(GUEST_COLLECTION).limit(1).get()
        if len(list(docs)) == 0:
            # Collection exists but is empty or doesn't exist yet
            # Create a metadata document to ensure the collection exists
            db.collection(GUEST_COLLECTION).document('_metadata').set({
                'created': firestore.SERVER_TIMESTAMP,
                'description': 'Collection for guest users'
            })
            logger.info(f"Created {GUEST_COLLECTION} collection with metadata document")
        return True
    except Exception as e:
        logger.warning(f"Error checking/creating collection: {str(e)}")
        return False


def safe_get_datetime(timestamp_value):
    """
    Safely convert a Firestore timestamp to a datetime object, with fallback
    """
    if not timestamp_value:
        return datetime.now(timezone.utc) - timedelta(days=CREDIT_EXPIRY_DAYS * 2)  # Default to expired
        
    try:
        # Handle Firestore timestamps
        if hasattr(timestamp_value, 'datetime'):
            dt = timestamp_value.datetime
            # Ensure timezone awareness
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt
            
        # Handle datetime objects
        elif isinstance(timestamp_value, datetime):
            # Ensure timezone awareness
            if timestamp_value.tzinfo is None:
                return timestamp_value.replace(tzinfo=timezone.utc)
            return timestamp_value
            
        # Handle dictionary representation with seconds and nanoseconds
        elif isinstance(timestamp_value, dict) and 'seconds' in timestamp_value:
            dt = datetime.fromtimestamp(timestamp_value['seconds'])
            return dt.replace(tzinfo=timezone.utc)
            
        else:
            # Unknown format, return current time to prevent errors
            logger.warning(f"Unknown timestamp format: {type(timestamp_value)}")
            return datetime.now(timezone.utc)
    except Exception as e:
        logger.error(f"Error converting timestamp: {str(e)}")
        return datetime.now(timezone.utc)

class GuestModel:
    """Model for handling guest user data"""
    
    @staticmethod
    def get_guest(fingerprint):
        """Get guest user document"""
        guest_ref = db.collection(GUEST_COLLECTION).document(fingerprint)
        return guest_ref, guest_ref.get()
    
    @staticmethod
    def create_guest(fingerprint, fingerprint_data):
        """Create a new guest user"""
        guest_ref = db.collection(GUEST_COLLECTION).document(fingerprint)
        
        # New guest, create profile
        guest_data = {
            'verificationData': fingerprint_data,
            'lastVerified': firestore.SERVER_TIMESTAMP,
            'creditsRemaining': DEFAULT_CREDITS,
            'messagesCount': 0,
            'lastActive': firestore.SERVER_TIMESTAMP,
            'firstSeen': firestore.SERVER_TIMESTAMP,
            'conversationHistory': []
        }
        
        guest_ref.set(guest_data)
        return guest_ref, guest_data
    
    @staticmethod
    def update_verification(guest_ref, fingerprint_data):
        """Update guest verification data"""
        guest_ref.update({
            'verificationData': fingerprint_data,
            'lastVerified': firestore.SERVER_TIMESTAMP,
            'lastActive': firestore.SERVER_TIMESTAMP
        })
    
    @staticmethod
    def reset_credits(guest_ref):
        """Reset credits for a guest user"""
        guest_ref.update({
            'creditsRemaining': DEFAULT_CREDITS,
            'lastActive': firestore.SERVER_TIMESTAMP,
            'creditsReset': datetime.now(timezone.utc).isoformat()
        })
    
    @staticmethod
    def update_guest_for_message(guest_ref, new_credits, conversation_entry):
        """Update guest after sending a message"""
        guest_ref.update({
            'creditsRemaining': new_credits,
            'lastMessageTime': firestore.SERVER_TIMESTAMP,
            'lastActive': firestore.SERVER_TIMESTAMP,
            'messagesCount': firestore.Increment(1),
            'conversationHistory': firestore.ArrayUnion([conversation_entry])
        })
    
    @staticmethod
    def update_guest_for_file_upload(guest_ref, new_credits, conversation_entry):
        """Update guest after file upload"""
        guest_ref.update({
            'creditsRemaining': new_credits,
            'lastActive': firestore.SERVER_TIMESTAMP,
            'conversationHistory': firestore.ArrayUnion([conversation_entry])
        })
    
    @staticmethod
    def update_last_active(guest_ref):
        """Update last active timestamp"""
        guest_ref.update({
            'lastActive': firestore.SERVER_TIMESTAMP
        })
    
    @staticmethod
    def clear_conversation_history(guest_ref):
        """Clear conversation history"""
        guest_ref.update({
            'conversationHistory': [],
            'lastActive': firestore.SERVER_TIMESTAMP
        })
    
    @staticmethod
    def get_documents(fingerprint):
        """Get documents for a guest user"""
        return db.collection(GUEST_COLLECTION).document(fingerprint).collection('documents')\
            .order_by('uploadDate', direction=firestore.Query.DESCENDING).stream()
    
    @staticmethod
    def has_documents(fingerprint):
        """Check if guest has any documents"""
        try:
            docs = db.collection(GUEST_COLLECTION).document(fingerprint).collection('documents').limit(1).get()
            return len(list(docs)) > 0
        except Exception as e:
            logger.warning(f"Error checking for documents: {str(e)}")
            return False
    
    @staticmethod
    def add_document(fingerprint, document_data):
        """Add a document to the guest's collection"""
        # Create a reference to the documents collection
        docs_collection = db.collection(GUEST_COLLECTION).document(fingerprint).collection('documents')
        
        # Add the document and get the document reference
        doc_ref = docs_collection.add(document_data)[0]  # Firestore's add() returns a tuple of (doc_ref, timestamp)
        
        return doc_ref  # Return only the document reference, not the tuple
    
    @staticmethod
    def get_all_guest_data(fingerprint):
        """
        Get all data for a specific guest user for migration
        Returns a dictionary with the guest data, documents, and any other relevant collections
        """
        try:
            # Get the main guest document
            guest_ref, guest_doc = GuestModel.get_guest(fingerprint)
            
            if not guest_doc.exists:
                logger.warning(f"Guest document not found for fingerprint: {fingerprint}")
                return None
                
            # Get the guest data
            guest_data = guest_doc.to_dict()
            
            # Get all documents from the documents subcollection
            documents = []
            docs = GuestModel.get_documents(fingerprint)
            
            for doc in docs:
                doc_data = doc.to_dict()
                doc_data['id'] = doc.id  # Add document id
                documents.append(doc_data)
            
            # Combine data
            migration_data = {
                'guest_profile': guest_data,
                'documents': documents,
                'fingerprint': fingerprint,
                'migration_time': datetime.now(timezone.utc).isoformat()
            }
            
            return migration_data
            
        except Exception as e:
            logger.error(f"Error getting all guest data: {str(e)}")
            return None
    
    @staticmethod
    def delete_guest_user(fingerprint):
        """
        Delete a guest user and all associated data
        Used after successful migration to registered user
        """
        try:
            # First delete all documents in the documents subcollection
            docs_to_delete = db.collection(GUEST_COLLECTION).document(fingerprint).collection('documents').stream()
            
            for doc in docs_to_delete:
                doc.reference.delete()
                logger.info(f"Deleted document {doc.id} for guest {fingerprint}")
            
            # Then delete the main guest document
            guest_ref, guest_doc = GuestModel.get_guest(fingerprint)
            
            if guest_doc.exists:
                guest_ref.delete()
                logger.info(f"Deleted guest document for fingerprint: {fingerprint}")
                return True
            else:
                logger.warning(f"Guest document not found for deletion: {fingerprint}")
                return False
                
        except Exception as e:
            logger.error(f"Error deleting guest user: {str(e)}")
            return False