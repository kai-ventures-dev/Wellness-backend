"""
Chat models for handling chat sessions and messages
"""
from datetime import datetime
import logging
import uuid
from firebase_admin import firestore

logger = logging.getLogger(__name__)

db = firestore.client()

# In-memory storage
sessions = {}
messages = {}

class ChatSession:
    """Model for handling chat sessions"""
    
    def __init__(self, session_id=None, user_id=None, title=None, created_at=None, last_message_at=None):
        self.session_id = session_id
        self.user_id = user_id
        self.title = title
        self.created_at = created_at or firestore.SERVER_TIMESTAMP
        self.last_message_at = last_message_at or firestore.SERVER_TIMESTAMP

    @staticmethod
    def create_session(user_id, title=None):
        session_data = {
            'user_id': user_id,
            'title': title or 'New Chat',
            'created_at': firestore.SERVER_TIMESTAMP,
            'last_message_at': firestore.SERVER_TIMESTAMP
        }
        
        session_ref = db.collection('chat_sessions').document()
        session_ref.set(session_data)
        return session_ref.id

    @staticmethod
    def get_user_sessions(user_id):
        sessions = db.collection('chat_sessions')\
            .where('user_id', '==', user_id)\
            .order_by('last_message_at', direction=firestore.Query.DESCENDING)\
            .stream()
                    # Sorts sessions from newest to oldest
        return [{**session.to_dict(), 'session_id': session.id} for session in sessions]

    @staticmethod
    def get_session(session_id):
        session = db.collection('chat_sessions').document(session_id).get()
        if session.exists:
            return {**session.to_dict(), 'session_id': session.id}
        return None

    @staticmethod
    def update_session(session_id, title=None):
        update_data = {
            'last_message_at': firestore.SERVER_TIMESTAMP
        }
        if title:
            update_data['title'] = title
        
        db.collection('chat_sessions').document(session_id).update(update_data)

    @staticmethod
    def delete_session(session_id):
        # Delete all messages in the session
        messages = db.collection('chat_sessions').document(session_id)\
            .collection('messages').stream()
        for msg in messages:
            msg.reference.delete()
        
        # Delete the session
        db.collection('chat_sessions').document(session_id).delete()

    @staticmethod
    def get_session_messages(session_id):
        messages = db.collection('chat_sessions').document(session_id)\
            .collection('messages')\
            .order_by('timestamp', direction=firestore.Query.ASCENDING)\
            .stream()
                    # Sorts messages from oldest to newest
        return [{'sessionId': session_id, **msg.to_dict()} for msg in messages]

    @staticmethod
    def add_message(session_id, message_data):
        message_data['timestamp'] = firestore.SERVER_TIMESTAMP
        db.collection('chat_sessions').document(session_id)\
            .collection('messages').add(message_data)
        ChatSession.update_session(session_id)

class ChatMessage:
    """Model for handling chat messages"""
    
    @staticmethod
    def add_message(session_id: str, user_id: str, content: str, is_bot: bool = False):
        """Add a new message to a chat session"""
        try:
            # Verify session exists and belongs to user
            if session_id not in sessions:
                raise ValueError("Session not found")
                
            session = sessions[session_id]
            if session['user_id'] != user_id:
                raise ValueError("Unauthorized access to session")
            
            # Create message
            message_id = str(uuid.uuid4())
            message_data = {
                'session_id': session_id,
                'user_id': user_id,
                'content': content,
                'is_bot': is_bot,
                'timestamp': datetime.now().isoformat()
            }
            
            # Add message
            messages[message_id] = message_data
            
            # Update session
            session['last_updated'] = datetime.now().isoformat()
            session['message_count'] += 1
            
            return message_id
            
        except Exception as e:
            logger.error(f"Error adding chat message: {str(e)}")
            raise

    @staticmethod
    def get_session_messages(session_id: str, user_id: str, limit: int = 50):
        """Get messages for a chat session"""
        try:
            # Verify session belongs to user
            if session_id not in sessions:
                raise ValueError("Session not found")
                
            session = sessions[session_id]
            if session['user_id'] != user_id:
                raise ValueError("Unauthorized access to session")
            
            # Get messages for session
            session_messages = []
            for message_id, message in messages.items():
                if message['session_id'] == session_id:
                    session_messages.append((message_id, message))
            
            # Sort by timestamp in ascending order
            session_messages.sort(key=lambda x: x[1]['timestamp'])
            return session_messages[:limit]
            
        except Exception as e:
            logger.error(f"Error getting session messages: {str(e)}")
            raise 