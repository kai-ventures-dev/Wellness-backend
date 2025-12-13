import os
import logging
import firebase_admin
from firebase_admin import credentials, storage
from flask import Flask, send_from_directory, request, Response
from flask_cors import CORS
from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Initialize Firebase BEFORE importing any routes that depend on it
def initialize_firebase():
    """Initialize Firebase Admin SDK with proper credential handling for Cloud Run and local dev."""
    try:
        # Check if Firebase is already initialized
        if len(firebase_admin._apps) > 0:
            logger.info("Firebase Admin SDK already initialized")
            return
        
        storage_bucket = os.getenv('FIREBASE_STORAGE_BUCKET')
        if not storage_bucket:
            raise ValueError("FIREBASE_STORAGE_BUCKET environment variable is not set")
        
        # Try Application Default Credentials first (for Cloud Run)
        try:
            cred = credentials.ApplicationDefault()
            firebase_admin.initialize_app(cred, {
                'storageBucket': storage_bucket
            })
            logger.info(f"Firebase initialized using Application Default Credentials with bucket: {storage_bucket}")
        except Exception as adc_error:
            # Fallback to certificate-based credentials (for local development)
            logger.info(f"Application Default Credentials not available, trying certificate credentials: {str(adc_error)}")
            
            # Check for required certificate environment variables
            required_vars = [
                'GOOGLE_CLOUD_PROJECT',
                'FIREBASE_PRIVATE_KEY_ID',
                'FIREBASE_PRIVATE_KEY',
                'FIREBASE_CLIENT_EMAIL',
                'FIREBASE_CLIENT_ID',
                'FIREBASE_CLIENT_CERT_URL'
            ]
            missing_vars = [var for var in required_vars if not os.getenv(var)]
            
            if missing_vars:
                raise ValueError(f"Missing required environment variables for certificate credentials: {', '.join(missing_vars)}")
            
            cred = credentials.Certificate({
                "type": "service_account",
                "project_id": os.getenv('GOOGLE_CLOUD_PROJECT'),
                "private_key_id": os.getenv('FIREBASE_PRIVATE_KEY_ID'),
                "private_key": os.getenv('FIREBASE_PRIVATE_KEY').replace('\\n', '\n'),
                "client_email": os.getenv('FIREBASE_CLIENT_EMAIL'),
                "client_id": os.getenv('FIREBASE_CLIENT_ID'),
                "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                "token_uri": "https://oauth2.googleapis.com/token",
                "auth_provider_x509_cert_url": "https://www.googleapis.com/oauth2/v1/certs",
                "client_x509_cert_url": os.getenv('FIREBASE_CLIENT_CERT_URL')
            })
            
            firebase_admin.initialize_app(cred, {
                'storageBucket': storage_bucket
            })
            logger.info(f"Firebase initialized using certificate credentials with bucket: {storage_bucket}")
        
        # Test storage bucket access
        try:
            bucket = storage.bucket()
            logger.info(f"Successfully verified Firebase Storage bucket access: {bucket.name}")
        except Exception as e:
            logger.warning(f"Could not verify storage bucket access: {str(e)}")
            # Don't raise here - bucket access will be tested when needed
            
    except Exception as e:
        logger.error(f"Firebase initialization error: {str(e)}")
        raise

# Initialize Firebase first
initialize_firebase()

# Now import routes (they depend on Firebase being initialized)
from app.api.routes.routes_m import routes_blueprint
from app.api.routes.health_tracking import health_blueprint
from app.api.routes.questions_generator import questions_blueprint
from app.api.routes.auth_routes import auth_blueprint
from app.api.routes.chat_routes import chat_blueprint
from app.api.routes.guest_routes import guest_routes
from app.api.routes.health_recommendations import recommendations_blueprint
from app.services.health_impact_analyzer import HealthImpactAnalyzer

app = Flask(__name__)

# Configure CORS with explicit settings for preflight requests
# Allow specific production origin and localhost for development
allowed_origins = [
    "https://wellness-app-test.web.app",
    "http://localhost:5173",  # Vite default dev server
    "http://localhost:3000",  # Common React dev server
    "http://127.0.0.1:5173",
    "http://127.0.0.1:3000"
]

# Allow environment variable override for additional origins
if os.getenv('CORS_ALLOWED_ORIGINS'):
    additional_origins = os.getenv('CORS_ALLOWED_ORIGINS').split(',')
    allowed_origins.extend([origin.strip() for origin in additional_origins])

# Configure CORS - flask-cors will handle all CORS headers automatically
CORS(app, 
     resources={r"/*": {
         "origins": allowed_origins,
         "methods": ["GET", "POST", "PUT", "DELETE", "OPTIONS", "PATCH"],
         "allow_headers": ["Content-Type", "Authorization", "X-Requested-With", "X-Fingerprint"],
         "expose_headers": ["Content-Type"],
         "supports_credentials": True,  # Set to True to support cookies/auth headers
         "max_age": 3600  # Cache preflight requests for 1 hour
     }})

# Log CORS configuration for debugging
logger.info(f"CORS configured with allowed origins: {allowed_origins}")

app.static_folder = 'app/static'

app.register_blueprint(routes_blueprint, url_prefix='/api')
app.register_blueprint(health_blueprint, url_prefix='/api/health')
app.register_blueprint(questions_blueprint, url_prefix='/api/questions')
app.register_blueprint(auth_blueprint, url_prefix='/api/auth')
app.register_blueprint(chat_blueprint, url_prefix='/api/chat')
app.register_blueprint(guest_routes, url_prefix='/api/guest')
app.register_blueprint(recommendations_blueprint, url_prefix='/api/recommendations')

# Add before_request handler to explicitly handle OPTIONS preflight requests
@app.before_request
def handle_preflight():
    """Explicitly handle OPTIONS preflight requests to ensure CORS headers are set"""
    if request.method == 'OPTIONS':
        origin = request.headers.get('Origin')
        
        # Check if origin is allowed
        is_allowed = False
        if origin:
            if origin in allowed_origins:
                is_allowed = True
            elif os.getenv('CORS_ALLOWED_ORIGINS'):
                env_origins = [o.strip() for o in os.getenv('CORS_ALLOWED_ORIGINS').split(',')]
                if origin in env_origins:
                    is_allowed = True
        
        if is_allowed:
            response = Response()
            response.headers['Access-Control-Allow-Origin'] = origin
            response.headers['Access-Control-Allow-Credentials'] = 'true'
            response.headers['Access-Control-Allow-Methods'] = 'GET, POST, PUT, DELETE, OPTIONS, PATCH'
            response.headers['Access-Control-Allow-Headers'] = 'Content-Type, Authorization, X-Requested-With, X-Fingerprint'
            response.headers['Access-Control-Max-Age'] = '3600'
            logger.info(f"Handled OPTIONS preflight for origin: {origin}")
            return response
        else:
            # Return 403 if origin is not allowed
            logger.warning(f"OPTIONS request from disallowed origin: {origin}")
            return '', 403

# Add after_request handler as fallback to ensure CORS headers are always present
# This is a safety net in case flask-cors doesn't catch all cases
@app.after_request
def after_request(response):
    """Ensure CORS headers are present in all responses (fallback for flask-cors)"""
    origin = request.headers.get('Origin')
    
    # Only add headers if flask-cors hasn't already added them
    if 'Access-Control-Allow-Origin' not in response.headers and origin:
        # Check if origin is in allowed list
        if origin in allowed_origins:
            response.headers['Access-Control-Allow-Origin'] = origin
            response.headers['Access-Control-Allow-Credentials'] = 'true'
            response.headers['Access-Control-Allow-Methods'] = 'GET, POST, PUT, DELETE, OPTIONS, PATCH'
            response.headers['Access-Control-Allow-Headers'] = 'Content-Type, Authorization, X-Requested-With, X-Fingerprint'
            logger.info(f"Added CORS headers for origin: {origin}")
        elif origin and os.getenv('CORS_ALLOWED_ORIGINS'):
            # Check if origin is in environment variable list
            env_origins = [o.strip() for o in os.getenv('CORS_ALLOWED_ORIGINS').split(',')]
            if origin in env_origins:
                response.headers['Access-Control-Allow-Origin'] = origin
                response.headers['Access-Control-Allow-Credentials'] = 'true'
                response.headers['Access-Control-Allow-Methods'] = 'GET, POST, PUT, DELETE, OPTIONS, PATCH'
                response.headers['Access-Control-Allow-Headers'] = 'Content-Type, Authorization, X-Requested-With, X-Fingerprint'
                logger.info(f"Added CORS headers for origin from env: {origin}")
    
    # Always ensure OPTIONS requests have proper headers
    if request.method == 'OPTIONS':
        if origin and origin in allowed_origins:
            if 'Access-Control-Allow-Origin' not in response.headers:
                response.headers['Access-Control-Allow-Origin'] = origin
            if 'Access-Control-Allow-Credentials' not in response.headers:
                response.headers['Access-Control-Allow-Credentials'] = 'true'
        if 'Access-Control-Allow-Methods' not in response.headers:
            response.headers['Access-Control-Allow-Methods'] = 'GET, POST, PUT, DELETE, OPTIONS, PATCH'
        if 'Access-Control-Allow-Headers' not in response.headers:
            response.headers['Access-Control-Allow-Headers'] = 'Content-Type, Authorization, X-Requested-With, X-Fingerprint'
        if 'Access-Control-Max-Age' not in response.headers:
            response.headers['Access-Control-Max-Age'] = '3600'
    
    return response

@app.route('/')
def read_index():
    return send_from_directory('app/static', 'index.html')

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8080, debug=True)