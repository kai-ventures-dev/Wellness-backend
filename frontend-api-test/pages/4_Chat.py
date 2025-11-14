import streamlit as st
import requests
import logging
from datetime import datetime
import os
import time
import firebase_admin
from firebase_admin import firestore
import json
import plotly.graph_objects as go

# Initialize logger
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# API Configuration - can be set via environment variable for different deployments
API_URL = os.getenv('API_BASE_URL', 'http://localhost:8080')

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
        if response.status_code == 200:
            # Clear all caches
            fetch_chat_history.clear()
            # Clear session state
            if 'chat_messages' in st.session_state:
                del st.session_state.chat_messages
            st.session_state.history_cleared = True
            return True, "Chat history cleared successfully"
        return False, response.json().get('error', 'Failed to clear chat history')
    except Exception as e:
        logger.error(f"Error clearing chat history: {str(e)}")
        return False, str(e)

# Initialize session state variables for custom prompts if they don't exist
if 'chat_prompt' not in st.session_state:
    st.session_state.chat_prompt = ""
if 'show_chat_prompt_input' not in st.session_state:
    st.session_state.show_chat_prompt_input = False
if 'chat_prompt_success' not in st.session_state:
    st.session_state.chat_prompt_success = False
if 'history_cleared' not in st.session_state:
    st.session_state.history_cleared = False
if 'chat_messages' not in st.session_state:
    st.session_state.chat_messages = []

def toggle_chat_prompt_input():
    st.session_state.show_chat_prompt_input = not st.session_state.show_chat_prompt_input
    st.session_state.chat_prompt_success = False

def cancel_chat_prompt():
    st.session_state.show_chat_prompt_input = False
    st.session_state.chat_prompt_success = False

def save_chat_prompt():
    st.session_state.chat_prompt_success = True
    st.session_state.show_chat_prompt_input = False

# Initialize document-related session states if they don't exist
if 'documents' not in st.session_state:
    st.session_state.documents = []
if 'active_documents' not in st.session_state:
    st.session_state.active_documents = []
if 'last_document_refresh' not in st.session_state:
    st.session_state.last_document_refresh = None

def get_user_documents(user_id, token, include_text=False, limit=50):
    """Fetch user's documents from the backend with optimization"""
    try:
        headers = {
            'Authorization': f'Bearer {token}'
        }
        params = {
            'include_text': str(include_text).lower(),
            'limit': limit
        }
        response = requests.get(
            f"{API_URL}/api/documents",
            headers=headers,
            params=params
        )
        if response.status_code == 200:
            return response.json().get('documents', [])
        return []
    except Exception as e:
        logger.error(f"Error fetching documents: {str(e)}")
        return []

def refresh_documents():
    """Refresh the documents list"""
    st.session_state.documents = get_user_documents(
        st.session_state.user_id,
        st.session_state.id_token
    )
    st.session_state.last_document_refresh = datetime.now()

def send_message(message, user_id, token, has_documents=False, file=None):
    """Send message to chat API with document context and optional file"""
    try:
        if not token:
            st.error("Session expired. Please log in again.")
            return None
            
        headers = {
            'Authorization': f'Bearer {token}'
        }
        
        if file:
            # If we have a file, send as multipart/form-data
            files = {
                'file': (file.name, file, file.type)
            }
            # Add message to form data if provided
            form_data = {}
            if message:
                form_data['message'] = message
            
            # Send the request and get response
            response = requests.post(
                f"{API_URL}/api/guest/upload-file",
                headers=headers,
                files=files,
                data=form_data
            )
            
            # For file uploads, return the response directly
            if response.status_code == 200:
                return response.json()
            
        else:
            # Regular message without file
            headers['Content-Type'] = 'application/json'
            payload = {
                'message': message,
                'has_documents': has_documents,
                'fileContext': {
                    'documentIds': [doc.get('id') for doc in (st.session_state.active_documents if has_documents else [])]
                } if has_documents else {}
            }
            logger.info(f"Sending chat request with payload: {payload}")
            
            response = requests.post(
                f"{API_URL}/api/chat/chat/{user_id}",
                headers=headers,
                json=payload,
                stream=True
            )
        
        # Log the response status and headers
        logger.info(f"Chat API response status: {response.status_code}")
        logger.info(f"Chat API response headers: {response.headers}")
        
        if response.status_code == 401:
            st.session_state.authentication_status = None
            st.warning("Your session has expired. Please log in again.")
            if st.button("Go to Login"):
                st.switch_page("Home.py")
            return None
        elif response.status_code != 200:
            logger.error(f"Chat API error: {response.text}")
            return None
            
        return response
    except Exception as e:
        logger.error(f"Error sending message: {str(e)}", exc_info=True)
        return None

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
                st.success("Chat history cleared!")
                # Force a complete page refresh
                st.experimental_rerun()
            else:
                st.error(f"Failed to clear chat history: {message}")

# Add document management to sidebar
if 'authentication_status' in st.session_state and st.session_state.authentication_status:
    with st.sidebar:
        st.header("Document Management")
        
        # Refresh button for documents
        if st.button("🔄 Refresh Documents"):
            refresh_documents()
        
        # Auto-refresh documents if not loaded or after 15 minutes (increased from 5)
        if (not st.session_state.documents or 
            (st.session_state.last_document_refresh and 
             (datetime.now() - st.session_state.last_document_refresh).total_seconds() > 900)):
            refresh_documents()
        
        # Document selector
        if st.session_state.documents:
            st.subheader("Available Documents")
            selected_docs = st.multiselect(
                "Select documents for context:",
                options=st.session_state.documents,
                default=st.session_state.active_documents,
                format_func=lambda x: f"{x.get('filename', 'Unnamed')} ({x.get('uploadDate', 'No date')})"
            )
            st.session_state.active_documents = selected_docs
            
            if selected_docs:
                st.info(f"Using context from {len(selected_docs)} document(s)")
                # Display selected documents
                for doc in selected_docs:
                    st.markdown(f"""
                    📄 **{doc.get('filename', 'Unnamed')}**  
                    *Uploaded: {doc.get('uploadDate', 'No date')}*
                    """)
            else:
                st.warning("No documents selected - using general medical knowledge")
        else:
            st.warning("No documents available. Please upload documents in the Documents section.")

# Load chat history if authenticated
if 'authentication_status' in st.session_state and st.session_state.authentication_status:
    try:
        # Only load chat history if not recently cleared
        if not st.session_state.history_cleared:
            # Load chat history
            with st.spinner("Loading chat history..."):
                chat_history = fetch_chat_history(
                    st.session_state.user_id,
                    st.session_state.id_token
                )
                
                if chat_history:
                    st.session_state.chat_messages = chat_history
                else:
                    # Add welcome message
                    greeting_message = {
                        "assistantResponse": """👋 Welcome to your Personal Health Assistant!

I can help you understand your medical records and answer health-related questions.

**To get started:**
1. Upload your medical documents in the Documents section
2. Select the relevant documents from the sidebar
3. Ask me questions about your health records or general medical topics

How can I assist you today?""",
                        "timestamp": "Just now"
                    }
                    st.session_state.chat_messages = [greeting_message]
        else:
            # Reset the flag after one refresh
            st.session_state.history_cleared = False
            # Add welcome message for fresh start
            greeting_message = {
                "assistantResponse": """👋 Welcome to your Personal Health Assistant!

I can help you understand your medical records and answer health-related questions.

**To get started:**
1. Upload your medical documents in the Documents section
2. Select the relevant documents from the sidebar
3. Ask me questions about your health records or general medical topics

How can I assist you today?""",
                "timestamp": "Just now"
            }
            st.session_state.chat_messages = [greeting_message]

        # Display chat messages with document context
        for message in st.session_state.chat_messages:
            # Display user message
            if message.get('userMessage'):
                st.markdown(f"""
                <div class="chat-message user-message">
                    <div class="message-content">{message['userMessage']}</div>
                    <div class="message-timestamp">{message.get('timestamp', 'Just now')}</div>
                </div>
                """, unsafe_allow_html=True)
            
            # Display assistant response with document context
            if message.get('assistantResponse'):
                # Show document context if available
                if message.get('fileContext', {}).get('documentInfo'):
                    with st.expander("📄 Referenced Documents"):
                        for doc in message['fileContext']['documentInfo']:
                            st.markdown(f"""
                            - **{doc.get('filename', 'Unnamed')}**  
                            *Last modified: {doc.get('uploadDate', 'No date')}*
                            """)
                
                st.markdown(f"""
                <div class="chat-message assistant-message">
                    <div class="message-content">{message['assistantResponse']}</div>
                    <div class="message-timestamp">{message.get('timestamp', 'Just now')}</div>
                </div>
                """, unsafe_allow_html=True)

                # Display graph if lab data is present
                if message.get('labData', {}).get('analysis', {}).get('analysis', {}).get('test_results'):
                    test_results = message['labData']['analysis']['analysis']['test_results']
                    chart_data = {
                        'labels': [], 'values': [], 'references': [], 'inRange': []
                    }
                    
                    for test in test_results:
                        try:
                            value_str = str(test.get('value', '0'))
                            if '/' in value_str:  # Handle BP values like "120/80"
                                value_str = value_str.split('/')[0]
                            
                            # Only include numeric values
                            if value_str.replace('.', '').isdigit():
                                value = float(value_str)
                                chart_data['labels'].append(test.get('name', ''))
                                chart_data['values'].append(value)
                                chart_data['references'].append(test.get('range', ''))
                                chart_data['inRange'].append(test.get('status', '') == 'Normal')
                        except (ValueError, AttributeError):
                            continue
                    
                    if chart_data['labels']:
                        # Create and display the chart
                        fig = go.Figure(data=[
                            go.Bar(
                                x=chart_data['labels'],
                                y=chart_data['values'],
                                text=[f"{val}" for val in chart_data['values']],
                                textposition='auto',
                                marker_color=['#2ecc71' if inRange else '#e74c3c' 
                                            for inRange in chart_data['inRange']]
                            )
                        ])
                        
                        fig.update_layout(
                            title="Test Results",
                            xaxis_title="Test Name",
                            yaxis_title="Value",
                            height=400,
                            showlegend=False,
                            margin=dict(l=50, r=50, t=50, b=50)
                        )
                        
                        # Display the chart
                        st.plotly_chart(fig, use_container_width=True)

        # Chat input area with file upload
        col1, col2 = st.columns([4, 1])
        
        with col1:
            message = st.chat_input("Type your health-related question here...")
        
        with col2:
            uploaded_file = st.file_uploader("Upload File", type=['pdf', 'png', 'jpg', 'jpeg'], key="chat_file_uploader")
            
        if message or uploaded_file:
            try:
                # Show user message immediately
                display_text = message if message else ""
                if uploaded_file:
                    if display_text:
                        display_text += f"\n[Uploaded file: {uploaded_file.name}]"
                    else:
                        display_text = f"[Uploaded file: {uploaded_file.name}]"
                
                # Add user message to chat history first
                if 'chat_messages' not in st.session_state:
                    st.session_state.chat_messages = []
                
                user_message = {
                    'userMessage': display_text,
                    'timestamp': 'Just now'
                }
                st.session_state.chat_messages.append(user_message)
                
                # Display all messages including the new user message
                for msg in st.session_state.chat_messages:
                    if msg.get('userMessage'):
                        st.markdown(f"""
                        <div class="chat-message user-message">
                            <div class="message-content">{msg['userMessage']}</div>
                            <div class="message-timestamp">{msg.get('timestamp', 'Just now')}</div>
                        </div>
                        """, unsafe_allow_html=True)
                    if msg.get('assistantResponse'):
                        st.markdown(f"""
                        <div class="chat-message assistant-message">
                            <div class="message-content">{msg['assistantResponse']}</div>
                            <div class="message-timestamp">{msg.get('timestamp', 'Just now')}</div>
                        </div>
                        """, unsafe_allow_html=True)

                # Create a placeholder for the assistant's response
                response_placeholder = st.empty()

                # Show typing indicator and send message
                with st.spinner("Processing your request..."):
                    response = send_message(
                        message=message if message else "",
                        user_id=st.session_state.user_id,
                        token=st.session_state.id_token,
                        has_documents=st.session_state.has_documents,
                        file=uploaded_file
                    )

                    if not response:
                        st.error("Failed to process your request. Please try again.")
                        # Remove the failed message from chat history
                        st.session_state.chat_messages.pop()
                    else:
                        if uploaded_file or 'graph' in message.lower():  # Handle both file uploads and graph requests
                            # For file uploads and graph requests, we get a direct JSON response
                            response_data = response.json() if hasattr(response, 'json') else response
                            
                            # Update the last message in chat history
                            last_msg = st.session_state.chat_messages[-1]
                            last_msg['assistantResponse'] = response_data.get('bot_response', '')
                            last_msg['labData'] = response_data  # Store the entire response for graph rendering
                            
                            # Clear the file uploader if it was used
                            if uploaded_file:
                                st.session_state.chat_file_uploader = None
                            
                            # Force a rerun to update the display
                            st.rerun()
                        else:
                            # For regular chat messages, handle streaming response
                            full_response = ""
                            lab_data = None
                            for line in response.iter_lines():
                                if line:
                                    try:
                                        line_text = line.decode('utf-8').replace('data: ', '')
                                        data = json.loads(line_text)
                                        
                                        if 'error' in data:
                                            st.error(f"Error: {data['error']}")
                                            break
                                        
                                        if 'content' in data:
                                            full_response = data['content']
                                            response_placeholder.markdown(f"""
                                            <div class="chat-message assistant-message">
                                                <div class="message-content">{full_response}</div>
                                                <div class="message-timestamp">Just now</div>
                                            </div>
                                            """, unsafe_allow_html=True)
                                        
                                        # Store lab data if present
                                        if 'analysis' in data:
                                            lab_data = data
                                            # Update the last message in chat history
                                            last_msg = st.session_state.chat_messages[-1]
                                            last_msg['assistantResponse'] = full_response
                                            last_msg['labData'] = data
                                            last_msg['fileContext'] = {
                                                'filename': data.get('medical_files', [''])[0],
                                                'response': full_response,
                                                'labData': data
                                            }
                                            # Force a rerun to update the display with the graph
                                            st.rerun()
                                            
                                    except json.JSONDecodeError:
                                        continue
                            
                            if full_response:
                                # Update the last message in chat history
                                last_msg = st.session_state.chat_messages[-1]
                                last_msg['assistantResponse'] = full_response
                                if lab_data:
                                    last_msg['labData'] = lab_data
                                    last_msg['fileContext'] = {
                                        'filename': lab_data.get('medical_files', [''])[0],
                                        'response': full_response,
                                        'labData': lab_data
                                    }

            except Exception as e:
                logger.error(f"Error in chat interface: {str(e)}")
                st.error("An error occurred while processing your message. Please try again.")

    except Exception as e:
        logger.error(f"Error in chat interface: {str(e)}")
        st.error("An error occurred. Please try again later.")
else:
    st.warning("Please log in to use the chat feature.")

# Add custom CSS for chat interface
st.markdown("""
<style>
.chat-message {
    padding: 1.5rem;
    border-radius: 0.5rem;
    margin-bottom: 1rem;
    position: relative;
}

.user-message {
    background-color: #f0f2f6;
}

.assistant-message {
    background-color: #ffffff;
    border: 1px solid #e0e0e0;
}

.message-timestamp {
    font-size: 0.8rem;
    color: #666;
    position: absolute;
    bottom: 0.5rem;
    right: 1rem;
}

.document-context {
    font-size: 0.9rem;
    color: #666;
    margin-bottom: 0.5rem;
}
</style>
""", unsafe_allow_html=True)