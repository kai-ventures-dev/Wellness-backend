import streamlit as st
import pyrebase
import requests
from datetime import datetime, timedelta
import firebase_admin
from firebase_admin import firestore
import logging
import os

# API Configuration - can be set via environment variable for different deployments
API_BASE_URL = os.getenv('API_BASE_URL', 'http://localhost:8080')

# Initialize logger
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Initialize Firebase Admin SDK with Application Default Credentials
if not firebase_admin._apps:
    firebase_admin.initialize_app(options={
        'projectId': os.getenv('GOOGLE_CLOUD_PROJECT')
    })

# Initialize Firestore client
db = firestore.client()

# Firebase Configuration for Pyrebase
firebaseConfig = {
    "apiKey": os.getenv("FIREBASE_API_KEY"),
    "authDomain": os.getenv("FIREBASE_AUTH_DOMAIN"),
    "databaseURL": os.getenv("FIREBASE_DATABASE_URL"),
    "projectId": os.getenv("FIREBASE_PROJECT_ID"),
    "storageBucket": os.getenv("FIREBASE_STORAGE_BUCKET"),
    "messagingSenderId": os.getenv("FIREBASE_MESSAGING_SENDER_ID"),
    "appId": os.getenv("FIREBASE_APP_ID"),
    "measurementId": os.getenv("FIREBASE_MEASUREMENT_ID")
}

# Initialize Firebase services
firebase = pyrebase.initialize_app(firebaseConfig)
auth_instance = firebase.auth()

# Initialize session state
if 'user' not in st.session_state:
    st.session_state.user = None
if 'authentication_status' not in st.session_state:
    st.session_state.authentication_status = None
if 'user_info' not in st.session_state:
    st.session_state.user_info = None
if 'verification_sent' not in st.session_state:
    st.session_state.verification_sent = False
if 'verification_email' not in st.session_state:
    st.session_state.verification_email = None
if 'show_verification_status' not in st.session_state:
    st.session_state.show_verification_status = False
if 'temp_password' not in st.session_state:
    st.session_state.temp_password = None
if 'login_time' not in st.session_state:
    st.session_state.login_time = None
if 'session_expiry' not in st.session_state:
    st.session_state.session_expiry = None

# Page configuration
st.set_page_config(page_title="Wellness Core AI", page_icon="https://i.postimg.cc/Wbp8CD38/icon.jpg", layout="wide")

# Custom CSS
st.markdown("""
    <style>
        [data-testid="stSidebarNav"] {
            background-image: url("https://i.postimg.cc/VkMyDfMN/WELLNES-LOGO.png");
            background-repeat: no-repeat;
            background-position: 20px 20px;
            background-size: 150px;
            padding-top: 50px;
        }
        [data-testid="stSidebarNav"]::before {
            content: "";
            margin-left: 20px;
            margin-top: 10px;
            position: relative;
            top: 50px;
        }
        [data-testid="stSidebarUserContent"] {
            margin-top: 10px;
        }
    </style>
    """, unsafe_allow_html=True)

def validate_password(password):
    """Validate password strength"""
    if len(password) < 8:
        return False, "Password must be at least 8 characters long"
    if not any(c.islower() for c in password):
        return False, "Password must contain lowercase letters"
    if not any(c.isupper() for c in password):
        return False, "Password must contain uppercase letters"
    if not any(c.isdigit() for c in password):
        return False, "Password must contain numbers"
    return True, "Password is strong"

def validate_name(name):
    """Validate name input"""
    if not name:
        return False, "This field is required"
    if len(name) < 2:
        return False, "Name must be at least 2 characters long"
    return True, "Valid name"

def signup():
    """Handle signup process"""
    with st.spinner("Signing up..."):
        # Validate all required fields are filled
        if not st.session_state.first_name or not st.session_state.last_name or not st.session_state.new_email:
            st.error("All fields are required. Please fill in all the information.")
            return

        # Validate first name
        is_valid_first_name, first_name_msg = validate_name(st.session_state.first_name)
        if not is_valid_first_name:
            st.error(f"First Name: {first_name_msg}")
            return

        # Validate last name
        is_valid_last_name, last_name_msg = validate_name(st.session_state.last_name)
        if not is_valid_last_name:
            st.error(f"Last Name: {last_name_msg}")
            return

        # Validate email format
        if not '@' in st.session_state.new_email or not '.' in st.session_state.new_email:
            st.error("Please enter a valid email address.")
            return

        # Validate passwords match
        if st.session_state.new_password != st.session_state.confirm_password:
            st.error("Passwords do not match. Please make sure both passwords are the same.")
            return

        # Validate password strength
        is_valid, message = validate_password(st.session_state.new_password)
        if not is_valid:
            st.error(f"Password requirements not met: {message}")
            return

        try:
            response = requests.post(
                f"{API_BASE_URL}/api/auth/signup/initiate",
                json={
                    "email": st.session_state.new_email,
                    "password": st.session_state.new_password,
                    "firstName": st.session_state.first_name,
                    "lastName": st.session_state.last_name
                }
            )

            if response.status_code == 201:
                st.success("Account created successfully! Please check your email for verification.")
                # Store email for verification resend
                st.session_state.verification_email = st.session_state.new_email
                st.session_state.temp_password = st.session_state.new_password
                st.session_state.show_verification_status = True
                st.rerun()
            else:
                error_data = response.json()
                error_message = error_data.get('message', '').lower()
                
                if 'email already exists' in error_message:
                    st.error("An account with this email already exists. Please use a different email or try logging in.")
                elif 'invalid email' in error_message:
                    st.error("Please enter a valid email address.")
                elif 'weak password' in error_message:
                    st.error("Please choose a stronger password that meets all requirements.")
                else:
                    st.error(f"Unable to create account: {error_data.get('message', 'Unknown error')}")

        except Exception as e:
            st.error("Unable to connect to the server. Please check your internet connection and try again later.")
            logger.error(f"Signup error: {str(e)}")

def login():
    """Handle login process"""
    try:
        response = requests.post(
            f"{API_BASE_URL}/api/auth/login",
            json={
                "email": st.session_state.email,
                "password": st.session_state.password
            }
        )

        if response.status_code == 200:
            data = response.json()
            
            # Set session expiry (e.g., 1 hour from login)
            st.session_state.login_time = datetime.now()
            st.session_state.session_expiry = datetime.now() + timedelta(hours=1) 
            
            st.session_state.user = data['user']
            st.session_state.user_id = data['user']['uid']
            st.session_state.id_token = data['user']['idToken']
            st.session_state.user_info = {
                'firstName': data['user']['firstName'],
                'lastName': data['user']['lastName'],
                'email': data['user']['email']
            }
            st.session_state.authentication_status = True
            return True
        else:
            error_data = response.json()
            error_message = error_data.get('message', '').lower()
            
            if 'email not verified' in error_message:
                st.error("Please verify your email before logging in.")
                st.session_state.verification_email = st.session_state.email
                st.session_state.temp_password = st.session_state.password
                st.session_state.show_verification_status = True
                st.rerun()
            elif 'invalid credentials' in error_message:
                st.error("Incorrect email or password. Please try again.")
            elif 'user not found' in error_message:
                st.error("No account found with this email. Please sign up first.")
            else:
                st.error("Unable to log in. Please check your credentials and try again.")
            return False

    except Exception as e:
        st.error("Unable to connect to the server. Please check your internet connection and try again.")
        logger.error(f"Login error: {str(e)}")
        return False

def resend_verification():
    """Handle resending verification email"""
    try:
        response = requests.post(
            f"{API_BASE_URL}/api/auth/signup/resend-verification",
            json={
                "email": st.session_state.verification_email,
                "password": st.session_state.temp_password
            }
        )
        
        if response.status_code == 200:
            st.success("Verification email resent!")
            st.info("Please check your email (including spam folder) to verify your account.")
        else:
            data = response.json()
            st.error(data.get('message', 'Failed to resend verification email'))
            if 'details' in data:
                st.info(data['details'])
            
    except Exception as e:
        st.error("Failed to resend verification email")
        st.info("Please try again later")
        logger.error(f"Resend verification error: {str(e)}")

def logout():
    """Handle logout"""
    st.session_state.user = None
    st.session_state.authentication_status = None
    st.session_state.user_info = None
    st.session_state.show_login = True
    # st.rerun()

def show_verification_status():
    """Show verification status and options"""
    st.success("Account created successfully!")
    st.info(f"""
    Please check your email ({st.session_state.verification_email}) to verify your account.
    After verification, you can login to your account.
    """)
    
    col1, col2 = st.columns([1, 2])
    
    with col1:
        if st.button("Resend Verification Email"):
            resend_verification()
    
    with col2:
        if st.button("Go to Login"):
            st.session_state.show_verification_status = False
            st.rerun()

def check_session_expired():
    """Check if the user session has expired"""
    if st.session_state.authentication_status:
        if st.session_state.session_expiry and datetime.now() > st.session_state.session_expiry:
            # Session expired, clear session state
            st.session_state.user = None
            st.session_state.authentication_status = None
            st.session_state.user_info = None
            st.session_state.login_time = None
            st.session_state.session_expiry = None
            st.session_state.id_token = None
            st.warning("Your session has expired. Please log in again.")
            return True
    return False

def main():
    # Check session status at the start of each page load
    if check_session_expired():
        st.stop()

    st.image("https://i.postimg.cc/VkMyDfMN/WELLNES-LOGO.png", width=300, use_container_width=False)

    if st.session_state.authentication_status:
        with st.sidebar:
            if st.sidebar.button("Logout"):
                logout()

    if not st.session_state.authentication_status:
        if st.session_state.get('show_verification_status', False):
            show_verification_status()
        else:
            tab1, tab2 = st.tabs(["Login", "Sign Up"])
            
            with tab1:
                st.header("Login")
                st.text_input("Email", key="email")
                st.text_input("Password", type="password", key="password")
                
                def handle_login():
                    with st.spinner("Logging in..."):
                        if login():
                            print("login successful")
                
                st.button("Login", key="login_button", on_click=handle_login)

                if st.button("Forgot Password?"):
                    if not st.session_state.get("email"):
                        st.warning("Please enter your email address in the field above.")
                        return
                    
                    try:
                        response = requests.post(
                            f"{API_BASE_URL}/api/auth/reset-password",
                            json={"email": st.session_state.email}
                        )
                        
                        if response.status_code == 200:
                            st.success("Password reset link sent! Please check your email inbox.")
                            st.info("If you don't see the email, please check your spam folder.")
                        else:
                            data = response.json()
                            error_message = data.get('message', '').lower()
                            
                            if 'user not found' in error_message:
                                st.error("No account found with this email address. Please check the email or sign up for a new account.")
                            elif 'not verified' in error_message:
                                st.error("Please verify your email first. Check your inbox for the verification link.")
                            else:
                                st.error("Unable to send reset link. Please try again later.")
                                
                    except Exception as e:
                        st.error("Unable to connect to the server. Please try again later.")
                        logger.error(f"Password reset error: {str(e)}")

            with tab2:
                st.header("Sign Up")
                st.text_input("First Name *", key="first_name")
                st.text_input("Last Name *", key="last_name")
                st.text_input("Email *", key="new_email")
                password = st.text_input("Password *", type="password", key="new_password",
                                        help="Required field - Must contain at least 8 characters, uppercase, lowercase, and numbers")
                
                if password:
                    is_valid, message = validate_password(password)
                    if is_valid:
                        st.success(message)
                    else:
                        st.warning(message)
                
                st.text_input("Confirm Password *", type="password", key="confirm_password",
                              help="Required field - Must match password")
                st.button("Sign Up", on_click=signup)

    else:
        # Main App UI (existing code remains the same)
        user_info = st.session_state.user_info
        full_name = f"{user_info['firstName']} {user_info['lastName']}" if user_info else st.session_state.user['email']
        
        st.header(f"Welcome {full_name}!")
        
        # File Upload Section
        st.subheader("Upload Medical Files")

        # Initialize custom prompt session state variables if they don't exist
        if 'lab_analyzer_prompt' not in st.session_state:
            st.session_state.lab_analyzer_prompt = ""
        if 'show_prompt_input' not in st.session_state:
            st.session_state.show_prompt_input = False
        if 'prompt_success' not in st.session_state:
            st.session_state.prompt_success = False

        # Function to toggle prompt input visibility
        def toggle_prompt_input():
            st.session_state.show_prompt_input = not st.session_state.show_prompt_input
            st.session_state.prompt_success = False
            
        # Function to cancel and clear the prompt
        def cancel_prompt():
            st.session_state.show_prompt_input = False
            # Only clear if we're canceling, not if we're opening the input
            if st.session_state.show_prompt_input == False:
                st.session_state.lab_analyzer_prompt = ""
            st.session_state.prompt_success = False

        # Function to save prompt and show success message
        def save_prompt():
            st.session_state.prompt_success = True
            st.session_state.show_prompt_input = False

        # Show success message if prompt was just saved
        if st.session_state.prompt_success:
            st.success("Custom prompt saved successfully! It will be used when processing files.")

        # Button to show/hide custom prompt input
        if not st.session_state.show_prompt_input:
            button_text = "Add Custom Prompt for Medical Data Analysis"
            if st.session_state.lab_analyzer_prompt:
                button_text = "Edit Custom Lab Analyzer Prompt ✓"
            st.button(button_text, on_click=toggle_prompt_input)
        else:
            # Custom prompt input section
            with st.container():
                st.write("Customize how the AI analyzes your medical documents:")
                st.session_state.lab_analyzer_prompt = st.text_area(
                    "Custom Lab Analyzer Prompt", 
                    value=st.session_state.lab_analyzer_prompt,
                    height=150,
                    help="Enter a custom prompt to guide the AI in analyzing your medical documents."
                )
                col1, col2 = st.columns([1, 5])
                with col1:
                    st.button("Save Prompt", on_click=save_prompt)
                with col2:
                    st.button("Cancel", on_click=cancel_prompt)

        uploaded_files = st.file_uploader(
            "Choose PDF, PNG, JPG, or JPEG files",
            type=["pdf", "png", "jpg", "jpeg"],
            accept_multiple_files=True,
            help="Upload your medical documents to get personalized insights."
        )

        col1, col2 = st.columns([1, 2])
        with col1:
            process_button = st.button("Process Files")
        with col2:
            if st.session_state.lab_analyzer_prompt:
                st.info("Custom analyzer prompt will be used")
        
        if uploaded_files and process_button:
            with st.spinner("Processing your medical files... This may take a few moments."):
                progress_placeholder = st.empty()
                progress_placeholder.info("Initializing file processing...")
                
                # Get the current user's ID token for authentication
                try:
                    # Use the stored ID token and user ID from session state
                    id_token = st.session_state.id_token
                    user_id = st.session_state.user_id
                    
                    # Check for duplicate files
                    progress_placeholder.info("Checking for duplicate files...")
                    duplicate_files = []
                    files_to_upload = []
                    
                    # Get existing documents for comparison
                    existing_docs = db.collection('users').document(user_id).collection('documents').stream()
                    existing_filenames = {doc.to_dict()['filename']: doc.to_dict() for doc in existing_docs}
                    
                    for uploaded_file in uploaded_files:
                        if uploaded_file.name in existing_filenames:
                            duplicate_files.append(uploaded_file.name)
                        else:
                            files_to_upload.append(('files', uploaded_file))
                    
                    if duplicate_files:
                        st.warning(f"The following files are duplicates and will be skipped: {', '.join(duplicate_files)}")
                    
                    if not files_to_upload:
                        st.info("No new files to process.")
                        return
                    
                    try:
                        progress_placeholder.info("Uploading and analyzing files...")
                        response = requests.post(
                            f"{API_BASE_URL}/api/upload",
                            headers={
                                'Authorization': f'Bearer {id_token}',
                                'X-User-ID': user_id
                            },
                            files=files_to_upload,
                            data={'custom_prompt': st.session_state.lab_analyzer_prompt} if st.session_state.lab_analyzer_prompt else None
                        )
                        
                        if response.status_code == 200:
                            result = response.json()
                            logger.info(f"Upload response received: {result.keys()}")
                            logger.info(f"Response content: {result}")
                            
                            # Store file information in Firestore
                            progress_placeholder.info("Saving document information...")
                            # for file_info in result.get('files', []):
                            #     logger.info(f"Storing document info: {file_info}")
                            #     doc_ref = db.collection('users').document(user_id).collection('documents').add({
                            #         'filename': file_info.get('filename'),
                            #         'uploadDate': datetime.now(),
                            #         'savedAs': file_info.get('saved_as'),
                            #         'storageUrl': file_info.get('storage_url'),
                            #         'status': 'processed'
                            #     })
                            #     logger.info(f"Document stored with ID: not added")
                            
                            # Clear the progress message
                            progress_placeholder.empty()
                            
                            # Show success message
                            st.success("✅ Files processed successfully!")
                            
                            # Clear the file uploader by rerunning the app
                            uploaded_files = None
                            # st.rerun()
                            # Display results in a more organized way
                            with st.expander("View Processing Results"):
                                st.write(f"Total Files: {result.get('total_files', 0)}")
                                
                                print("result: ", result)
                                if result.get('medical_files'):
                                    st.write("Medical Files Processed:")
                                    for filename in result['medical_files']:
                                        st.write(f"- {filename}")
                                
                                if result.get('skipped_files'):
                                    st.write("Skipped Files (No Medical Data):")
                                    for filename in result['skipped_files']:
                                        st.write(f"- {filename}")
                                
                                if result.get('analysis'):
                                    st.write("\nAnalysis Results:")
                                    analysis = result['analysis'].get('analysis', {})
                                    if analysis.get('test_results'):
                                        st.write(f"Found {len(analysis['test_results'])} test results")
                                    if analysis.get('abnormal_values'):
                                        st.write(f"Found {len(analysis['abnormal_values'])} abnormal values")
                                    if analysis.get('vital_signs'):
                                        st.write(f"Found {len(analysis['vital_signs'])} vital signs")
                                
                                st.markdown("---")
                        else:
                            st.error(f"Upload failed: {response.text}")
                    except Exception as e:
                        st.error(f"Error processing files: {str(e)}")
                except Exception as e:
                    st.error("Your session has expired. Please log in again.")
                    logout()
                    st.rerun()

        # Add a section to view previously uploaded documents
        # Documents section remains the same
        st.subheader("Your Documents")
        try:
            # Get the documents using .stream() to make it iterable
            docs = db.collection('users').document(st.session_state.user_id).collection('documents').order_by('uploadDate', direction=firestore.Query.DESCENDING).stream()

            for doc in docs:
                doc_data = doc.to_dict()
                doc_id = doc.id
                with st.expander(f"📄 {doc_data['filename']} - {doc_data['uploadDate'].strftime('%Y-%m-%d %H:%M:%S')}"):
                    tabs = st.tabs(["Extracted Text", "Document Info"])
                    
                    with tabs[0]:
                        st.subheader("📝 Extracted Text")
                        st.text_area("Extracted Text", doc_data.get('extractedText', ''), height=200, key=f"text_{doc_id}")
                    
                    with tabs[1]:
                        st.subheader("ℹ️ Document Information")
                        st.markdown(f"""
                        - **Original Filename**: {doc_data['filename']}
                        - **Upload Date**: {doc_data['uploadDate'].strftime('%Y-%m-%d %H:%M:%S')}
                        - **Status**: {doc_data['status']}
                        """)
                        if 'storageUrl' in doc_data:
                            st.markdown(f"- **Storage URL**: [View Document]({doc_data['storageUrl']})")

        except Exception as e:
            st.error(f"Error loading documents: {str(e)}")
            logger.error(f"Error loading documents: {str(e)}")

if __name__ == "__main__":
    main()