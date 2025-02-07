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
        # Get the user's ID token
        if not st.session_state.id_token:
            st.error("Session expired. Please log in again.")
            st.stop()

        # Make API request
        response = requests.get(
            f"http://localhost:8080/api/questions/generate-questions/{st.session_state.user_id}",
            headers={"Authorization": f"Bearer {st.session_state.id_token}"}
        )

        if response.status_code == 200:
            data = response.json()
            if data.get("status") == "success" and "questions" in data:
                # Sort questions by priority
                questions = sorted(data["questions"], key=lambda x: get_priority_order(x.get("priority")))
                
                st.title("📋 Questions to Ask Your Healthcare Provider")
                st.markdown("""
                Below are personalized questions based on your medical records. They are organized by priority:
                - 🔴 High Priority: Important questions that should be addressed first
                - 🟡 Medium Priority: Questions that are significant but less urgent
                - 🟢 Low Priority: Questions for general information or future planning
                """)

                for question in questions:
                    # Set color and emoji based on priority
                    priority = question.get("priority", "")
                    if priority == "High":
                        priority_color = "🔴 High Priority"
                        box_color = "#ffebee"  # Light red
                    elif priority == "Medium":
                        priority_color = "🟡 Medium Priority"
                        box_color = "#fff3e0"  # Light orange
                    else:
                        priority_color = "🟢 Low Priority"
                        box_color = "#e8f5e9"  # Light green

                    # Create an expander for each question
                    with st.expander(f"{priority_color}: {question.get('question', '')}"):
                        st.markdown(f"""
                        **Category:** {question.get('category', '')}
                        
                        **Context:** {question.get('context', '')}
                        """)
                        
                        # Add a note-taking area for each question
                        st.text_area(
                            "Notes for this question:",
                            key=f"notes_{questions.index(question)}",
                            height=100,
                            placeholder="You can take notes here during your healthcare visit..."
                        )

            else:
                st.info("No questions generated. Please upload some medical documents first.")
        else:
            st.error(f"Error fetching questions: {response.text}")

    except Exception as e:
        logger.error(f"Error displaying questions: {str(e)}")
        st.error("An error occurred while fetching your questions. Please try again later.")

# Add logout button to sidebar
with st.sidebar:
    if st.session_state.authentication_status:
        if st.button("Logout"):
            st.session_state.user = None
            st.session_state.authentication_status = None
            st.rerun()

# Display the questions
display_questions() 