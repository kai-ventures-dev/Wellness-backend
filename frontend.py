import streamlit as st
import pyrebase
import requests
from datetime import datetime
import re
import os
import firebase_admin
from firebase_admin import credentials, firestore
import json
import logging
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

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
auth = firebase.auth()

# Initialize session state
if 'user' not in st.session_state:
    st.session_state.user = None
if 'authentication_status' not in st.session_state:
    st.session_state.authentication_status = None
if 'verification_sent' not in st.session_state:
    st.session_state.verification_sent = False
if 'temp_user' not in st.session_state:
    st.session_state.temp_user = None
if 'user_info' not in st.session_state:
    st.session_state.user_info = None

def validate_password(password):
    """Validate password strength"""
    if len(password) < 8:
        return False, "Password must be at least 8 characters long"
    if not re.search("[a-z]", password):
        return False, "Password must contain lowercase letters"
    if not re.search("[A-Z]", password):
        return False, "Password must contain uppercase letters"
    if not re.search("[0-9]", password):
        return False, "Password must contain numbers"
    return True, "Password is strong"

def validate_name(name):
    """Validate name input"""
    if not name:
        return False, "This field is required"
    if len(name) < 2:
        return False, "Name must be at least 2 characters long"
    if not name.replace(" ", "").isalpha():
        return False, "Name should only contain letters"
    return True, "Valid name"

def get_user_info(user_id: str) -> dict:
    """Retrieve user information from Firestore"""
    try:
        doc_ref = db.collection('users').document(user_id)
        doc = doc_ref.get()
        if doc.exists:
            return doc.to_dict()
        return None
    except Exception as e:
        st.error(f"Error retrieving user info: {str(e)}")
        return None

def resend_verification():
    """Resend verification email"""
    if st.session_state.temp_user:
        try:
            auth.send_email_verification(st.session_state.temp_user['idToken'])
            st.success("Verification email resent! Please check your inbox and spam folder.")
            st.session_state.verification_sent = True
        except Exception as e:
            error_message = str(e)
            if "TOKEN_EXPIRED" in error_message:
                st.error("Session expired. Please sign up again to receive the verification email.")
            else:
                st.error(f"Failed to resend verification email: {str(e)}")
    else:
        st.error("Please sign up again to receive the verification email.")

def signup():
    """Handle signup process"""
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

    # Check if passwords match
    if st.session_state.new_password != st.session_state.confirm_password:
        st.error("Passwords do not match!")
        return

    # Validate password strength
    is_valid, message = validate_password(st.session_state.new_password)
    if not is_valid:
        st.error(message)
        return

    try:
        # Create user in Firebase Auth
        user = auth.create_user_with_email_and_password(
            st.session_state.new_email,
            st.session_state.new_password
        )
        
        # Store additional user information in Firestore
        user_data = {
            'firstName': st.session_state.first_name,
            'lastName': st.session_state.last_name,
            'email': st.session_state.new_email,
            'createdAt': datetime.now(),
            'lastLogin': datetime.now()
        }
        
        try:
            user_ref = db.collection('users').document(user['localId'])
            user_ref.set(user_data)
        except Exception as db_error:
            st.error(f"Failed to store user data: {str(db_error)}")
            return
        
        # Store the user temporarily for verification resend
        st.session_state.temp_user = user
        
        # Email verification functionality (temporarily disabled)
        """
        # Send verification email
        auth.send_email_verification(user['idToken'])
        st.session_state.verification_sent = True
        
        st.success("Account created successfully!")
        st.info("Please check your inbox AND spam folder for the verification email.")
        st.info("If you haven't received the email, click the 'Resend Verification Email' button below.")
        
        if st.button("Resend Verification Email"):
            resend_verification()
        """
        # Temporary success message without verification
        st.success("Account created successfully! You can now log in.")
        
    except Exception as e:
        error_message = str(e)
        if "EMAIL_EXISTS" in error_message:
            st.error("An account with this email already exists.")
        elif "INVALID_EMAIL" in error_message:
            st.error("Please enter a valid email address.")
        else:
            st.error(f"Signup failed: {error_message}")
            st.info("Please make sure you have a stable internet connection and try again.")

def login():
    try:
        # Sign in user
        user = auth.sign_in_with_email_and_password(
            st.session_state.email,
            st.session_state.password
        )
        
        # Get user info from Firebase Auth
        user_info = auth.get_account_info(user['idToken'])
        
        # Email verification check (temporarily disabled)
        """
        # Check if email is verified
        email_verified = user_info['users'][0]['emailVerified']
        
        if not email_verified:
            st.error("Your email is not verified yet.")
            st.info("Please check your inbox and spam folder for the verification email.")
            
            # Store the user temporarily for verification resend
            st.session_state.temp_user = user
            
            # Add resend verification button
            if st.button("Resend Verification Email"):
                resend_verification()
            return
        """
        
        # Get user info from Firestore
        firestore_user_info = get_user_info(user['localId'])
        if firestore_user_info:
            # Update last login
            db.collection('users').document(user['localId']).update({
                'lastLogin': datetime.now()
            })
            
            # Store user info in session state
            st.session_state.user = user
            st.session_state.user_info = firestore_user_info
            st.session_state.authentication_status = True
            st.session_state.verification_sent = False
            st.session_state.temp_user = None
        else:
            st.error("Failed to retrieve user information. Please try again.")
            
    except Exception as e:
        st.session_state.authentication_status = False
        error_message = str(e)
        if "INVALID_PASSWORD" in error_message:
            st.error("Invalid password. Please try again.")
        elif "EMAIL_NOT_FOUND" in error_message:
            st.error("Email not found. Please sign up first.")
        elif "TOO_MANY_ATTEMPTS_TRY_LATER" in error_message:
            st.error("Too many failed attempts. Please try again later.")
        else:
            st.error(f"Login failed: {error_message}")
            st.info("Please make sure you have a stable internet connection and try again.")

def logout():
    st.session_state.user = None
    st.session_state.authentication_status = None

def main():
    st.title("Wellness App")

    # Authentication UI
    if not st.session_state.authentication_status:
        tab1, tab2 = st.tabs(["Login", "Sign Up"])
        
        with tab1:
            st.header("Login")
            st.text_input("Email", key="email")
            st.text_input("Password", type="password", key="password")
            if st.button("Login"):
                login()
            
            # Password reset option
            if st.button("Forgot Password?"):
                if st.session_state.get("email"):
                    try:
                        auth.send_password_reset_email(st.session_state.email)
                        st.info("Password reset email sent. Please check your inbox.")
                    except Exception as e:
                        st.error(f"Failed to send reset email: {str(e)}")
                else:
                    st.warning("Please enter your email address above.")

        with tab2:
            st.header("Sign Up")
            # Add first name and last name fields
            st.text_input("First Name", key="first_name")
            st.text_input("Last Name", key="last_name")
            st.text_input("Email", key="new_email")
            password = st.text_input("Password", type="password", key="new_password")
            
            # Show password strength indicator as user types
            if password:
                is_valid, message = validate_password(password)
                if is_valid:
                    st.success(message)
                else:
                    st.warning(message)
            
            st.text_input("Confirm Password", type="password", key="confirm_password")
            st.button("Sign Up", on_click=signup)

    # Main App UI
    else:
        # Get user's full name from session state
        user_info = st.session_state.user_info
        full_name = f"{user_info['firstName']} {user_info['lastName']}" if user_info else st.session_state.user['email']
        
        st.header(f"Welcome {full_name}!")
        
        # File Upload Section
        st.subheader("Upload Medical Files")
        uploaded_files = st.file_uploader(
            "Choose files", 
            accept_multiple_files=True,
            type=['pdf', 'png', 'jpg', 'jpeg']
        )
        
        if uploaded_files and st.button("Process Files"):
            # Get the current user's ID token for authentication
            try:
                # Refresh the ID token to ensure it's valid
                user = auth.refresh(st.session_state.user['refreshToken'])
                id_token = user['idToken']
                user_id = st.session_state.user['localId']
                
                # Check for duplicate files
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
                    response = requests.post(
                        "http://localhost:8080/api/upload",
                        headers={
                            'Authorization': f'Bearer {id_token}',
                            'X-User-ID': user_id
                        },
                        files=files_to_upload
                    )
                    
                    if response.status_code == 200:
                        result = response.json()
                        
                        # Store file information in Firestore
                        for file_info in result.get('results', []):
                            if file_info.get('status') == 'success':
                                doc_ref = db.collection('users').document(user_id).collection('documents').add({
                                    'filename': file_info.get('filename'),
                                    'uploadDate': datetime.now(),
                                    'extractedText': file_info.get('extracted_text', ''),
                                    'status': 'processed'
                                })
                        
                        st.success("Files processed and stored successfully!")
                        
                        # Display results in a more organized way
                        with st.expander("View Processing Results"):
                            for file_info in result.get('results', []):
                                st.write(f"File: {file_info.get('filename')}")
                                st.write(f"Status: {file_info.get('status')}")
                                if file_info.get('status') == 'success':
                                    st.write("Extracted Text:")
                                    st.text_area("Extracted Content", file_info.get('extracted_text', ''), height=100, key=f"upload_text_{file_info.get('filename')}")
                                else:
                                    st.error(f"Error: {file_info.get('message', 'Unknown error')}")
                                st.markdown("---")
                    else:
                        st.error(f"Upload failed: {response.text}")
                except Exception as e:
                    st.error(f"Error processing files: {str(e)}")
            except Exception as e:
                st.error("Your session has expired. Please log in again.")
                logout()
                st.experimental_rerun()

        # Add a section to view previously uploaded documents
        st.subheader("Your Documents and Lab Results")
        try:
            # Get user's documents from Firestore
            docs = db.collection('users').document(st.session_state.user['localId']).collection('documents').order_by('uploadDate', direction=firestore.Query.DESCENDING).stream()
            lab_results = db.collection('users').document(st.session_state.user['localId']).collection('labResults').order_by('uploadDate', direction=firestore.Query.DESCENDING).stream()
            
            # Convert lab results to a dictionary for easy lookup
            lab_results_dict = {}
            for lab in lab_results:
                lab_data = lab.to_dict()
                # Debug print to check lab_data structure
                print("Lab Data Structure:", lab_data)
                lab_results_dict[lab.id] = lab_data

            # Display documents and their associated lab results
            for doc in docs:
                doc_data = doc.to_dict()
                doc_id = doc.id
                with st.expander(f"📄 {doc_data['filename']} - {doc_data['uploadDate'].strftime('%Y-%m-%d %H:%M:%S')}"):
                    # Create tabs for different types of information
                    tabs = st.tabs(["Lab Results", "Extracted Text", "Document Info"])
                    
                    with tabs[0]:  # Lab Results tab
                        # Display all lab results since they're not tied to specific documents anymore
                        for lab_id, lab_data in lab_results_dict.items():
                            # Display Test Results in table format
                            if lab_data.get('testResults'):
                                st.subheader("🔬 Test Results")
                                test_data = []
                                for test in lab_data['testResults']:
                                    test_data.append({
                                        'Test Name': test.get('name', ''),
                                        'LOINC Code': test.get('loinc', ''),
                                        'Value': test.get('value', ''),
                                        'Units': test.get('units', ''),
                                        'Reference Range': test.get('range', ''),
                                        'Status': test.get('status', '')
                                    })
                                
                                if test_data:
                                    df = pd.DataFrame(test_data)
                                    column_order = ['Test Name', 'LOINC Code', 'Value', 'Units', 'Reference Range', 'Status']
                                    df = df[column_order]
                                    st.dataframe(df, hide_index=True, use_container_width=True)
                                else:
                                    st.info("No test results available.")
                                st.markdown("---")
                                
                                # Display Vital Signs
                                if lab_data.get('vitalSigns'):
                                    st.subheader("💓 Vital Signs")
                                    vital_data = []
                                    for vital in lab_data['vitalSigns']:
                                        vital_data.append({
                                        'Measurement': vital.get('name', ''),
                                        'Value': vital.get('value', ''),
                                        'Units': vital.get('unit', '')
                                        })
                                    
                                    if vital_data:
                                        df = pd.DataFrame(vital_data)
                                        st.dataframe(df, hide_index=True, use_container_width=True)
                                    else:
                                        st.info("No vital signs available.")
                                    st.markdown("---")
                                
                                # Display Summary
                                if lab_data.get('summary'):
                                    st.subheader("📋 Summary")
                                    for item in lab_data['summary']:
                                        st.markdown(f"- {item}")
                                    st.markdown("---")
                    
                    with tabs[1]:  # Extracted Text tab
                        st.subheader("📝 Extracted Text")
                        st.text_area("Extracted Text", doc_data.get('extractedText', ''), height=200, key=f"text_{doc_id}")
                    
                    with tabs[2]:  # Document Info tab
                        st.subheader("ℹ️ Document Information")
                        st.markdown(f"""
                        - **Original Filename**: {doc_data['filename']}
                        - **Upload Date**: {doc_data['uploadDate'].strftime('%Y-%m-%d %H:%M:%S')}
                        - **Status**: {doc_data['status']}
                        """)
                        if 'storageUrl' in doc_data:
                            st.markdown(f"- **Storage URL**: [View Document]({doc_data['storageUrl']})")

            # Phase 2: Enhanced Visualizations
            if lab_results_dict:
                # Initialize test_data at a higher scope
                test_data = []
                for lab_data in lab_results_dict.values():
                    if lab_data.get('testResults'):
                        test_data.extend(lab_data['testResults'])

                # Add tabs for different visualization types
                viz_tab1, viz_tab2 = st.tabs(["Visual Results", "Table View"])
                
                with viz_tab1:
                    st.subheader("Visual Results")
                    if test_data:
                        # Create a single figure for all test results
                        fig = go.Figure()
                        
                        # Sort tests by name for consistent display
                        sorted_tests = sorted(test_data, key=lambda x: x.get('name', ''))
                        
                        # Process test data
                        x_values = []
                        y_values = []
                        colors = []
                        hover_texts = []
                        
                        for test in sorted_tests:
                            try:
                                value = float(test.get('value', '0').split()[0])
                                range_str = test.get('range', '')
                                range_match = re.search(r'(\d+\.?\d*)\s*-\s*(\d+\.?\d*)', range_str)
                                
                                if range_match:
                                    min_val = float(range_match.group(1))
                                    max_val = float(range_match.group(2))
                                    
                                    # Determine status and color
                                    if value < min_val:
                                        status = "TOO LOW"
                                        color = 'red'
                                    elif value > max_val:
                                        status = "TOO HIGH"
                                        color = 'red'
                                    else:
                                        status = "NORMAL"
                                        color = 'green'
                                    
                                    x_values.append(test.get('name', ''))
                                    y_values.append(value)
                                    colors.append(color)
                                    hover_texts.append(
                                        f"Value: {value} {test.get('units', '')}<br>"
                                        f"Status: {status}<br>"
                                        f"Normal Range: {min_val}-{max_val}"
                                    )
                                    
                                    # Add reference range as shaded area
                                    fig.add_shape(
                                        type="rect",
                                        x0=len(y_values)-1-0.4,
                                        x1=len(y_values)-1+0.4,
                                        y0=min_val,
                                        y1=max_val,
                                        fillcolor="rgba(0, 255, 0, 0.1)",
                                        line=dict(width=0),
                                        layer="below"
                                    )
                                    
                            except (ValueError, AttributeError) as e:
                                continue
                        
                        if y_values:
                            # Add the line connecting points
                            fig.add_trace(go.Scatter(
                                x=list(range(len(x_values))),
                                y=y_values,
                                mode='lines+markers',
                                line=dict(color='gray', width=2),
                                marker=dict(
                                    size=10,
                                    color=colors,
                                    symbol='circle',
                                    line=dict(color='white', width=1)
                                ),
                                text=hover_texts,
                                hoverinfo='text'
                            ))
                            
                            # Update layout
                            fig.update_layout(
                                height=400,
                                margin=dict(l=50, r=50, t=30, b=100),
                                showlegend=False,
                                xaxis=dict(
                                    ticktext=x_values,
                                    tickvals=list(range(len(x_values))),
                                    tickangle=45,
                                    title="",
                                    gridcolor='rgba(128, 128, 128, 0.2)',
                                    showgrid=True,
                                ),
                                yaxis=dict(
                                    title="Value",
                                    gridcolor='rgba(128, 128, 128, 0.2)',
                                    showgrid=True,
                                    zeroline=False
                                ),
                                plot_bgcolor='white',
                                paper_bgcolor='white'
                            )
                            
                            # Display the figure
                            st.plotly_chart(fig, use_container_width=True)
                            
                            # Add legend
                            with st.expander("How to read the results"):
                                st.markdown("""
                                ### Understanding Your Test Results
                                
                                #### Visual Elements:
                                - **Connected Line**: Shows the trend across your test values
                                - **Markers**:
                                    - 🟢 Green: Value is within normal range
                                    - 🔴 Red: Value is outside normal range
                                - **Light Green Areas**: Show the normal range for each test
                                
                                #### Reading the Results:
                                - Each point represents a test value
                                - The light green areas show the normal ranges
                                - Points are connected to show the relationship between different tests
                                - Hover over points to see detailed information
                                
                                > 💡 Always consult with your healthcare provider to interpret your test results properly.
                                """)
                    else:
                        st.info("No numeric test results available for visualization.")

                with viz_tab2:
                    st.subheader("Detailed Comparison View")
                    if test_data:
                        # Create a detailed table view
                        detailed_data = []
                        for test in test_data:
                            detailed_data.append({
                                "Test Name": test.get('name', ''),
                                "Value": f"{test.get('value', '')} {test.get('units', '')}",
                                "Reference Range": test.get('range', ''),
                                "Status": test.get('status', '')
                            })
                        
                        if detailed_data:
                            df = pd.DataFrame(detailed_data)
                            # Add styling to highlight abnormal results
                            def highlight_abnormal(row):
                                if row['Status'].lower() == 'abnormal':
                                    return ['background-color: #ffcdd2']*len(row)
                                return ['background-color: #c8e6c9']*len(row)
                            
                            styled_df = df.style.apply(highlight_abnormal, axis=1)
                            st.dataframe(styled_df, use_container_width=True)
                    else:
                        st.info("No test results available for comparison.")

                if test_data:
                    # Phase 3: User Experience
                    st.subheader("Filter and Analysis")
                    
                    # Add filtering options
                    col1, col2 = st.columns(2)
                    with col1:
                        status_filter = st.multiselect(
                            "Filter by Status",
                            options=['Normal', 'Abnormal'],
                            default=['Normal', 'Abnormal']
                        )
                    
                    with col2:
                        # Get unique test categories if available
                        test_names = list(set(test['name'] for test in test_data if test.get('name')))
                        selected_tests = st.multiselect(
                            "Filter by Test",
                            options=test_names,
                            default=test_names
                        )

                    # Filter the results based on selection
                    filtered_results = [
                        test for test in test_data
                        if test.get('status', '').title() in status_filter
                        and test.get('name', '') in selected_tests
                    ]

                    # Show statistics
                    st.subheader("Statistics")
                    # Calculate total statistics (before filtering)
                    total_all_tests = len(test_data)
                    abnormal_all_count = sum(1 for test in test_data if test.get('status', '').lower() == 'abnormal')
                    normal_all_count = total_all_tests - abnormal_all_count

                    # Calculate filtered statistics
                    total_filtered = len(filtered_results)
                    abnormal_filtered = sum(1 for test in filtered_results if test.get('status', '').lower() == 'abnormal')
                    normal_filtered = total_filtered - abnormal_filtered

                    # Display total statistics
                    st.markdown("##### Overall Statistics")
                    stat_col1, stat_col2, stat_col3 = st.columns(3)
                    with stat_col1:
                        st.metric("Total Tests", total_all_tests)
                    with stat_col2:
                        st.metric("Normal Results", normal_all_count)
                    with stat_col3:
                        st.metric("Abnormal Results", abnormal_all_count)
                    
                    # Display filtered statistics if different from total
                    if total_filtered != total_all_tests:
                        st.markdown("##### Filtered Statistics")
                        filter_col1, filter_col2, filter_col3 = st.columns(3)
                        with filter_col1:
                            st.metric("Filtered Tests", total_filtered)
                        with filter_col2:
                            st.metric("Normal (Filtered)", normal_filtered)
                        with filter_col3:
                            st.metric("Abnormal (Filtered)", abnormal_filtered)

                    # Phase 4: Error Handling and Info Messages
                    if not filtered_results:
                        st.info("No results match your filter criteria.")
                    
                    # Remove duplicate help information section

            # Lab Results Summary
            st.subheader("📊 Lab Results Summary")
            try:
                # Create a summary table
                summary_data = []
                for lab_id, lab_data in lab_results_dict.items():
                    # Check if lab_data is a dictionary and has the required fields
                    if isinstance(lab_data, dict):
                        # Handle upload date
                        upload_date = lab_data.get('uploadDate')
                        if upload_date:
                            if isinstance(upload_date, datetime):
                                formatted_date = upload_date.strftime('%Y-%m-%d %H:%M:%S')
                            elif isinstance(upload_date, str):
                                try:
                                    formatted_date = datetime.fromisoformat(upload_date).strftime('%Y-%m-%d %H:%M:%S')
                                except ValueError:
                                    formatted_date = upload_date
                            else:
                                formatted_date = str(upload_date)
                        else:
                            formatted_date = "N/A"
                        
                        # Count tests and abnormal results
                        test_results = lab_data.get('testResults', [])
                        if isinstance(test_results, list):
                            num_tests = len(test_results)
                            abnormal_tests = sum(1 for test in test_results 
                                               if isinstance(test, dict) and 
                                               test.get('status', '').lower() == 'abnormal')
                        else:
                            num_tests = 0
                            abnormal_tests = 0
                        
                        summary_data.append({
                            "Date": formatted_date,
                            "Tests Performed": num_tests,
                            "Abnormal Results": abnormal_tests
                        })
                
                if summary_data:
                    df = pd.DataFrame(summary_data)
                    # Sort by date in descending order
                    df['Date'] = pd.to_datetime(df['Date'], errors='coerce')
                    df = df.sort_values('Date', ascending=False)
                    df['Date'] = df['Date'].dt.strftime('%Y-%m-%d %H:%M:%S')
                    st.dataframe(df, use_container_width=True)
                else:
                    st.info("No lab results available yet.")
            except Exception as e:
                logger.error(f"Error in lab results summary: {str(e)}")
                st.warning("Unable to display lab results summary at this time.")

            # Track Action Section
            st.subheader("Track Health Action")
            with st.form("track_action"):
                action_type = st.selectbox(
                    "Action Type",
                    ["steps", "exercise", "sleep", "diet"]
                )
                value = st.number_input("Value", min_value=0.0)
                unit = st.selectbox(
                    "Unit",
                    ["steps", "minutes", "hours", "calories"]
                )
                
                if st.form_submit_button("Track Action"):
                    try:
                        # Refresh the ID token
                        user = auth.refresh(st.session_state.user['refreshToken'])
                        id_token = user['idToken']
                        user_id = st.session_state.user['localId']
                        
                        response = requests.post(
                            f"http://localhost:8080/api/track-action/{user_id}",
                            headers={
                                'Authorization': f'Bearer {id_token}',
                                'Content-Type': 'application/json'
                            },
                            json={
                                "action_type": action_type,
                                "value": value,
                                "unit": unit,
                                "timestamp": datetime.now().isoformat(),
                                "details": {}
                            }
                        )
                        
                        if response.status_code == 200:
                            st.success("Action tracked successfully!")
                            st.json(response.json())
                        else:
                            st.error(f"Tracking failed: {response.text}")
                    except Exception as e:
                        st.error(f"Error: {str(e)}")
                        if "Token expired" in str(e):
                            st.error("Your session has expired. Please log in again.")
                            logout()
                            st.experimental_rerun()

            # Logout Button
            if st.button("Logout"):
                logout()
                st.experimental_rerun()

        except Exception as e:
            st.error(f"Error loading documents: {str(e)}")
            logger.error(f"Error loading documents: {str(e)}")

if __name__ == "__main__":
    main()