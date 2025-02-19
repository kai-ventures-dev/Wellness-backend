from flask import Blueprint, request, jsonify
import pyrebase
from firebase_admin import firestore
from datetime import datetime
import logging
import os
from firebase_admin import auth

auth_blueprint = Blueprint('auth', __name__)
logger = logging.getLogger(__name__)

# Initialize Firestore
db = firestore.client()

# Firebase Configuration
firebase_config = {
    "apiKey": os.getenv("FIREBASE_API_KEY"),
    "authDomain": os.getenv("FIREBASE_AUTH_DOMAIN"),
    "databaseURL": os.getenv("FIREBASE_DATABASE_URL"),
    "projectId": os.getenv("FIREBASE_PROJECT_ID"),
    "storageBucket": os.getenv("FIREBASE_STORAGE_BUCKET"),
    "messagingSenderId": os.getenv("FIREBASE_MESSAGING_SENDER_ID"),
    "appId": os.getenv("FIREBASE_APP_ID")
}

# Initialize Firebase Authentication
firebase = pyrebase.initialize_app(firebase_config)
auth_instance = firebase.auth()

@auth_blueprint.route('/signup/initiate', methods=['POST'])
def signup():
    try:
        data = request.get_json()
        # Validate required fields
        required_fields = ['email', 'password', 'firstName', 'lastName']
        if not all(field in data for field in required_fields):
            return jsonify({
                'status': 'error',
                'message': 'Missing required fields',
                'details': 'Please provide all required information'
            }), 400
            
        try:
            # Create user in Firebase Auth
            user = auth_instance.create_user_with_email_and_password(
                data['email'],
                data['password']
            )
            
            # Send verification email
            # auth_instance.send_email_verification(user['idToken'])
            
            # Store user data in Firestore
            user_data = {
                'firstName': data['firstName'],
                'lastName': data['lastName'],
                'email': data['email'],
                'createdAt': datetime.now(),
                'lastLogin': datetime.now()
            }
            
            db.collection('users').document(user['localId']).set(user_data)
            
            return jsonify({
                'status': 'success',
                'message': 'Account created successfully',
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
        
        # Sign in to get the latest user info
        user = auth_instance.sign_in_with_email_and_password(
            data['email'],
            data['password']
        )
        
        # Get the user's info from Firebase Auth
        user_info = auth_instance.get_account_info(user['idToken'])
        
        # Check if email is verified
        if not user_info['users'][0]['emailVerified']:
            return jsonify({'error': 'Email not verified. Please check your email and verify your account.'}), 400
        
        # Update user status in Firestore
        db.collection('users').document(user['localId']).update({
            'verified': True,
            'lastLogin': datetime.now()
        })
        
        # Get user info from Firestore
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
            # Sign in with email and password to get a fresh token
            user = auth_instance.sign_in_with_email_and_password(
                data['email'],
                data['password']
            )
            
            # Send verification email using the fresh token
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
            # Sign in with email and password
            user = auth_instance.sign_in_with_email_and_password(
                data['email'],
                data['password']
            )

            logger.info(f"Firebase authentication successful for user: {user['localId']}")
            
            # Get user info from Firestore
            user_doc = db.collection('users').document(user['localId']).get()
            
            if not user_doc.exists:
                return jsonify({
                    'status': 'error',
                    'message': 'User data not found',
                    'details': 'Please complete the registration process'
                }), 404
                
            user_data = user_doc.to_dict()
            
            return jsonify({
                'status': 'success',
                'message': 'Login successful',
                'user': {
                    'uid': user['localId'],
                    'email': user['email'],
                    'firstName': user_data.get('firstName'),
                    'lastName': user_data.get('lastName'),
                    'idToken': user['idToken']
                }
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
            # Use auth_instance instead of auth for sending reset email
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