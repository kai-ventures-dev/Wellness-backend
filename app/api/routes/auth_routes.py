from flask import Blueprint, request, jsonify
import pyrebase
from firebase_admin import firestore
from datetime import datetime
import logging
import os
from firebase_admin import auth
from app.config import FIREBASE_CONFIG

# Import guest models for data migration
from app.api.routes.models.guest_models import GuestModel, ensure_collection_exists

auth_blueprint = Blueprint('auth', __name__)
logger = logging.getLogger(__name__)

db = firestore.client()

firebase = pyrebase.initialize_app(FIREBASE_CONFIG)
auth_instance = firebase.auth()

@auth_blueprint.route('/signup/initiate', methods=['POST'])
def signup():
    try:
        data = request.get_json()
        required_fields = ['email', 'password', 'firstName', 'lastName']
        if not all(field in data for field in required_fields):
            return jsonify({
                'status': 'error',
                'message': 'Missing required fields',
                'details': 'Please provide all required information'
            }), 400
            
        # Get guest fingerprint if provided
        guest_fingerprint = data.get('guestFingerprint')
            
        try:
            user = auth_instance.create_user_with_email_and_password(
                data['email'],
                data['password']
            )
            
            # Send verification email
            auth_instance.send_email_verification(user['idToken'])
            
            user_data = {
                'firstName': data['firstName'],
                'lastName': data['lastName'],
                'email': data['email'],
                'createdAt': datetime.now(),
                'lastLogin': datetime.now(),
                'emailVerified': False
            }
            
            # Store guest fingerprint if provided for future data migration
            if guest_fingerprint:
                # Validate fingerprint format to prevent injection
                if not isinstance(guest_fingerprint, str) or len(guest_fingerprint) < 10:
                    logger.warning(f"Invalid fingerprint format: {guest_fingerprint}")
                else:
                    # Store fingerprint for migration after verification
                    user_data['pendingGuestFingerprint'] = guest_fingerprint
                    logger.info(f"Stored guest fingerprint for future migration: {guest_fingerprint}")
            
            db.collection('users').document(user['localId']).set(user_data)
            
            return jsonify({
                'status': 'success',
                'message': 'Account created successfully. Please verify your email.',
                'user': {
                    'uid': user['localId'],
                    'email': user['email'],
                    'firstName': data['firstName'],
                    'lastName': data['lastName']
                }
            }), 201
            
        except Exception as e:
            error_message = str(e)
            if "EMAIL_EXISTS" in error_message:
                return jsonify({
                    'status': 'error',
                    'message': 'Account already exists',
                    'details': 'An account with this email already exists'
                }), 409
            else:
                raise e
                
    except Exception as e:
        logger.error(f"Signup error: {str(e)}")
        return jsonify({
            'status': 'error',
            'message': 'Registration failed',
            'details': str(e)
        }), 500

@auth_blueprint.route('/signup/verify', methods=['POST'])
def verify_signup():
    try:
        data = request.get_json()
        
        if not data.get('email') or not data.get('password'):
            return jsonify({'error': 'Email and password required'}), 400
        
        user = auth_instance.sign_in_with_email_and_password(
            data['email'],
            data['password']
        )
        
        user_info = auth_instance.get_account_info(user['idToken'])
        
        if not user_info['users'][0]['emailVerified']:
            return jsonify({'error': 'Email not verified. Please check your email and verify your account.'}), 400
        
        db.collection('users').document(user['localId']).update({
            'verified': True,
            'lastLogin': datetime.now()
        })
        
        user_data = db.collection('users').document(user['localId']).get().to_dict()
        
        return jsonify({
            'message': 'Email verified successfully',
            'token': user['idToken'],
            'user': {
                'uid': user['localId'],
                'email': user['email'],
                **user_data
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Verification error: {str(e)}")
        return jsonify({'error': str(e)}), 400

@auth_blueprint.route('/signup/resend-verification', methods=['POST'])
def resend_verification():
    try:
        data = request.get_json()
        
        if not data.get('email') or not data.get('password'):
            return jsonify({
                'status': 'error',
                'message': 'Missing credentials',
                'details': 'Email and password are required'
            }), 400
            
        try:
            user = auth_instance.sign_in_with_email_and_password(
                data['email'],
                data['password']
            )
            
            auth_instance.send_email_verification(user['idToken'])
            
            return jsonify({
                'status': 'success',
                'message': 'Verification email sent',
                'details': 'Please check your email to verify your account.'
            }), 200
            
        except Exception as e:
            error_message = str(e)
            if "INVALID_PASSWORD" in error_message:
                return jsonify({
                    'status': 'error',
                    'message': 'Invalid credentials',
                    'details': 'The password is incorrect'
                }), 401
            elif "EMAIL_NOT_FOUND" in error_message:
                return jsonify({
                    'status': 'error',
                    'message': 'Account not found',
                    'details': 'No account exists with this email'
                }), 404
            else:
                logger.error(f"Resend verification error detail: {str(e)}")
                return jsonify({
                    'status': 'error',
                    'message': 'Failed to send verification email',
                    'details': 'Please try again later.'
                }), 500
                
    except Exception as e:
        logger.error(f"Resend verification error: {str(e)}")
        return jsonify({
            'status': 'error',
            'message': 'Failed to send verification email',
            'details': str(e)
        }), 500

# Helper function to migrate guest data to user account
def migrate_guest_data(fingerprint, user_id):
    try:
        # Ensure guest collection exists
        ensure_collection_exists()
        
        # Get guest reference and document
        guest_ref, guest_doc = GuestModel.get_guest(fingerprint)
        
        if not guest_doc.exists:
            logger.warning(f"No guest data found for fingerprint: {fingerprint}")
            return False, "No guest data found"
        
        # Get guest data
        guest_data = guest_doc.to_dict()
        
        # 1. Copy conversation history to user's chat history if it exists
        if 'conversationHistory' in guest_data and guest_data['conversationHistory']:
            logger.info(f"Migrating {len(guest_data['conversationHistory'])} chat messages")
            
            for message in guest_data['conversationHistory']:
                # Add each message to user's chat history
                db.collection('users').document(user_id).collection('chatHistory').add({
                    'timestamp': firestore.SERVER_TIMESTAMP,
                    'userMessage': message.get('userMessage', ''),
                    'assistantResponse': message.get('botResponse', ''),
                    'userId': user_id,
                    'migratedFromGuest': True
                })
        
        # 2. Migrate documents if any
        documents_migrated = 0
        if GuestModel.has_documents(fingerprint):
            # Get all documents
            docs = GuestModel.get_documents(fingerprint)
            
            for doc in docs:
                doc_data = doc.to_dict()
                
                # Create the same document in user's collection
                new_doc = {
                    'filename': doc_data.get('filename', ''),
                    'savedAs': doc_data.get('savedAs', ''),
                    'uploadDate': firestore.SERVER_TIMESTAMP,
                    'extractedText': doc_data.get('extractedText', ''),
                    'storageUrl': doc_data.get('storageUrl', ''),
                    'status': doc_data.get('status', 'processed'),
                    'migratedFromGuest': True
                }
                
                db.collection('users').document(user_id).collection('documents').add(new_doc)
                documents_migrated += 1
        
        # Delete guest data after successful migration
        guest_ref.delete()
        
        # Log success
        logger.info(f"Successfully migrated guest data: {documents_migrated} documents and {len(guest_data.get('conversationHistory', []))} messages")
        
        return True, f"Migrated {documents_migrated} documents and {len(guest_data.get('conversationHistory', []))} messages"
        
    except Exception as e:
        logger.error(f"Error during guest data migration: {str(e)}")
        return False, f"Migration failed: {str(e)}"

# @auth_blueprint.route('/login', methods=['POST'])
# def login():
#     logger.info("Login function called")
#     try:
#         data = request.get_json()
        
#         if not data.get('email') or not data.get('password'):
#             return jsonify({
#                 'status': 'error',
#                 'message': 'Missing credentials',
#                 'details': 'Email and password are required'
#             }), 400
            
#         try:
#             logger.info(f"Login attempt for email: {data.get('email')}") 
#             user = auth_instance.sign_in_with_email_and_password(
#                 data['email'],
#                 data['password']
#             )

#             # Check email verification status
#             user_info = auth_instance.get_account_info(user['idToken'])
#             email_verified = user_info['users'][0]['emailVerified']

#             if not email_verified:
#                 return jsonify({
#                     'status': 'error',
#                     'message': 'Email not verified',
#                     'details': 'Please verify your email before logging in'
#                 }), 403

#             logger.info(f"Firebase authentication successful for user: {user['localId']}")
            
#             user_doc = db.collection('users').document(user['localId']).get()
            
#             if not user_doc.exists:
#                 return jsonify({
#                     'status': 'error',
#                     'message': 'User data not found',
#                     'details': 'Please complete the registration process'
#                 }), 404
                
#             user_data = user_doc.to_dict()
            
#             # Check for pending guest data migration
#             migration_message = None
#             if 'pendingGuestFingerprint' in user_data:
#                 fingerprint = user_data['pendingGuestFingerprint']
                
#                 # Perform migration
#                 success, message = migrate_guest_data(fingerprint, user['localId'])
                
#                 if success:
#                     # Remove the fingerprint after successful migration
#                     db.collection('users').document(user['localId']).update({
#                         'pendingGuestFingerprint': firestore.DELETE_FIELD,
#                         'guestDataMigrated': True,
#                         'guestMigrationDate': datetime.now()
#                     })
#                     migration_message = message
#                 else:
#                     logger.error(f"Guest data migration failed: {message}")
            
#             # Update email verification status in database
#             update_data = {
#                 'emailVerified': True,
#                 'lastLogin': datetime.now()
#             }
            
#             # Add migration info if available
#             if migration_message:
#                 update_data['migrationMessage'] = migration_message
                
#             db.collection('users').document(user['localId']).update(update_data)
            
#             response_data = {
#                 'status': 'success',
#                 'message': 'Login successful',
#                 'user': {
#                     'uid': user['localId'],
#                     'email': user['email'],
#                     'firstName': user_data.get('firstName'),
#                     'lastName': user_data.get('lastName'),
#                     'idToken': user['idToken']
#                 }
#             }
            
#             # Include migration info in response if available
#             if migration_message:
#                 response_data['migrationStatus'] = {
#                     'success': True,
#                     'message': migration_message
#                 }
            
#             return jsonify(response_data), 200
            
#         except Exception as e:
#             error_message = str(e)
#             if "INVALID_PASSWORD" in error_message:
#                 return jsonify({
#                     'status': 'error',
#                     'message': 'Invalid credentials',
#                     'details': 'The password is incorrect'
#                 }), 401
#             elif "EMAIL_NOT_FOUND" in error_message:
#                 return jsonify({
#                     'status': 'error',
#                     'message': 'Account not found',
#                     'details': 'No account exists with this email'
#                 }), 404
#             else:
#                 raise e
                
#     except Exception as e:
#         logger.error(f"Login error: {str(e)}")
#         return jsonify({
#             'status': 'error',
#             'message': 'Login failed',
#             'details': str(e)
#         }), 500


@auth_blueprint.route('/login', methods=['POST'])
def login():
    logger.info("Login function called")
    try:
        data = request.get_json()
        
        if not data.get('email') or not data.get('password'):
            return jsonify({
                'status': 'error',
                'message': 'Missing credentials',
                'details': 'Email and password are required'
            }), 400
            
        try:
            logger.info(f"Login attempt for email: {data.get('email')}") 
            user = auth_instance.sign_in_with_email_and_password(
                data['email'],
                data['password']
            )

            # Check email verification status
            user_info = auth_instance.get_account_info(user['idToken'])
            email_verified = user_info['users'][0]['emailVerified']

            if not email_verified:
                return jsonify({
                    'status': 'error',
                    'message': 'Email not verified',
                    'details': 'Please verify your email before logging in'
                }), 403

            logger.info(f"Firebase authentication successful for user: {user['localId']}")
            
            user_doc = db.collection('users').document(user['localId']).get()
            
            if not user_doc.exists:
                return jsonify({
                    'status': 'error',
                    'message': 'User data not found',
                    'details': 'Please complete the registration process'
                }), 404
                
            user_data = user_doc.to_dict()
            
            # Check for pending guest data migration
            migration_message = None
            migration_stats = None
            
            # Import the migration service
            from app.services.migration_service import migrate_guest_to_user, has_pending_migration
            
            # Check if user has pending migration
            has_migration, fingerprint = has_pending_migration(user['localId'])
            
            if has_migration and fingerprint:
                # Perform migration
                success, message, stats = migrate_guest_to_user(fingerprint, user['localId'])
                
                if success:
                    # Remove the fingerprint after successful migration
                    db.collection('users').document(user['localId']).update({
                        'pendingGuestFingerprint': firestore.DELETE_FIELD,
                        'guestDataMigrated': True,
                        'guestMigrationDate': firestore.SERVER_TIMESTAMP,
                        'guestMigrationStats': stats
                    })
                    migration_message = message
                    migration_stats = stats
                else:
                    logger.error(f"Guest data migration failed: {message}")
                    # We don't remove the fingerprint on failure so it can be retried
            
            # Update email verification status in database
            update_data = {
                'emailVerified': True,
                'lastLogin': firestore.SERVER_TIMESTAMP
            }
            
            # Add migration info if available
            if migration_message:
                update_data['migrationMessage'] = migration_message
                
            db.collection('users').document(user['localId']).update(update_data)
            
            response_data = {
                'status': 'success',
                'message': 'Login successful',
                'user': {
                    'uid': user['localId'],
                    'email': user['email'],
                    'firstName': user_data.get('firstName'),
                    'lastName': user_data.get('lastName'),
                    'idToken': user['idToken']
                }
            }
            
            # Include migration info in response if available
            if migration_message:
                response_data['migrationStatus'] = {
                    'success': True,
                    'message': migration_message
                }
                
                if migration_stats:
                    response_data['migrationStatus']['stats'] = migration_stats
            
            return jsonify(response_data), 200
            
        except Exception as e:
            error_message = str(e)
            if "INVALID_PASSWORD" in error_message:
                return jsonify({
                    'status': 'error',
                    'message': 'Invalid credentials',
                    'details': 'The password is incorrect'
                }), 401
            elif "EMAIL_NOT_FOUND" in error_message:
                return jsonify({
                    'status': 'error',
                    'message': 'Account not found',
                    'details': 'No account exists with this email'
                }), 404
            else:
                raise e
                
    except Exception as e:
        logger.error(f"Login error: {str(e)}")
        return jsonify({
            'status': 'error',
            'message': 'Login failed',
            'details': str(e)
        }), 500


@auth_blueprint.route('/reset-password', methods=['POST'])
def reset_password():
    try:
        data = request.get_json()
        
        if not data.get('email'):
            return jsonify({
                'status': 'error',
                'message': 'Email is required',
                'details': 'Please provide an email address'
            }), 400
            
        try:
            
            auth_instance.send_password_reset_email(data['email'])
            
            return jsonify({
                'status': 'success',
                'message': 'Password reset email sent',
                'details': 'Please check your email to reset your password'
            }), 200
            
        except Exception as e:
            error_message = str(e)
            if "EMAIL_NOT_FOUND" in error_message:
                return jsonify({
                    'status': 'error',
                    'message': 'Account not found',
                    'details': 'No account exists with this email'
                }), 404
            else:
                raise e
                
    except Exception as e:
        logger.error(f"Password reset error: {str(e)}")
        return jsonify({
            'status': 'error',
            'message': 'Failed to send password reset email',
            'details': str(e)
        }), 500
