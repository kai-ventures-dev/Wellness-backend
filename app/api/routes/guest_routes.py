"""
guest_routes.py - Handles guest user access and credit management using client-side fingerprinting
"""

import logging
from functools import wraps
import asyncio
from flask import Blueprint, request, jsonify, g
from firebase_admin import firestore

# Import services and models
from .services.guest_services import (
    verify_fingerprint, initialize_guest_session,
    process_message, process_file_upload, process_chat_message, 
    format_chat_history, format_documents,
    process_file_with_message  # New function for handling file+message
)
from .models.guest_models import (
    GuestModel, ensure_collection_exists, DEFAULT_CREDITS, 
    FILE_UPLOAD_CREDITS
)

logger = logging.getLogger(__name__)
db = firestore.client()

guest_routes = Blueprint('guest_routes', __name__)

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
        
        guest_ref = db.collection('guestUsers').document(fingerprint)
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
        
        result = initialize_guest_session(fingerprint, fingerprint_data)
        return jsonify(result)
        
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
        
        # Process the message
        result, status_code = process_message(user_message, guest_ref, guest_data, g.fingerprint)
        return jsonify(result), status_code
    
    except Exception as e:
        logger.error(f"Error using credit: {str(e)}")
        return jsonify({
            'status': 'error',
            'message': f'Failed to process message: {str(e)}'
        }), 500


@guest_routes.route('/upload-file', methods=['POST'])
@require_credits
def upload_file():
    """Upload and analyze a file for a guest user, consuming credits"""
    try:
        # Get guest data from decorator
        guest_ref = g.guest_ref
        guest_data = g.guest_data
        fingerprint = g.fingerprint
        
        # Check for file in request
        if 'file' not in request.files:
            return jsonify({
                'status': 'error',
                'message': 'No file uploaded'
            }), 400
        
        file = request.files['file']
        if not file or not file.filename:
            return jsonify({
                'status': 'error',
                'message': 'Invalid file'
            }), 400
        
        # Get user message if provided
        user_message = request.form.get('message', '')
        
        # If user has provided a message, use the combined processing function
        if user_message and user_message.strip():
            # Process file with message (synchronously wrap the async function)
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            result, status_code = loop.run_until_complete(
                process_file_with_message(file, user_message, guest_ref, guest_data, fingerprint)
            )
            loop.close()
            return jsonify(result), status_code
        
        # Check file type - only accept PDF, PNG, or JPG
        allowed_extensions = {'pdf', 'png', 'jpg', 'jpeg'}
        file_ext = file.filename.rsplit('.', 1)[1].lower() if '.' in file.filename else ''
        
        if file_ext not in allowed_extensions:
            return jsonify({
                'status': 'error',
                'message': 'Invalid file type. Only PDF, PNG, or JPG files are allowed.'
            }), 400
        
        # Process file upload (synchronously wrap the async function)
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        result, status_code = loop.run_until_complete(
            process_file_upload(file, guest_ref, guest_data, fingerprint)
        )
        loop.close()
        
        return jsonify(result), status_code
    
    except Exception as e:
        logger.error(f"Error in upload_file: {str(e)}")
        return jsonify({
            'status': 'error',
            'message': f'Failed to upload file: {str(e)}'
        }), 500


@guest_routes.route('/chat', methods=['POST'])
@require_credits
def guest_chat():
    """Process a chat message for a guest user, decrementing credits"""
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
        fingerprint = g.fingerprint
        
        # Process the chat message
        result, status_code = process_chat_message(user_message, guest_ref, guest_data, fingerprint)
        return jsonify(result), status_code
        
    except Exception as e:
        logger.error(f"Error in guest chat: {str(e)}")
        return jsonify({
            'status': 'error',
            'message': f'Failed to process message: {str(e)}'
        }), 500


@guest_routes.route('/chat-history', methods=['GET'])
def guest_chat_history():
    """Get chat history for a guest user"""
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
        
        guest_ref, guest_doc = GuestModel.get_guest(fingerprint)
        
        if not guest_doc.exists:
            return jsonify({
                'status': 'success',
                'message': 'Guest not found, no chat history available',
                'data': {
                    'history': []
                }
            })
        
        guest_data = guest_doc.to_dict()
        
        # Update last active timestamp
        GuestModel.update_last_active(guest_ref)
        
        # Get conversation history
        conversation_history = guest_data.get('conversationHistory', [])
        
        # Format history for the response
        formatted_history = format_chat_history(conversation_history)
        
        # Check if the user has any documents
        has_documents = GuestModel.has_documents(fingerprint)
        
        return jsonify({
            'status': 'success',
            'data': {
                'history': formatted_history,
                'creditsRemaining': guest_data.get('creditsRemaining', 0),
                'hasDocuments': has_documents
            }
        })
        
    except Exception as e:
        logger.error(f"Error getting guest chat history: {str(e)}")
        return jsonify({
            'status': 'error',
            'message': f'Failed to get chat history: {str(e)}'
        }), 500


@guest_routes.route('/chat-clear', methods=['DELETE'])
def guest_clear_history():
    """Clear chat history for a guest user"""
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
        
        guest_ref, guest_doc = GuestModel.get_guest(fingerprint)
        
        if not guest_doc.exists:
            return jsonify({
                'status': 'error',
                'message': 'Guest not found',
                'needsInitialization': True
            }), 404
        
        # Clear conversation history
        GuestModel.clear_conversation_history(guest_ref)
        
        return jsonify({
            'status': 'success',
            'message': 'Chat history cleared successfully'
        })
        
    except Exception as e:
        logger.error(f"Error clearing guest chat history: {str(e)}")
        return jsonify({
            'status': 'error',
            'message': f'Failed to clear chat history: {str(e)}'
        }), 500


@guest_routes.route('/documents', methods=['GET'])
def guest_documents():
    """Get documents for a guest user"""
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
        
        guest_ref, guest_doc = GuestModel.get_guest(fingerprint)
        
        if not guest_doc.exists:
            return jsonify({
                'status': 'error',
                'message': 'Guest not found',
                'needsInitialization': True
            }), 404
        
        # Get documents
        docs = GuestModel.get_documents(fingerprint)
            
        # Format documents
        documents = format_documents(docs)
        
        # Update last active timestamp
        GuestModel.update_last_active(guest_ref)
        
        return jsonify({
            'status': 'success',
            'data': {
                'documents': documents,
                'creditsRemaining': guest_doc.to_dict().get('creditsRemaining', 0)
            }
        })
        
    except Exception as e:
        logger.error(f"Error getting guest documents: {str(e)}")
        return jsonify({
            'status': 'error',
            'message': f'Failed to get documents: {str(e)}'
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
        
        guest_ref, guest_doc = GuestModel.get_guest(fingerprint)
        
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
        
        # Check if the user has any documents
        has_documents = GuestModel.has_documents(fingerprint)
        
        # Update last active timestamp and verification data
        GuestModel.update_verification(guest_ref, fingerprint_data)
        
        return jsonify({
            'status': 'success',
            'guestId': fingerprint,
            'creditsRemaining': guest_data.get('creditsRemaining', 0),
            'messagesCount': guest_data.get('messagesCount', 0),
            'needsSignup': guest_data.get('creditsRemaining', 0) <= 0,
            'hasDocuments': has_documents,
            'fileUploadCreditCost': FILE_UPLOAD_CREDITS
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
            
        guest_ref, guest_doc = GuestModel.get_guest(fingerprint)
        
        if not guest_doc.exists:
            return jsonify({'error': 'Guest not found'}), 404
            
        GuestModel.reset_credits(guest_ref)
        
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