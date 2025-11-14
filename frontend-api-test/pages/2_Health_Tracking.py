import streamlit as st
from datetime import datetime, timedelta
import time
import firebase_admin
from firebase_admin import auth, firestore
import logging
import plotly.graph_objects as go
import pandas as pd
import os
from openai import OpenAI
import json

# Initialize logger
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Initialize Firestore if not already initialized
if not firebase_admin._apps:
    firebase_admin.initialize_app(options={
        'projectId': os.getenv('GOOGLE_CLOUD_PROJECT')
    })
db = firestore.client()

# Initialize OpenAI client
client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))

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

st.set_page_config(page_title="Health Tracking", page_icon=None, layout="wide")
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

# Add logout button to sidebar
with st.sidebar:
    if st.session_state.authentication_status:
        if st.button("Logout"):
            st.session_state.user = None
            st.session_state.authentication_status = None
            st.session_state.user_info = None
            st.switch_page("Home.py")

st.title("Health Action Tracking")

# Create tabs for different tracking sections
track_tab, activities_tab, impact_tab = st.tabs(["Track Actions", "View Activities", "Impact Analysis"])

with track_tab:
    # Action Categories
    action_category = st.selectbox(
        "Action Category",
        ["Physical Activity", "Dietary Behaviors", "Medical & Treatment", "Lifestyle Factors", "Environmental Factors"]
    )

    # Dynamic action types based on category
    action_types = {
        "Physical Activity": ["Exercise Session", "Daily Steps", "Sleep", "Physical Therapy", "Sports Activity"],
        "Dietary Behaviors": ["Meal", "Hydration", "Supplement", "Alcohol Consumption", "Diet Change"],
        "Medical & Treatment": ["Medication", "Treatment Session", "Healthcare Appointment", "Alternative Therapy"],
        "Lifestyle Factors": ["Stress Management", "Smoking", "Work Pattern", "Travel", "Social Activity"],
        "Environmental Factors": ["Weather Exposure", "Air Quality", "Seasonal Pattern", "Living Environment", "Workplace Environment"]
    }

    action_type = st.selectbox("Action Type", action_types[action_category])

    # Action tracking form
    with st.form("track_action"):
        col1, col2 = st.columns(2)
        
        with col1:
            # Common fields
            action_date = st.date_input("Date", value=datetime.now())
            action_time = st.time_input("Time", value=datetime.now())
            
            # Dynamic fields based on action type
            if action_type in ["Exercise Session", "Physical Therapy", "Sports Activity"]:
                duration = st.number_input("Duration (minutes)", min_value=1)
                intensity = st.select_slider("Intensity", options=["Low", "Medium", "High"])
                activity_type = st.text_input("Activity Type (e.g., running, yoga)")
            
            elif action_type == "Daily Steps":
                steps = st.number_input("Step Count", min_value=0)
            
            elif action_type == "Sleep":
                sleep_hours = st.number_input("Hours Slept", min_value=0.0, max_value=24.0, step=0.5)
                sleep_quality = st.select_slider("Sleep Quality", options=["Poor", "Fair", "Good", "Excellent"])
            
            elif action_type in ["Meal", "Hydration"]:
                quantity = st.number_input("Quantity", min_value=0.0)
                unit = st.selectbox("Unit", ["ml", "oz", "g", "servings"])
                category = st.text_input("Category/Type")

        with col2:
            # Notes and additional details
            notes = st.text_area("Notes", height=100)
            
            # Impact tracking
            st.subheader("How do you feel?")
            energy_level = st.select_slider("Energy Level", options=["Very Low", "Low", "Normal", "High", "Very High"])
            mood = st.select_slider("Mood", options=["Very Poor", "Poor", "Neutral", "Good", "Very Good"])
            
            if action_type in ["Exercise Session", "Physical Therapy"]:
                pain_level = st.select_slider("Pain Level", options=["None", "Mild", "Moderate", "Severe"])

        submit_button = st.form_submit_button("Track Action")
        
        if submit_button:
            try:
                # Prepare action data
                action_data = {
                    "category": action_category,
                    "type": action_type,
                    "timestamp": datetime.combine(action_date, action_time),
                    "notes": notes,
                    "impact": {
                        "energy_level": energy_level,
                        "mood": mood
                    }
                }

                # Add specific fields based on action type
                if action_type in ["Exercise Session", "Physical Therapy", "Sports Activity"]:
                    action_data.update({
                        "duration": duration,
                        "intensity": intensity,
                        "activity_type": activity_type,
                        "pain_level": pain_level if "pain_level" in locals() else None
                    })
                elif action_type == "Daily Steps":
                    action_data.update({"steps": steps})
                elif action_type == "Sleep":
                    action_data.update({
                        "sleep_hours": sleep_hours,
                        "sleep_quality": sleep_quality
                    })
                elif action_type in ["Meal", "Hydration"]:
                    action_data.update({
                        "quantity": quantity,
                        "unit": unit,
                        "category": category
                    })

                # Fix: Get user ID correctly from session state
                if 'user_id' in st.session_state:
                    user_id = st.session_state.user_id
                    db.collection('users').document(user_id).collection('health_actions').add(action_data)
                    st.success("Action tracked successfully!")
                    time.sleep(2)
                    st.rerun()
                else:
                    st.error("User ID not found. Please log in again.")

            except Exception as e:
                st.error(f"Error tracking action: {str(e)}")

with activities_tab:
    st.subheader("Your Health Actions")
    
    # Date range selector
    col1, col2 = st.columns(2)
    with col1:
        start_date = st.date_input("Start Date", value=datetime.now() - timedelta(days=30))
    with col2:
        end_date = st.date_input("End Date", value=datetime.now())

    try:
        if 'user_id' in st.session_state:
            user_id = st.session_state.user_id
            actions = db.collection('users').document(user_id).collection('health_actions')\
                .where('timestamp', '>=', datetime.combine(start_date, datetime.min.time()))\
                .where('timestamp', '<=', datetime.combine(end_date, datetime.max.time()))\
                .order_by('timestamp', direction=firestore.Query.DESCENDING)\
                .stream()
            
            actions_data = []
            for action in actions:
                action_dict = action.to_dict()
                actions_data.append(action_dict)

            if actions_data:
                # Group actions by date
                current_date = None
                for action in actions_data:
                    action_date = action['timestamp'].strftime('%Y-%m-%d')
                    
                    # Create new date header if date changes
                    if action_date != current_date:
                        current_date = action_date
                        st.write(f"### {action['timestamp'].strftime('%B %d, %Y')}")
                    
                    # Create expandable section for each action
                    with st.expander(f"🔹 {action['type']} - {action['timestamp'].strftime('%I:%M %p')}"):
                        col1, col2 = st.columns(2)
                        
                        with col1:
                            st.write("**Category:**", action['category'])
                            st.write("**Type:**", action['type'])
                            
                            # Display specific fields based on action type
                            if action['type'] in ["Exercise Session", "Physical Therapy", "Sports Activity"]:
                                st.write("**Duration:**", f"{action.get('duration', 'N/A')} minutes")
                                st.write("**Intensity:**", action.get('intensity', 'N/A'))
                                st.write("**Activity:**", action.get('activity_type', 'N/A'))
                            elif action['type'] == "Daily Steps":
                                st.write("**Steps:**", action.get('steps', 'N/A'))
                            elif action['type'] == "Sleep":
                                st.write("**Hours Slept:**", action.get('sleep_hours', 'N/A'))
                                st.write("**Sleep Quality:**", action.get('sleep_quality', 'N/A'))
                            elif action['type'] in ["Meal", "Hydration"]:
                                st.write("**Quantity:**", f"{action.get('quantity', 'N/A')} {action.get('unit', '')}")
                                st.write("**Category:**", action.get('category', 'N/A'))
                        
                        with col2:
                            st.write("**How you felt:**")
                            st.write("Energy Level:", action['impact'].get('energy_level', 'N/A'))
                            st.write("Mood:", action['impact'].get('mood', 'N/A'))
                            if 'pain_level' in action:
                                st.write("Pain Level:", action.get('pain_level', 'N/A'))
                            
                            if action.get('notes'):
                                st.write("**Notes:**")
                                st.write(action['notes'])

            else:
                st.info("No health actions recorded in the selected date range. Start tracking actions to see your history.")

        else:
            st.error("User ID not found. Please log in again.")

    except Exception as e:
        st.error(f"Error loading health actions: {str(e)}")
        logger.error(f"Error loading health actions: {str(e)}")

# Initialize session state variables for custom prompts if they don't exist
if 'health_tracking_prompt' not in st.session_state:
    st.session_state.health_tracking_prompt = ""
if 'show_health_tracking_prompt_input' not in st.session_state:
    st.session_state.show_health_tracking_prompt_input = False
if 'health_tracking_prompt_success' not in st.session_state:
    st.session_state.health_tracking_prompt_success = False

def toggle_health_tracking_prompt_input():
    st.session_state.show_health_tracking_prompt_input = not st.session_state.show_health_tracking_prompt_input
    st.session_state.health_tracking_prompt_success = False

def cancel_health_tracking_prompt():
    st.session_state.show_health_tracking_prompt_input = False
    st.session_state.health_tracking_prompt_success = False

def save_health_tracking_prompt():
    st.session_state.health_tracking_prompt_success = True
    st.session_state.show_health_tracking_prompt_input = False

# Add this cache function after your imports and before the main code
@st.cache_data(ttl=3600, show_spinner=False)  # Cache for 1 hour
def generate_impact_analysis(user_id, activities_summary, lab_results):
    """Generate and cache impact analysis"""
    try:
        # Create prompt for OpenAI
        if st.session_state.health_tracking_prompt:
            # Use custom prompt if available
            prompt = st.session_state.health_tracking_prompt + f"""
            
            Health Activities:
            {json.dumps(activities_summary, indent=2)}

            Lab Results:
            {' '.join(lab_results)}
            """
        else:
            # Use default prompt
            prompt = f"""Analyze the following health activities and lab results data:

            Health Activities:
            {json.dumps(activities_summary, indent=2)}

            Lab Results:
            {' '.join(lab_results)}

            Structure the analysis as follows:

            SECTION FORMAT:
            [Activity Name]
            • Health Markers Impacted:
              - Specific lab values
              - Current measurements
              - Documented improvements
            • Activity Details:
              - Current frequency/intensity
              - Effectiveness on markers
              - Areas of improvement
            • Recommendations:
              - Optimal frequency/intensity
              - Target metrics
              - Suggested modifications

            Requirements:
            - Each section must show direct relationships between activities and specific lab markers
            - Include only evidence-based connections from the provided data
            - Use exact measurements and values
            - Provide specific, measurable targets
            - Focus on quantifiable improvements

            Note: Start directly with the activity sections. No introduction or summary needed."""

        # Get analysis from OpenAI
        response = client.chat.completions.create(
            model="gpt-4-turbo-preview",
            messages=[
                {"role": "system", "content": "You are a health analytics expert specializing in analyzing relationships between activities and health outcomes."},
                {"role": "user", "content": prompt}
            ],
            temperature=0.7
        )

        analysis = response.choices[0].message.content
        return analysis
    except Exception as e:
        logger.error(f"Error generating impact analysis: {str(e)}")
        return None

with impact_tab:
    st.subheader("Health Impact Analysis")
    
    # Add custom prompt functionality - moved to the top
    col1, col2 = st.columns([3, 1])
    with col1:
        st.write("Analyze how your activities are impacting your health markers.")
    with col2:
        # Show success message if prompt was just saved
        if st.session_state.health_tracking_prompt_success:
            st.success("Custom prompt saved!")

        # Button to show/hide custom prompt input
        if not st.session_state.show_health_tracking_prompt_input:
            button_text = "Add Custom Prompt for Health Action Impact Prediction"
            if st.session_state.health_tracking_prompt:
                button_text = "Edit Custom Prompt ✓"
            st.button(button_text, key="health_tracking_prompt_button", on_click=toggle_health_tracking_prompt_input)

    # Show custom prompt input if toggled
    if st.session_state.show_health_tracking_prompt_input:
        with st.container():
            st.write("Customize how the AI analyzes your health activities and lab results:")
            st.session_state.health_tracking_prompt = st.text_area(
                "Custom Health Analysis Prompt", 
                value=st.session_state.health_tracking_prompt,
                height=150,
                key="health_tracking_prompt_input",
                help="Enter a custom prompt to guide the AI in analyzing your health data."
            )
            col1, col2 = st.columns([1, 5])
            with col1:
                st.button("Save Prompt", key="save_health_tracking_prompt", on_click=save_health_tracking_prompt)
            with col2:
                st.button("Cancel", key="cancel_health_tracking_prompt", on_click=cancel_health_tracking_prompt)

    # Display custom prompt indicator if active
    if st.session_state.health_tracking_prompt and not st.session_state.show_health_tracking_prompt_input:
        st.info("Using custom prompt for health analysis")
    
    # Initialize session state for impact analysis if it doesn't exist
    if 'impact_analysis' not in st.session_state:
        st.session_state.impact_analysis = None
        
    # Add buttons for generating/regenerating analysis
    col1, col2 = st.columns([3, 1])
    with col1:
        generate_button = st.button("Generate Analysis")
        
    if generate_button or st.session_state.impact_analysis is None:
        try:
            if 'user_id' not in st.session_state:
                st.error("User ID not found. Please log in again.")
                st.stop()

            user_id = st.session_state.user_id
            
            with st.spinner("Fetching your health data..."):
                # Fetch health actions
                actions = db.collection('users').document(user_id).collection('health_actions')\
                    .order_by('timestamp', direction=firestore.Query.DESCENDING)\
                    .limit(50)\
                    .stream()
                
                actions_data = []
                for action in actions:
                    action_dict = action.to_dict()
                    actions_data.append(action_dict)

                # Fetch lab results from documents
                docs = db.collection('users').document(user_id).collection('documents')\
                    .order_by('uploadDate', direction=firestore.Query.DESCENDING)\
                    .stream()
                
                lab_results = []
                for doc in docs:
                    doc_data = doc.to_dict()
                    if 'extractedText' in doc_data:
                        lab_results.append(doc_data['extractedText'])

            if not actions_data:
                st.warning("No health activities found. Please track some activities to see their impact.")
                st.stop()

            if not lab_results:
                st.warning("No lab results found. Please upload your medical documents to see the impact analysis.")
                st.stop()

            with st.spinner("Analyzing your health data..."):
                # Prepare the data for analysis
                activities_summary = []
                for action in actions_data:
                    summary = {
                        "type": action['type'],
                        "category": action['category'],
                        "timestamp": action['timestamp'].strftime('%Y-%m-%d %H:%M'),
                        "impact": action['impact']
                    }
                    
                    # Add specific details based on action type
                    if 'duration' in action:
                        summary['duration'] = action['duration']
                    if 'intensity' in action:
                        summary['intensity'] = action['intensity']
                    if 'sleep_hours' in action:
                        summary['sleep_hours'] = action['sleep_hours']
                    
                    activities_summary.append(summary)

                # If regenerating, clear the cache
                if generate_button and st.session_state.impact_analysis is not None:
                    generate_impact_analysis.clear()
                
                # Generate or get cached analysis
                analysis = generate_impact_analysis(user_id, activities_summary, lab_results)
                
                # Store in session state
                st.session_state.impact_analysis = analysis

        except Exception as e:
            st.error(f"Error generating impact analysis: {str(e)}")
            logger.error(f"Error in impact analysis: {str(e)}")
    
    # Display the analysis if available
    if st.session_state.impact_analysis:
        analysis = st.session_state.impact_analysis
        
        # Display the analysis in an organized way
        sections = analysis.split('\n\n')
        for section in sections:
            if section.strip():
                # Check if it's a header
                if section.startswith('#'):
                    st.subheader(section.strip('# '))
                else:
                    # Create an expander for each major section
                    header = section.split('\n')[0]
                    with st.expander(header):
                        st.write(section)

        # Add a note about the analysis
        st.info("""
        Note: This analysis is based on your tracked activities and lab results. 
        The correlations and suggestions are AI-generated insights and should be discussed with your healthcare provider.
        """)
    else:
        st.info("Click the 'Generate Analysis' button to analyze how your activities are impacting your health markers.")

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
