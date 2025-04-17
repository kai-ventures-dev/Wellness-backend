"""
guest_routes.py - Handles guest user access and credit management using client-side fingerprinting
"""

import json
import logging
from datetime import datetime, timedelta, timezone
from functools import wraps
import time

from flask import Blueprint, request, jsonify, g
from firebase_admin import firestore
from google.cloud.firestore_v1.base_query import FieldFilter

logger = logging.getLogger(__name__)
db = firestore.client()

# Constants
DEFAULT_CREDITS = 8
GUEST_COLLECTION = 'guestUsers'
CREDIT_EXPIRY_DAYS = 7  # Credits expire after 7 days

guest_routes = Blueprint('guest_routes', __name__)


def ensure_collection_exists():
    """
    Check if the guest users collection exists and create it if not
    """
    try:
        # Check if collection exists by attempting to get one document
        docs = db.collection(GUEST_COLLECTION).limit(1).get()
        return True
    except Exception as e:
        logger.warning(f"Error checking collection: {str(e)}")
        return False


def verify_fingerprint():
    """
    Verify and validate the fingerprint sent from the client
    """
    # Get client-provided fingerprint
    fingerprint = request.args.get('fingerprint') or request.headers.get('X-Fingerprint')
    
    if not fingerprint:
        # Try to get from JSON body if using POST
        if request.is_json:
            data = request.get_json()
            fingerprint = data.get('fingerprint')
    
    if not fingerprint or not isinstance(fingerprint, str) or len(fingerprint) < 10:
        return None, {
            'error': 'Invalid or missing fingerprint',
            'timestamp': datetime.now(timezone.utc).isoformat()
        }
    
    # Sanitize the fingerprint to prevent injection attacks
    # Only allow alphanumeric characters and common separators
    import re
    if not re.match(r'^[a-zA-Z0-9_\-\.]+$', fingerprint):
        return None, {
            'error': 'Fingerprint contains invalid characters',
            'timestamp': datetime.now(timezone.utc).isoformat()
        }
    
    # Collect additional verification data
    ip_address = request.remote_addr
    user_agent = request.headers.get('User-Agent', '')
    
    # ❌ Do NOT include SERVER_TIMESTAMP in nested dict
    fingerprint_data = {
        'fingerprint': fingerprint,
        'ipAddress': ip_address,
        'userAgent': user_agent
        # 'lastVerified' removed here - will be added at the root level
    }
    
    return fingerprint, fingerprint_data


def require_credits(f):
    """
    Decorator to check if guest has available credits before processing request
    """
    @wraps(f)
    def decorated_function(*args, **kwargs):
        # Ensure collection exists
        ensure_collection_exists()
        
        fingerprint, fingerprint_data = verify_fingerprint()
        
        if not fingerprint:
            return jsonify({
                'status': 'error',
                'message': 'Valid fingerprint required',
                'needsFingerprint': True
            }), 400
        
        guest_ref = db.collection(GUEST_COLLECTION).document(fingerprint)
        guest_doc = guest_ref.get()
        
        if not guest_doc.exists:
            return jsonify({
                'status': 'error',
                'message': 'Guest session not found. Please refresh the page.',
                'needsInitialization': True
            }), 404
        
        guest_data = guest_doc.to_dict()
        credits_remaining = guest_data.get('creditsRemaining', 0)
        
        if credits_remaining <= 0:
            return jsonify({
                'status': 'error',
                'message': 'You have used all your free credits. Please sign up to continue.',
                'needsSignup': True
            }), 403
            
        # Store guest data in request context for the view function
        g.guest_data = guest_data
        g.guest_ref = guest_ref
        g.fingerprint = fingerprint
        
        return f(*args, **kwargs)
    
    return decorated_function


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


@guest_routes.route('/initialize', methods=['GET', 'POST'])
def initialize_guest():
    """Initialize or retrieve guest user profile based on fingerprint"""
    try:
        # Ensure collection exists
        ensure_collection_exists()
        
        fingerprint, fingerprint_data = verify_fingerprint()
        
        if not fingerprint:
            return jsonify({
                'status': 'error',
                'message': 'Valid fingerprint required',
                'needsFingerprint': True
            }), 400
        
        # Check if guest already exists
        guest_ref = db.collection(GUEST_COLLECTION).document(fingerprint)
        guest_doc = guest_ref.get()
        
        if guest_doc.exists:
            # Guest exists, update verification data and last active timestamp
            guest_data = guest_doc.to_dict()
            
            # Update verification data - add lastVerified at root level
            guest_ref.update({
                'verificationData': fingerprint_data,
                'lastVerified': firestore.SERVER_TIMESTAMP,  # Added at root level
                'lastActive': firestore.SERVER_TIMESTAMP
            })
            
            # Check if credits have expired
            last_active = guest_data.get('lastActive', None)
            credits_reset = False
            
            if last_active:
                # Convert Firestore timestamp to Python datetime
                last_active_dt = safe_get_datetime(last_active)
                expiration_date = datetime.now(timezone.utc) - timedelta(days=CREDIT_EXPIRY_DAYS)
                
                # Reset credits if expired
                if last_active_dt < expiration_date:
                    guest_ref.update({
                        'creditsRemaining': DEFAULT_CREDITS,
                        'lastActive': firestore.SERVER_TIMESTAMP,
                        'creditsReset': datetime.now(timezone.utc).isoformat()
                    })
                    guest_data['creditsRemaining'] = DEFAULT_CREDITS
                    credits_reset = True
            
            return jsonify({
                'status': 'success',
                'message': 'Existing guest session retrieved',
                'guestId': fingerprint,
                'creditsRemaining': guest_data.get('creditsRemaining', 0),
                'isReturningUser': True,
                'creditsReset': credits_reset
            })
        
        # New guest, create profile
        guest_data = {
            'verificationData': fingerprint_data,
            'lastVerified': firestore.SERVER_TIMESTAMP,  # Added at root level
            'creditsRemaining': DEFAULT_CREDITS,
            'messagesCount': 0,
            'firstSeen': firestore.SERVER_TIMESTAMP,
            'lastActive': firestore.SERVER_TIMESTAMP,
            'conversationHistory': []
        }
        
        guest_ref.set(guest_data)
        
        return jsonify({
            'status': 'success',
            'message': 'New guest session created',
            'guestId': fingerprint,
            'creditsRemaining': DEFAULT_CREDITS,
            'isNewUser': True
        })
        
    except Exception as e:
        logger.error(f"Error initializing guest: {str(e)}")
        return jsonify({
            'status': 'error',
            'message': f'Failed to initialize guest session: {str(e)}'
        }), 500


@guest_routes.route('/use-credit', methods=['POST'])
@require_credits
def use_credit():
    """Deduct one credit when a message is sent"""
    try:
        # Get the message from request
        data = request.get_json()
        if not data or 'message' not in data:
            return jsonify({
                'status': 'error',
                'message': 'No message provided'
            }), 400
        
        user_message = data.get('message')
        
        # Validate message content
        if not isinstance(user_message, str) or len(user_message.strip()) == 0:
            return jsonify({
                'status': 'error',
                'message': 'Invalid or empty message'
            }), 400
        
        # Get guest data from decorator
        guest_ref = g.guest_ref
        guest_data = g.guest_data
        
        # Check for spam or abuse (simple rate limiting)
        last_message_time = guest_data.get('lastMessageTime')
        if last_message_time:
            try:
                # Convert to datetime if it's a Firestore timestamp
                last_msg_time = safe_get_datetime(last_message_time)
                
                # If the last message was less than 1 second ago, reject
                now = datetime.now(timezone.utc)
                if (now - last_msg_time).total_seconds() < 1:
                    return jsonify({
                        'status': 'error',
                        'message': 'Please wait before sending another message'
                    }), 429
            except Exception as e:
                logger.warning(f"Error in rate limiting check: {str(e)}. Continuing...")
                # Continue execution even if rate limiting check fails
        
        # Deduct credit
        current_credits = guest_data.get('creditsRemaining', 0)
        new_credits = max(0, current_credits - 1)
        
        # Bot response - in a real system, this would come from your AI service
        bot_response = "Thank you! We've received your report. A visual graph and smart suggestions are on the way to help you understand your health and talk to your doctor better."
        
        # Prepare conversation entry without SERVER_TIMESTAMP in nested dict
        conversation_entry = {
            'userMessage': user_message,
            'botResponse': bot_response,
            'timestamp': datetime.now(timezone.utc).isoformat()  # Use timezone-aware string
        }
        
        # Update the guest document
        guest_ref.update({
            'creditsRemaining': new_credits,
            'lastMessageTime': firestore.SERVER_TIMESTAMP,
            'lastActive': firestore.SERVER_TIMESTAMP,
            'messagesCount': firestore.Increment(1),
            'conversationHistory': firestore.ArrayUnion([conversation_entry])
        })
        
        # Create JSON-serializable response
        result = {
            'status': 'success',
            'message': 'Credit used successfully',
            'creditsRemaining': new_credits,
            'response': bot_response,
            'needsSignup': new_credits <= 0,
            'timestamp': datetime.now(timezone.utc).isoformat()
        }
        
        return jsonify(result)
    
    except Exception as e:
        logger.error(f"Error using credit: {str(e)}")
        return jsonify({
            'status': 'error',
            'message': f'Failed to process message: {str(e)}'
        }), 500


@guest_routes.route('/status', methods=['GET'])
def get_guest_status():
    """Get current credit status for guest user"""
    try:
        # Ensure collection exists
        ensure_collection_exists()
        
        fingerprint, fingerprint_data = verify_fingerprint()
        
        if not fingerprint:
            return jsonify({
                'status': 'error',
                'message': 'Valid fingerprint required',
                'needsFingerprint': True
            }), 400
        
        guest_ref = db.collection(GUEST_COLLECTION).document(fingerprint)
        guest_doc = guest_ref.get()
        
        if not guest_doc.exists:
            return jsonify({
                'status': 'success',
                'message': 'Guest not found, needs initialization',
                'needsInitialization': True,
                'guestId': fingerprint
            })
        
        guest_data = guest_doc.to_dict()
        
        # Handle case where guest_data might be None
        if not guest_data:
            return jsonify({
                'status': 'error',
                'message': 'Guest data is corrupted, needs reinitialization',
                'needsInitialization': True,
                'guestId': fingerprint
            })
        
        # Update last active timestamp and verification data
        guest_ref.update({
            'verificationData': fingerprint_data,
            'lastVerified': firestore.SERVER_TIMESTAMP,  # Added at root level
            'lastActive': firestore.SERVER_TIMESTAMP
        })
        
        return jsonify({
            'status': 'success',
            'guestId': fingerprint,
            'creditsRemaining': guest_data.get('creditsRemaining', 0),
            'messagesCount': guest_data.get('messagesCount', 0),
            'needsSignup': guest_data.get('creditsRemaining', 0) <= 0
        })
        
    except Exception as e:
        logger.error(f"Error getting guest status: {str(e)}")
        return jsonify({
            'status': 'error',
            'message': f'Failed to get guest status: {str(e)}'
        }), 500


# Simple admin endpoint to reset credits for testing
@guest_routes.route('/reset-credits', methods=['POST'])
def reset_credits_admin():
    """Admin endpoint to reset credits for testing"""
    try:
        # Get fingerprint from request
        data = request.get_json()
        fingerprint = data.get('guestId')
        
        if not fingerprint:
            return jsonify({'error': 'No guest ID provided'}), 400
            
        guest_ref = db.collection(GUEST_COLLECTION).document(fingerprint)
        guest_doc = guest_ref.get()
        
        if not guest_doc.exists:
            return jsonify({'error': 'Guest not found'}), 404
            
        guest_ref.update({
            'creditsRemaining': DEFAULT_CREDITS,
            'lastActive': firestore.SERVER_TIMESTAMP
        })
        
        return jsonify({
            'status': 'success',
            'message': f'Credits reset to {DEFAULT_CREDITS} for guest {fingerprint}'
        })
        
    except Exception as e:
        logger.error(f"Error resetting credits: {str(e)}")
        return jsonify({
            'status': 'error',
            'message': f'Failed to reset credits: {str(e)}'
        }), 500