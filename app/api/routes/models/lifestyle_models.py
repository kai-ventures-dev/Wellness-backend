"""
Lifestyle models for handling diet, sleep, and stress sessions
"""
from datetime import datetime
import logging
import uuid
from firebase_admin import firestore
from app.core.firebase import *

logger = logging.getLogger(__name__)

db = firestore.client()

class LifestyleSession:
    """Model for handling lifestyle sessions (diet, sleep, stress)"""
    
    def __init__(self, session_id=None, user_id=None, lifestyle_type=None, title=None, created_at=None, last_updated_at=None):
        self.session_id = session_id
        self.user_id = user_id
        self.lifestyle_type = lifestyle_type
        self.title = title
        self.created_at = created_at or firestore.SERVER_TIMESTAMP
        self.last_updated_at = last_updated_at or firestore.SERVER_TIMESTAMP

    @staticmethod
    def create_session(user_id, lifestyle_type, title=None):
        # Create a new session every time
        session_data = {
            'user_id': user_id,
            'lifestyle_type': lifestyle_type,
            'title': title or f'New {lifestyle_type.title()} Session',
            'created_at': firestore.SERVER_TIMESTAMP,
            'last_updated_at': firestore.SERVER_TIMESTAMP
        }
        session_ref = db.collection('lifestyle_sessions').document()
        session_ref.set(session_data)
        return session_ref.id

    @staticmethod
    def get_user_sessions(user_id):
        sessions = db.collection('lifestyle_sessions')\
            .where('user_id', '==', user_id)\
            .order_by('last_updated_at', direction=firestore.Query.DESCENDING)\
            .stream()
        return [{**session.to_dict(), 'id': session.id} for session in sessions]

    @staticmethod
    def get_session(session_id):
        session = db.collection('lifestyle_sessions').document(session_id).get()
        if session.exists:
            data = session.to_dict()
            if 'messages' not in data:
                data['messages'] = []
            return {**data, 'id': session.id}
        return None

    @staticmethod
    def delete_session(session_id):
        db.collection('lifestyle_sessions').document(session_id).delete()

    @staticmethod
    def delete_user_sessions(user_id):
        sessions = db.collection('lifestyle_sessions').where('user_id', '==', user_id).stream()
        for session in sessions:
            db.collection('lifestyle_sessions').document(session.id).delete()

    @staticmethod
    def add_message(session_id, message):
        session_ref = db.collection('lifestyle_sessions').document(session_id)
        session = session_ref.get()
        if session.exists:
            data = session.to_dict()
            messages = data.get('messages', [])
            messages.append(message)
            session_ref.update({'messages': messages, 'last_updated_at': firestore.SERVER_TIMESTAMP})
        else:
            # If session does not exist, create it with the message
            session_ref.set({'messages': [message], 'last_updated_at': firestore.SERVER_TIMESTAMP}, merge=True)

    @staticmethod
    def update_session_details(session_id, details):
        """Update session with lifestyle-specific details"""
        session_ref = db.collection('lifestyle_sessions').document(session_id)
        session = session_ref.get()
        if session.exists:
            update_data = {**details, 'last_updated_at': firestore.SERVER_TIMESTAMP}
            session_ref.update(update_data)
        else:
            # If session does not exist, create it with the details
            session_ref.set({**details, 'last_updated_at': firestore.SERVER_TIMESTAMP}, merge=True) 