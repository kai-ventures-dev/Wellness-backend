import streamlit as st
import requests
import logging
from datetime import datetime
import os
import time
import firebase_admin
from firebase_admin import firestore

# Initialize logger
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# API Configuration
API_URL = "http://localhost:8080"  # Flask backend URL

# Initialize Firestore if not already initialized
if not firebase_admin._apps:
    firebase_admin.initialize_app(options={
        'projectId': os.getenv('GOOGLE_CLOUD_PROJECT')
    })
db = firestore.client()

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
def fetch_chat_history(user_id, token):
    """Fetch and cache chat history from API"""
    try:
        headers = {
            'Authorization': f'Bearer {token}'
        }
        response = requests.get(
            f"{API_URL}/api/chat/chat-history/{user_id}",
            headers=headers
        )
        if response.status_code == 200:
            return response.json().get('data', {}).get('history', [])
        return []
    except Exception as e:
        logger.error(f"Error fetching chat history: {str(e)}")
        return []

# Initialize session state variables for custom prompts if they don't exist
if 'chat_prompt' not in st.session_state:
    st.session_state.chat_prompt = ""
if 'show_chat_prompt_input' not in st.session_state:
    st.session_state.show_chat_prompt_input = False
if 'chat_prompt_success' not in st.session_state:
    st.session_state.chat_prompt_success = False

def toggle_chat_prompt_input():
    st.session_state.show_chat_prompt_input = not st.session_state.show_chat_prompt_input
    st.session_state.chat_prompt_success = False

def cancel_chat_prompt():
    st.session_state.show_chat_prompt_input = False
    st.session_state.chat_prompt_success = False

def save_chat_prompt():
    st.session_state.chat_prompt_success = True
    st.session_state.show_chat_prompt_input = False

def send_message(message, user_id, token, has_documents=True):
    """Send message to chat API"""
    try:
        if not token:
            st.error("Session expired. Please log in again.")
            return None
            
        headers = {
            'Authorization': f'Bearer {token}'
        }
        
        payload = {
            'message': message,
            'has_documents': has_documents
        }
        
        # Add custom prompt if available
        if st.session_state.chat_prompt:
            payload['custom_prompt'] = st.session_state.chat_prompt
        
        response = requests.post(
            f"{API_URL}/api/chat/chat/{user_id}",
            headers=headers,
            json=payload,
            stream=True
        )
        
        if response.status_code == 401:  # Unauthorized - token expired
            st.session_state.authentication_status = None
            st.warning("Your session has expired. Please log in again.")
            if st.button("Go to Login"):
                st.switch_page("Home.py")
            return None
            
        if response.status_code == 200:
            return response
        return None
    except Exception as e:
        logger.error(f"Error sending message: {str(e)}")
        return None

def clear_chat_history(user_id, token):
    """Clear chat history via API"""
    try:
        headers = {
            'Authorization': f'Bearer {token}'
        }
        response = requests.delete(
            f"{API_URL}/api/chat/chat-clear/{user_id}",
            headers=headers
        )
        return response.status_code == 200, response.json().get('message', '')
    except Exception as e:
        logger.error(f"Error clearing chat history: {str(e)}")
        return False, str(e)
    
# Check if user is logged in
if 'user' not in st.session_state or not st.session_state.user:
    st.warning("Please log in to view this page.")
    if st.button("Go to Login"):
        st.switch_page("Home.py")
    st.stop()

st.set_page_config(page_title="Health Assistant Chat", page_icon="💬", layout="wide")

# Add this check right after your page configuration
if check_session_expired():
    st.stop()

# Add custom CSS for sidebar logo and minimal styling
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

        /* Hide streamlit branding */
        #MainMenu, footer {
            visibility: hidden;
        }

        /* Basic chat message styling */
        .chat-message {
            padding: 1rem;
            border-radius: 0.5rem;
            margin-bottom: 1rem;
            max-width: 85%;
        }
        .user-message {
            background-color: #e3f2fd;
            margin-left: auto;
        }
        .assistant-message {
            background-color: #ffffff;
            margin-right: auto;
            border-left: 4px solid #0d6efd;
        }
        .message-timestamp {
            font-size: 0.75rem;
            color: #6c757d;
            margin-top: 0.5rem;
            text-align: right;
        }

        @keyframes typing {
            0% { content: ''; }
            25% { content: '.'; }
            50% { content: '..'; }
            75% { content: '...'; }
            100% { content: ''; }
        }

        .typing-indicator::after {
            content: '';
            animation: typing 1.5s infinite;
        }
    </style>
    """, unsafe_allow_html=True)

    
# Add logout button to sidebar
with st.sidebar:
    if st.session_state.authentication_status:
        if st.button("Logout"):
            st.session_state.user = None
            st.session_state.authentication_status = None
            st.session_state.user_info = None
            st.switch_page("Home.py")

# Header section with title and buttons
st.title("💬 Health Assistant Chat")

# Add custom prompt functionality
col1, col2 = st.columns([3, 1])
with col1:
    st.write("Chat with your AI health assistant about your medical records.")
with col2:
    # Show success message if prompt was just saved
    if st.session_state.chat_prompt_success:
        st.success("Custom prompt saved!")

    # Button to show/hide custom prompt input
    if not st.session_state.show_chat_prompt_input:
        button_text = "Add Custom Prompt for Chat Assistant"
        if st.session_state.chat_prompt:
            button_text = "Edit Custom Prompt ✓"
        st.button(button_text, key="chat_prompt_button", on_click=toggle_chat_prompt_input)

# Show custom prompt input if toggled
if st.session_state.show_chat_prompt_input:
    with st.container():
        st.write("Customize how the AI health assistant responds to your questions:")
        st.session_state.chat_prompt = st.text_area(
            "Custom Chat Assistant Prompt", 
            value=st.session_state.chat_prompt,
            height=150,
            key="chat_prompt_input",
            help="Enter a custom prompt to guide the AI in responding to your health questions."
        )
        col1, col2 = st.columns([1, 5])
        with col1:
            st.button("Save Prompt", key="save_chat_prompt", on_click=save_chat_prompt)
        with col2:
            st.button("Cancel", key="cancel_chat_prompt", on_click=cancel_chat_prompt)

# Display custom prompt indicator if active
if st.session_state.chat_prompt and not st.session_state.show_chat_prompt_input:
    st.info("Using custom prompt for chat assistant")

# Create a cleaner button layout
col1, col2, col3 = st.columns([4, 1, 1])
with col2:
    if st.button("🔄 Refresh", type="primary", use_container_width=True):
        fetch_chat_history.clear()
        st.rerun()
with col3:
    if st.button("🗑️ Clear", type="secondary", use_container_width=True):
        with st.spinner("Clearing chat history..."):
            success, message = clear_chat_history(st.session_state.user_id, st.session_state.id_token)
            if success:
                if 'chat_messages' in st.session_state:
                    st.session_state.chat_messages = []
                fetch_chat_history.clear()
                st.success("Chat history cleared!")
                time.sleep(1)
                st.rerun()
            else:
                st.error(f"Failed to clear chat history: {message}")

# Initialize chat history in session state if not exists
if 'chat_messages' not in st.session_state:
    st.session_state.chat_messages = []

if 'authentication_status' in st.session_state and st.session_state.authentication_status:
    try:
        # Show loading spinner when initially loading
        with st.spinner("Loading chat history..."):
            chat_history = fetch_chat_history(
                st.session_state.user_id,
                st.session_state.id_token
            )
            
            if chat_history:
                st.session_state.chat_messages = chat_history
            else:
                # Add a more helpful greeting message when there's no chat history
                greeting_message = {
                    "assistantResponse": """👋 Welcome to your Personal Health Assistant!

I can help you understand medical concepts, answer health-related questions, and provide insights about your medical records once you upload them.

**What I can do right now:**
- Answer general medical questions
- Explain medical terminology
- Discuss common health conditions
- Provide general health information

**To get personalized analysis:**
Please upload your medical documents in the Documents section. This will allow me to provide specific insights about your health records.

How can I help you with your health questions today?""",
                    "timestamp": "Just now"
                }
                st.session_state.chat_messages = [greeting_message]

        # Display chat messages
        for message in st.session_state.chat_messages:
            if message.get('userMessage'):
                st.markdown(f"""
                <div class="chat-message user-message">
                    <div class="message-content">{message['userMessage']}</div>
                    <div class="message-timestamp">{message.get('timestamp', 'Just now')}</div>
                </div>
                """, unsafe_allow_html=True)
            
            if message.get('assistantResponse'):
                st.markdown(f"""
                <div class="chat-message assistant-message">
                    <div class="message-content">{message['assistantResponse']}</div>
                    <div class="message-timestamp">{message.get('timestamp', 'Just now')}</div>
                </div>
                """, unsafe_allow_html=True)
        
    except Exception as e:
        logger.error(f"Error in chat interface: {str(e)}")
        st.error("An error occurred. Please try again later.")
else:
    st.warning("Please log in to use the chat feature.")

# Chat input 
if 'authentication_status' in st.session_state and st.session_state.authentication_status:
    message = st.chat_input("Type your health-related question here...")
    if message:
        # Show user message immediately
        st.markdown(f"""
        <div class="chat-message user-message">
            <div class="message-content">{message}</div>
            <div class="message-timestamp">Just now</div>
        </div>
        """, unsafe_allow_html=True)

        # Create a placeholder for the assistant's response
        response_placeholder = st.empty()
        full_response = ""

        # Show typing indicator
        loading_container = st.empty()
        loading_container.markdown('<div class="typing-indicator">Generating</div>', unsafe_allow_html=True)

        response = send_message(
            message,
            st.session_state.user_id,
            st.session_state.id_token
        )

        if response:
            try:
                # Clear the loading message before starting to show the response
                loading_container.empty()
                
                for line in response.iter_lines():
                    if line:
                        line = line.decode('utf-8')
                        if line.startswith('data: '):
                            content = line[6:]  # Remove 'data: ' prefix
                            if content.startswith('[ERROR]'):
                                st.error(content[7:])
                                break
                            full_response += content
                            # Update the placeholder with the accumulated response
                            response_placeholder.markdown(f"""
                            <div class="chat-message assistant-message">
                                <div class="message-content">{full_response}</div>
                                <div class="message-timestamp">Just now</div>
                            </div>
                            """, unsafe_allow_html=True)
                
                # After streaming is complete, update the chat history
                if 'chat_messages' in st.session_state:
                    st.session_state.chat_messages.append({
                        'userMessage': message,
                        'assistantResponse': full_response,
                        'timestamp': 'Just now'
                    })
                fetch_chat_history.clear()
                st.rerun()
            except Exception as e:
                logger.error(f"Error processing stream: {str(e)}")
                st.error("Error processing response. Please try again.")
        else:
            st.error("Failed to get response. Please try again.")