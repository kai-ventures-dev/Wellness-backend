import streamlit as st
import requests
import firebase_admin
from firebase_admin import firestore
import os
import logging
from datetime import datetime

# Initialize logger
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Initialize Firestore client if not already initialized
if not firebase_admin._apps:
    firebase_admin.initialize_app(options={
        'projectId': os.getenv('GOOGLE_CLOUD_PROJECT')
    })
db = firestore.client()

# Configure the page with an icon and title
st.set_page_config(
    page_title="Account Settings",
    page_icon="👤",
    layout="wide"
)

# Place this at the very top, before ANY other code
if 'authentication_status' not in st.session_state or not st.session_state.authentication_status:
    st.warning("Please log in to view this page.")
    if st.button("Go to Login", type="primary"):
        st.switch_page("Home.py")
    st.stop()

# Then check for session expiry
if 'session_expiry' in st.session_state and st.session_state.session_expiry and datetime.now() > st.session_state.session_expiry:
    # Session expired, clear session state
    st.session_state.user = None
    st.session_state.authentication_status = None
    st.session_state.user_info = None
    st.session_state.login_time = None
    st.session_state.session_expiry = None
    st.session_state.id_token = None
    st.error("Session expired. Please login again to continue.")
    if st.button("Go to Login", type="primary"):
        st.switch_page("Home.py")
    st.stop()

# Add custom CSS to move the logo above the navigation and style the page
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
        .user-info {
            background-color: #f0f2f6;
            padding: 20px;
            border-radius: 10px;
            margin-bottom: 20px;
        }
        .section-header {
            color: #0f52ba;
            margin-bottom: 20px;
        }
        /* Hide Streamlit branding */
        #MainMenu {visibility: hidden;}
        footer {visibility: hidden;}
        /* Ensure the page title is visible */
        .stApp > header {
            background-color: transparent;
        }
    </style>
    """, unsafe_allow_html=True)

# Check if user is logged in
if 'user' not in st.session_state or not st.session_state.user:
    st.warning("Please log in to view this page.")
    if st.button("Go to Login"):
        st.switch_page("Home.py")
    st.stop()

# Add logout button to sidebar
with st.sidebar:
    if st.session_state.authentication_status:
        if st.button("Logout"):
            st.session_state.user = None
            st.session_state.authentication_status = None
            st.session_state.user_info = None
            st.switch_page("Home.py")

st.title("Account Settings")

# Display user information
if st.session_state.user_info:
    st.markdown('<div class="user-info">', unsafe_allow_html=True)
    st.subheader("Profile Information")
    
    # Create two columns for the profile information
    col1, col2 = st.columns(2)
    
    with col1:
        st.markdown("**First Name**")
        st.write(st.session_state.user_info['firstName'])
        
        st.markdown("**Last Name**")
        st.write(st.session_state.user_info['lastName'])
    
    with col2:
        st.markdown("**Email**")
        st.write(st.session_state.user_info['email'])
        
        st.markdown("**Account Status**")
        st.write("✅ Active")
    
    st.markdown('</div>', unsafe_allow_html=True)

else:
    st.error("Unable to load user information. Please try logging in again.")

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
            if st.button("Go to Login", type="primary"):
                st.switch_page("Home.py")
            st.stop()
    elif not st.session_state.authentication_status:
        st.warning("Please log in to access this page.")
        if st.button("Go to Login", type="primary"):
            st.switch_page("Home.py")
        st.stop()
    return False

if check_session_expired():
    st.stop() 