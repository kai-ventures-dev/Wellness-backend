import streamlit as st
import requests
import logging
from datetime import datetime

# Initialize logger
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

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



# Check if user is logged in
if 'user' not in st.session_state or not st.session_state.user:
    st.warning("Please log in to view this page.")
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

        # Always show the title first
        st.title("📋 Questions to Ask Your Healthcare Provider")

        with st.spinner("Loading your personalized healthcare questions..."):
            response = requests.get(
                f"http://localhost:8080/api/questions/generate-questions/{st.session_state.user_id}",
                headers={"Authorization": f"Bearer {st.session_state.id_token}"}
            )

            if response.status_code == 200:
                data = response.json()
                
                # Check if questions exist and handle the nested structure
                if data.get("status") == "success":
                    questions = data.get("questions", [])
                    # If questions is a list with one item containing a questions list
                    if questions and isinstance(questions[0], dict) and "questions" in questions[0]:
                        questions = questions[0]["questions"]
                    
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
            st.rerun()

# Display the questions
display_questions() 