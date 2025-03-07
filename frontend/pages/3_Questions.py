import streamlit as st
import requests
import logging
from datetime import datetime
import json

# Initialize logger
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# API Configuration
API_URL = "http://localhost:8080"  # Flask backend URL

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

@st.cache_data(ttl=3600, show_spinner=False)  # Cache for 1 hour
def fetch_questions(user_id, token):
    """Fetch and cache questions from API"""
    try:
        headers = {
            'Authorization': f'Bearer {token}'
        }
        response = requests.get(
            f"{API_URL}/api/generate-questions/{user_id}",
            headers=headers
        )
        if response.status_code == 200:
            return response.json()
        return None
    except Exception as e:
        logger.error(f"Error fetching questions: {str(e)}")
        return None
    
# Check if user is logged in
if 'user' not in st.session_state or not st.session_state.user:
    st.warning("Please log in to view this page.")
    if st.button("Go to Login"):
        st.switch_page("Home.py")
    st.stop()

st.set_page_config(page_title="Generated Questions", page_icon="❓", layout="wide")
# Add custom CSS to move the logo above the navigation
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

if check_session_expired():
    st.stop()

def get_priority_order(priority):
    """Helper function to convert priority to numeric value for sorting"""
    priority_map = {"High": 1, "Medium": 2, "Low": 3}
    return priority_map.get(priority, 4)

def display_questions():
    try:
        if not st.session_state.id_token:
            st.error("Session expired. Please log in again.")
            st.stop()

        # First show the title
        st.title("📋 Questions to Ask Your Healthcare Provider")

        # Then show the refresh button in a smaller column
        col1, col2, col3 = st.columns([2, 1, 2])
        with col1:
            if st.button("Refresh"):
                # Clear cache and rerun
                fetch_questions.clear()
                st.rerun()

        with st.spinner("Generating personalized healthcare questions..."):
            # Use cached function to fetch questions
            response_data = fetch_questions(
                st.session_state.user_id,
                st.session_state.id_token
            )

            if response_data:
                data = response_data
                if data.get("status") == "success":
                    questions = data.get("data", {}).get("questions", [])
                    
                    if not questions:
                        st.info("""
                        ### No Medical Documents Found
                        
                        To get personalized questions for your healthcare provider:
                        1. Go to the Home page
                        2. Upload your medical documents
                        3. Our AI will analyze them and generate relevant questions
                        
                        This will help you:
                        - Better understand your health conditions
                        - Make the most of your healthcare visits
                        - Keep track of important health metrics
                        """)
                    else:
                        # Only show the legend if we have questions
                        st.markdown("""
                        Below are personalized questions based on your medical records. They are prioritized as:
                        - 🔴 High Priority: Important questions that should be addressed first
                        - 🟡 Medium Priority: Questions that are significant but less urgent
                        - 🟢 Low Priority: Questions for general information or future planning
                        """)

                        # Sort questions by priority
                        sorted_questions = sorted(questions, key=lambda x: get_priority_order(x.get("priority")))

                        # Display questions
                        for question in sorted_questions:
                            priority = question.get("priority", "")
                            if priority == "High":
                                priority_color = "🔴 High Priority"
                            elif priority == "Medium":
                                priority_color = "🟡 Medium Priority"
                            else:
                                priority_color = "🟢 Low Priority"

                            with st.expander(f"{priority_color}: {question.get('question', '')}"):
                                st.markdown(f"""
                                **Category:** {question.get('category', '')}
                                
                                **Context:** {question.get('context', '')}
                                """)
            else:
                st.error("""
                ### Something Went Wrong
                
                We encountered an unexpected error. Please try:
                1. Refreshing the page
                2. Logging out and back in
                3. If the problem persists, contact support
                
                Error details have been logged for our team to investigate.
                """)

    except Exception as e:
        logger.error(f"Error displaying questions: {str(e)}")
        st.error("""
        ### Something Went Wrong
        
        We encountered an unexpected error. Please try:
        1. Refreshing the page
        2. Logging out and back in
        3. If the problem persists, contact support
        
        Error details have been logged for our team to investigate.
        """)

# Add logout button to sidebar
with st.sidebar:
    if st.session_state.authentication_status:
        if st.button("Logout"):
            st.session_state.user = None
            st.session_state.authentication_status = None
            st.session_state.user_info = None
            st.switch_page("Home.py")


# Display the questions
display_questions() 