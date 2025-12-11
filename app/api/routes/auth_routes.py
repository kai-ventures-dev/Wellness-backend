from flask import Blueprint, request, jsonify, make_response
import pyrebase
from firebase_admin import firestore, storage
from datetime import datetime, timedelta
import logging
import os
from firebase_admin import auth
from app.config import FIREBASE_CONFIG
import uuid
from functools import wraps
import traceback

from app.api.routes.models.guest_models import GuestModel, ensure_collection_exists

from .services.migration_service import migrate_guest_to_user, has_pending_migration

auth_blueprint = Blueprint('auth', __name__)
logger = logging.getLogger(__name__)

db = firestore.client()

firebase = pyrebase.initialize_app(FIREBASE_CONFIG)
auth_instance = firebase.auth()

bucket = storage.bucket()  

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
            
            # Get user data from Firestore including photoURL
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
                    'idToken': user['idToken'],
                    'photoURL': user_data.get('photoURL')  # Include photoURL in response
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


@auth_blueprint.route('/social-login', methods=['POST'])
def social_login():
    """
    Handle social login (Google, etc.) from frontend
    Expects user data and access token from Firebase Auth
    """
    try:
        data = request.get_json()
        
        if not data.get('user') or not data.get('accessToken'):
            return jsonify({
                'status': 'error',
                'message': 'Missing required data',
                'details': 'User data and access token are required'
            }), 400
        
        user_data = data['user']
        access_token = data['accessToken']
        
        # Validate required user fields
        required_fields = ['uid', 'email', 'provider']
        if not all(field in user_data for field in required_fields):
            return jsonify({
                'status': 'error',
                'message': 'Invalid user data',
                'details': 'User data must contain uid, email, and provider'
            }), 400
        
        # Verify the Firebase token
        try:
            decoded_token = auth.verify_id_token(access_token)
            if decoded_token['uid'] != user_data['uid']:
                return jsonify({
                    'status': 'error',
                    'message': 'Token mismatch',
                    'details': 'Access token does not match user ID'
                }), 401
        except Exception as e:
            logger.error(f"Token verification failed: {str(e)}")
            return jsonify({
                'status': 'error',
                'message': 'Invalid access token',
                'details': 'The provided access token is invalid or expired'
            }), 401
        
        # Check if user exists in Firestore
        user_doc = db.collection('users').document(user_data['uid']).get()
        
        if user_doc.exists:
            # User exists - update last login and return user data
            existing_user_data = user_doc.to_dict()
            
            # Update user data
            update_data = {
                'lastLogin': firestore.SERVER_TIMESTAMP,
                'emailVerified': user_data.get('emailVerified', True),
                'provider': user_data['provider']
            }
            
            # Update profile information if provided
            if user_data.get('firstName'):
                update_data['firstName'] = user_data['firstName']
            if user_data.get('lastName'):
                update_data['lastName'] = user_data['lastName']
            if user_data.get('displayName'):
                update_data['displayName'] = user_data['displayName']
            if user_data.get('photoURL'):
                update_data['photoURL'] = user_data['photoURL']
                
            db.collection('users').document(user_data['uid']).update(update_data)
            
            response_data = {
                'status': 'success',
                'message': 'Social login successful',
                'user': {
                    'uid': user_data['uid'],
                    'email': user_data['email'],
                    'firstName': existing_user_data.get('firstName') or user_data.get('firstName'),
                    'lastName': existing_user_data.get('lastName') or user_data.get('lastName'),
                    'displayName': existing_user_data.get('displayName') or user_data.get('displayName'),
                    'photoURL': existing_user_data.get('photoURL') or user_data.get('photoURL'),
                    'provider': user_data['provider'],
                    'idToken': access_token
                }
            }
            
            return jsonify(response_data), 200
            
        else:
            # User doesn't exist - create new user
            new_user_data = {
                'email': user_data['email'],
                'firstName': user_data.get('firstName', ''),
                'lastName': user_data.get('lastName', ''),
                'displayName': user_data.get('displayName', ''),
                'photoURL': user_data.get('photoURL', ''),
                'emailVerified': user_data.get('emailVerified', True),
                'provider': user_data['provider'],
                'createdAt': firestore.SERVER_TIMESTAMP,
                'lastLogin': firestore.SERVER_TIMESTAMP
            }
            
            db.collection('users').document(user_data['uid']).set(new_user_data)
            
            return jsonify({
                'status': 'success',
                'message': 'Social login successful - new account created',
                'user': {
                    'uid': user_data['uid'],
                    'email': user_data['email'],
                    'firstName': user_data.get('firstName', ''),
                    'lastName': user_data.get('lastName', ''),
                    'displayName': user_data.get('displayName', ''),
                    'photoURL': user_data.get('photoURL', ''),
                    'provider': user_data['provider'],
                    'idToken': access_token
                }
            }), 201
            
    except Exception as e:
        logger.error(f"Social login error: {str(e)}")
        return jsonify({
            'status': 'error',
            'message': 'Social login failed',
            'details': str(e)
        }), 500


@auth_blueprint.route('/reset-password', methods=['POST'])
def reset_password():
    """
    Send password reset email. This endpoint can be used in two scenarios:
    1. Unauthenticated user (forgot password)
    2. Authenticated user (reset from profile)
    """
    try:
        data = request.get_json()
        
        # Check for email in request body
        email = data.get('email')
        
        # If no email in body, try to get from auth token
        if not email:
            # Get authorization header
            authorization = request.headers.get('Authorization')
            if authorization and authorization.startswith('Bearer '):
                try:
                    # Verify Firebase token
                    token = authorization.split(' ')[1]
                    decoded_token = auth.verify_id_token(token)
                    user_id = decoded_token['uid']
                    
                    # Get user email from Firestore
                    user_doc = db.collection('users').document(user_id).get()
                    if user_doc.exists:
                        email = user_doc.to_dict().get('email')
                except Exception as e:
                    logger.warning(f"Token verification failed: {str(e)}")
                    # Continue with email from request body
        
        if not email:
            return jsonify({
                'status': 'error',
                'message': 'Email is required',
                'details': 'Please provide an email address'
            }), 400
            
        try:
            # Send password reset email using Firebase
            auth_instance.send_password_reset_email(email)
            
            # Log the action
            logger.info(f"Password reset email sent to: {email}")
            
            # Update password reset request timestamp if user is authenticated
            if 'user_id' in locals():
                db.collection('users').document(user_id).update({
                    'lastPasswordResetRequest': firestore.SERVER_TIMESTAMP
                })
            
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
            elif "TOO_MANY_ATTEMPTS_TRY_LATER" in error_message:
                return jsonify({
                    'status': 'error',
                    'message': 'Too many attempts',
                    'details': 'Please try again later'
                }), 429
            else:
                raise e
                
    except Exception as e:
        logger.error(f"Password reset error: {str(e)}")
        return jsonify({
            'status': 'error',
            'message': 'Failed to send password reset email',
            'details': str(e)
        }), 500

@auth_blueprint.route('/profile/update', methods=['POST', 'PUT'])
def update_profile():
    try:
        # Get authorization header
        authorization = request.headers.get('Authorization')
        if not authorization or not authorization.startswith('Bearer '):
            return jsonify({
                'status': 'error',
                'message': 'No valid authorization header'
            }), 401

        # Verify Firebase token
        token = authorization.split(' ')[1]
        try:
            decoded_token = auth.verify_id_token(token)
            user_id = decoded_token['uid']
        except Exception as e:
            return jsonify({
                'status': 'error',
                'message': f'Invalid token: {str(e)}'
            }), 401

        # Get request data
        data = request.get_json()
        
        # Fields that can be updated
        allowed_fields = ['firstName', 'lastName']
        update_data = {}
        
        # Only update allowed fields
        for field in allowed_fields:
            if field in data:
                update_data[field] = data[field]

        if not update_data:
            return jsonify({
                'status': 'error',
                'message': 'No valid fields to update'
            }), 400

        # Update user profile in Firestore
        db.collection('users').document(user_id).update({
            **update_data,
            'lastUpdated': firestore.SERVER_TIMESTAMP
        })

        return jsonify({
            'status': 'success',
            'message': 'Profile updated successfully',
            'user': {
                'uid': user_id,
                **update_data
            }
        }), 200

    except Exception as e:
        logger.error(f"Profile update error: {str(e)}")
        return jsonify({
            'status': 'error',
            'message': 'Failed to update profile',
            'details': str(e)
        }), 500

@auth_blueprint.route('/password/update', methods=['POST'])
def update_password():
    try:
        # Get authorization header
        authorization = request.headers.get('Authorization')
        if not authorization or not authorization.startswith('Bearer '):
            return jsonify({
                'status': 'error',
                'message': 'No valid authorization header'
            }), 401

        # Get request data
        data = request.get_json()
        if not data or not data.get('currentPassword') or not data.get('newPassword'):
            return jsonify({
                'status': 'error',
                'message': 'Current password and new password are required'
            }), 400

        # Get user ID from token
        token = authorization.split(' ')[1]
        decoded_token = auth.verify_id_token(token)
        user_id = decoded_token['uid']

        # Get user email from Firestore
        user_doc = db.collection('users').document(user_id).get()
        if not user_doc.exists:
            return jsonify({
                'status': 'error',
                'message': 'User not found'
            }), 404

        user_data = user_doc.to_dict()
        user_email = user_data.get('email')

        try:
            # Sign in and get the ID token
            user = auth_instance.sign_in_with_email_and_password(
                user_email,
                data['currentPassword']
            )
            
            # Use the ID token to update password
            auth_instance.send_password_reset_email(user_email)

            # Update timestamp in Firestore
            db.collection('users').document(user_id).update({
                'passwordLastChanged': firestore.SERVER_TIMESTAMP
            })

            return jsonify({
                'status': 'success',
                'message': 'Password reset email sent. Please check your email to complete the password change.'
            }), 200

        except Exception as e:
            error_message = str(e)
            if "INVALID_PASSWORD" in error_message:
                return jsonify({
                    'status': 'error',
                    'message': 'Current password is incorrect'
                }), 401
            else:
                logger.error(f"Password update failed: {str(e)}")
                return jsonify({
                    'status': 'error',
                    'message': 'Failed to update password',
                    'details': str(e)
                }), 500

    except Exception as e:
        logger.error(f"Password update error: {str(e)}")
        return jsonify({
            'status': 'error',
            'message': 'Failed to update password',
            'details': str(e)
        }), 500

def require_auth(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        auth_header = request.headers.get('Authorization')
        
        # Log headers for debugging
        logger.debug(f"Received headers: {dict(request.headers)}")
        
        if not auth_header:
            logger.error("No Authorization header present")
            return jsonify({'status': 'error', 'message': 'No authorization header'}), 401
        
        if not auth_header.startswith('Bearer '):
            logger.error("Invalid Authorization header format")
            return jsonify({'status': 'error', 'message': 'Invalid authorization format'}), 401
        
        token = auth_header.split(' ')[1]
        try:
            decoded_token = auth.verify_id_token(token)
            request.user = decoded_token
            return f(*args, **kwargs)
        except Exception as e:
            logger.error(f"Token verification failed: {str(e)}")
            return jsonify({'status': 'error', 'message': 'Invalid token'}), 401
    return decorated

@auth_blueprint.route('/profile/update-photo', methods=['POST', 'OPTIONS'])
def update_profile_photo():
    if request.method == 'OPTIONS':
        return jsonify({'status': 'success'}), 200

    try:
        # Log request details
        logger.info("Starting photo upload process")

        # Get authorization header
        authorization = request.headers.get('Authorization')
        if not authorization or not authorization.startswith('Bearer '):
            logger.error("Missing or invalid authorization header")
            return jsonify({
                'status': 'error',
                'message': 'No valid authorization header'
            }), 401

        # Verify token
        try:
            token = authorization.split(' ')[1]
            decoded_token = auth.verify_id_token(token)
            user_id = decoded_token['uid']
        except Exception as e:
            logger.error(f"Token verification failed: {str(e)}")
            return jsonify({
                'status': 'error',
                'message': 'Invalid token',
                'details': str(e)
            }), 401

        # Check for file
        if 'photo' not in request.files:
            logger.error("No photo file in request")
            return jsonify({
                'status': 'error',
                'message': 'No file provided'
            }), 400

        photo = request.files['photo']
        
        # Validate file
        if not photo.filename:
            logger.error("Empty filename")
            return jsonify({
                'status': 'error',
                'message': 'No filename provided'
            }), 400

        if not allowed_file(photo.filename):
            logger.error(f"Invalid file type: {photo.filename}")
            return jsonify({
                'status': 'error',
                'message': 'Invalid file type. Only images are allowed (jpg, jpeg, png)'
            }), 400

        try:
            # Get bucket
            bucket = storage.bucket()
            
            # Generate filename with user_id to ensure unique path
            file_extension = photo.filename.rsplit('.', 1)[1].lower()
            filename = f"profile_photos/{user_id}/{datetime.now().timestamp()}_{str(uuid.uuid4())[:8]}.{file_extension}"

            # Create blob
            blob = bucket.blob(filename)
            
            # Set content type
            content_type = photo.content_type or 'image/jpeg'
            blob.content_type = content_type

            # Upload file
            try:
                photo_content = photo.read()
                blob.upload_from_string(
                    photo_content,
                    content_type=content_type
                )
            except Exception as upload_err:
                logger.error(f"Upload to Firebase failed: {str(upload_err)}")
                return jsonify({
                    'status': 'error',
                    'message': 'Failed to upload to storage',
                    'details': str(upload_err)
                }), 500

            try:
                # Get the direct download URL
                photo_url = f"https://storage.googleapis.com/{bucket.name}/{filename}"
                
                # Check if user document exists
                user_doc = db.collection('users').document(user_id).get()
                
                if user_doc.exists:
                    # Update existing user document
                    db.collection('users').document(user_id).update({
                        'photoURL': photo_url,
                        'lastUpdated': firestore.SERVER_TIMESTAMP
                    })
                else:
                    # Create new user document if it doesn't exist
                    logger.warning(f"User document not found for {user_id}, creating new document")
                    
                    # Get user info from Firebase Auth
                    try:
                        user_record = auth.get_user(user_id)
                        new_user_data = {
                            'email': user_record.email,
                            'firstName': user_record.display_name.split()[0] if user_record.display_name else '',
                            'lastName': ' '.join(user_record.display_name.split()[1:]) if user_record.display_name and len(user_record.display_name.split()) > 1 else '',
                            'displayName': user_record.display_name or '',
                            'photoURL': photo_url,
                            'emailVerified': user_record.email_verified,
                            'createdAt': firestore.SERVER_TIMESTAMP,
                            'lastLogin': firestore.SERVER_TIMESTAMP,
                            'lastUpdated': firestore.SERVER_TIMESTAMP
                        }
                        
                        db.collection('users').document(user_id).set(new_user_data)
                        logger.info(f"Created new user document for {user_id}")
                        
                    except Exception as auth_err:
                        logger.error(f"Failed to get user info from Firebase Auth: {str(auth_err)}")
                        # Create minimal user document
                        minimal_user_data = {
                            'photoURL': photo_url,
                            'lastUpdated': firestore.SERVER_TIMESTAMP,
                            'createdAt': firestore.SERVER_TIMESTAMP
                        }
                        db.collection('users').document(user_id).set(minimal_user_data)
                        logger.info(f"Created minimal user document for {user_id}")

                return jsonify({
                    'status': 'success',
                    'message': 'Profile photo updated successfully',
                    'photoURL': photo_url
                }), 200

            except Exception as db_err:
                logger.error(f"Failed to update database: {str(db_err)}")
                # Try to delete the uploaded file if database update fails
                try:
                    blob.delete()
                except:
                    pass
                return jsonify({
                    'status': 'error',
                    'message': 'Failed to update user profile',
                    'details': str(db_err)
                }), 500

        except Exception as upload_error:
            logger.error(f"File upload error: {str(upload_error)}")
            logger.error(traceback.format_exc())
            return jsonify({
                'status': 'error',
                'message': 'Failed to upload file',
                'details': str(upload_error)
            }), 500

    except Exception as e:
        logger.error(f"Profile photo update error: {str(e)}")
        logger.error(traceback.format_exc())
        return jsonify({
            'status': 'error',
            'message': 'Failed to update profile photo',
            'details': str(e)
        }), 500

def allowed_file(filename):
    """Check if the file type is allowed"""
    ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg'}
    return '.' in filename and \
           filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS
