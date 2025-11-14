"""
migration_service.py - Service for migrating guest user data to registered users
"""

import logging
from datetime import datetime, timezone
from firebase_admin import firestore, storage
from app.api.routes.models.guest_models import GuestModel, ensure_collection_exists
logger = logging.getLogger(__name__)
db = firestore.client()

def migrate_guest_to_user(fingerprint, user_id):
    """
    Migrate all data from a guest user to a registered user
    
    Args:
        fingerprint (str): The guest user's fingerprint
        user_id (str): The registered user's ID
        
    Returns:
        tuple: (success: bool, message: str, stats: dict)
    """
    try:
        logger.info(f"Starting migration for guest {fingerprint} to user {user_id}")
        
        # Ensure collection exists
        ensure_collection_exists()
        
        # Get all guest data
        migration_data = GuestModel.get_all_guest_data(fingerprint)
        
        if not migration_data:
            logger.warning(f"No guest data found for migration: {fingerprint}")
            return False, "No guest data found", {"migrated": False}
        
        # Track migration statistics
        migration_stats = {
            "conversation_entries": 0,
            "documents": 0,
            "start_time": datetime.now(timezone.utc).isoformat(),
        }
        
        # 1. Migrate conversation history
        if 'guest_profile' in migration_data and 'conversationHistory' in migration_data['guest_profile']:
            conversation_history = migration_data['guest_profile']['conversationHistory']
            
            if conversation_history and len(conversation_history) > 0:
                logger.info(f"Migrating {len(conversation_history)} conversation entries")
                
                for entry in conversation_history:
                    chat_doc = {
                        'timestamp': firestore.SERVER_TIMESTAMP,
                        'userMessage': entry.get('userMessage', ''),
                        'assistantResponse': entry.get('botResponse', ''),
                        'userId': user_id,
                        'migratedFromGuest': True,
                        'originalTimestamp': entry.get('timestamp'),
                    }
                    
                    # Add file upload info if present
                    if 'fileUpload' in entry:
                        chat_doc['fileUpload'] = entry['fileUpload']
                    
                    # Add chat data if present
                    if 'chartData' in entry:
                        chat_doc['chartData'] = entry['chartData']
                    
                    # Add to user's chat history
                    db.collection('users').document(user_id).collection('chatHistory').add(chat_doc)
                    migration_stats["conversation_entries"] += 1
        
        # 2. Migrate documents
        if 'documents' in migration_data and len(migration_data['documents']) > 0:
            documents = migration_data['documents']
            logger.info(f"Migrating {len(documents)} documents")
            
            for doc_data in documents:
                # Create a new document in the user's collection
                new_doc = {
                    'filename': doc_data.get('filename', ''),
                    'savedAs': doc_data.get('savedAs', ''),
                    'uploadDate': firestore.SERVER_TIMESTAMP,
                    'extractedText': doc_data.get('extractedText', ''),
                    'storageUrl': doc_data.get('storageUrl', ''),
                    'status': doc_data.get('status', 'processed'),
                    'migratedFromGuest': True,
                    'originalUploadDate': doc_data.get('uploadDate'),
                }
                
                db.collection('users').document(user_id).collection('documents').add(new_doc)
                migration_stats["documents"] += 1
        
        # 3. Check for lab results or other analysis data
        # In this example, we're not migrating lab results as they would be regenerated
        # from the migrated documents if needed
        
        # 4. Delete guest data after successful migration
        deletion_success = GuestModel.delete_guest_user(fingerprint)
        
        # Record migration completion time
        migration_stats["end_time"] = datetime.now(timezone.utc).isoformat()
        migration_stats["success"] = True
        migration_stats["deletion_success"] = deletion_success
        
        # Create a migration record
        migration_record = {
            'guestFingerprint': fingerprint,
            'userId': user_id,
            'migratedAt': firestore.SERVER_TIMESTAMP,
            'stats': migration_stats,
            'status': 'completed'
        }
        
        db.collection('dataMigrations').add(migration_record)
        
        success_message = f"Successfully migrated {migration_stats['conversation_entries']} messages and {migration_stats['documents']} documents"
        logger.info(success_message)
        
        return True, success_message, migration_stats
        
    except Exception as e:
        error_message = f"Error during migration: {str(e)}"
        logger.error(error_message)
        
        # Record failed migration
        try:
            db.collection('dataMigrations').add({
                'guestFingerprint': fingerprint,
                'userId': user_id,
                'migratedAt': firestore.SERVER_TIMESTAMP,
                'error': str(e),
                'status': 'failed'
            })
        except:
            logger.error("Failed to record migration failure")
        
        return False, error_message, {"error": str(e), "migrated": False}

def has_pending_migration(user_id):
    """
    Check if a user has pending migration data
    
    Args:
        user_id (str): The registered user's ID
        
    Returns:
        tuple: (has_pending: bool, fingerprint: str or None)
    """
    try:
        user_doc = db.collection('users').document(user_id).get()
        
        if not user_doc.exists:
            return False, None
        
        user_data = user_doc.to_dict()
        
        if 'pendingGuestFingerprint' in user_data:
            return True, user_data.get('pendingGuestFingerprint')
        
        return False, None
        
    except Exception as e:
        logger.error(f"Error checking for pending migration: {str(e)}")
        return False, None