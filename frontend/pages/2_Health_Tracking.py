import streamlit as st
from datetime import datetime, timedelta
import time
import firebase_admin
from firebase_admin import auth, firestore
import logging
import plotly.graph_objects as go
import pandas as pd
import os

# Initialize logger
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Initialize Firestore if not already initialized
if not firebase_admin._apps:
    firebase_admin.initialize_app(options={
        'projectId': os.getenv('GOOGLE_CLOUD_PROJECT')
    })
db = firestore.client()

# Check if user is logged in
if 'user' not in st.session_state or not st.session_state.user:
    st.warning("Please log in to view this page.")
    if st.button("Go to Login"):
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
track_tab, impact_tab = st.tabs(["Track Actions", "View Impact"])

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

with impact_tab:
    st.subheader("Action Impact Analysis")
    
    # Date range selector
    col1, col2 = st.columns(2)
    with col1:
        start_date = st.date_input("Start Date", value=datetime.now() - timedelta(days=30))
    with col2:
        end_date = st.date_input("End Date", value=datetime.now())

    # Fix: Get user's health actions with correct user ID
    try:
        if 'user_id' in st.session_state:
            user_id = st.session_state.user_id
            actions = db.collection('users').document(user_id).collection('health_actions')\
                .where('timestamp', '>=', datetime.combine(start_date, datetime.min.time()))\
                .where('timestamp', '<=', datetime.combine(end_date, datetime.max.time()))\
                .stream()
            
            actions_data = []
            for action in actions:
                action_dict = action.to_dict()
                action_dict['id'] = action.id
                actions_data.append(action_dict)

            if actions_data:
                # Convert to DataFrame for analysis
                df = pd.DataFrame(actions_data)
                
                # Time series visualization
                st.subheader("Actions Over Time")
                
                # Create figure with secondary y-axis
                fig = go.Figure()

                # Add traces for different metrics
                categories = df['category'].unique()
                for category in categories:
                    category_data = df[df['category'] == category]
                    fig.add_trace(
                        go.Scatter(
                            x=category_data['timestamp'],
                            y=[1] * len(category_data),
                            name=category,
                            mode='markers',
                            hovertext=[f"{row['type']}: {row['notes']}" for _, row in category_data.iterrows()]
                        )
                    )

                # Update layout
                fig.update_layout(
                    title="Health Actions Timeline",
                    xaxis_title="Date",
                    height=400,
                    showlegend=True,
                    hovermode='closest'
                )
                st.plotly_chart(fig, use_container_width=True)

                # Impact Analysis
                st.subheader("Impact Analysis")
                
                # Create tabs for different analysis views
                impact_tabs = st.tabs(["Energy Levels", "Mood Trends", "Activity Patterns"])
                
                with impact_tabs[0]:
                    # Energy levels analysis
                    energy_df = df[df['impact'].apply(lambda x: 'energy_level' in x)]
                    if not energy_df.empty:
                        energy_levels = pd.DataFrame([
                            {'timestamp': row['timestamp'], 
                             'energy_level': row['impact']['energy_level'],
                             'activity': f"{row['category']} - {row['type']}"} 
                            for _, row in energy_df.iterrows()
                        ])
                        
                        fig = go.Figure()
                        fig.add_trace(
                            go.Scatter(
                                x=energy_levels['timestamp'],
                                y=energy_levels['energy_level'],
                                mode='lines+markers',
                                name='Energy Level',
                                hovertext=energy_levels['activity']
                            )
                        )
                        fig.update_layout(
                            title="Energy Levels Over Time",
                            xaxis_title="Date",
                            yaxis_title="Energy Level",
                            height=400
                        )
                        st.plotly_chart(fig, use_container_width=True)
                
                with impact_tabs[1]:
                    # Mood trends analysis
                    mood_df = df[df['impact'].apply(lambda x: 'mood' in x)]
                    if not mood_df.empty:
                        mood_data = pd.DataFrame([
                            {'timestamp': row['timestamp'], 
                             'mood': row['impact']['mood'],
                             'activity': f"{row['category']} - {row['type']}"} 
                            for _, row in mood_df.iterrows()
                        ])
                        
                        fig = go.Figure()
                        fig.add_trace(
                            go.Scatter(
                                x=mood_data['timestamp'],
                                y=mood_data['mood'],
                                mode='lines+markers',
                                name='Mood',
                                hovertext=mood_data['activity']
                            )
                        )
                        fig.update_layout(
                            title="Mood Trends Over Time",
                            xaxis_title="Date",
                            yaxis_title="Mood",
                            height=400
                        )
                        st.plotly_chart(fig, use_container_width=True)
                
                with impact_tabs[2]:
                    # Activity patterns
                    st.write("Activity Frequency by Category")
                    activity_counts = df['category'].value_counts()
                    fig = go.Figure(data=[
                        go.Bar(
                            x=activity_counts.index,
                            y=activity_counts.values
                        )
                    ])
                    fig.update_layout(
                        title="Activity Distribution",
                        xaxis_title="Category",
                        yaxis_title="Number of Activities",
                        height=400
                    )
                    st.plotly_chart(fig, use_container_width=True)

            else:
                st.info("No health actions recorded in the selected date range. Start tracking actions to see the impact analysis.")

        else:
            st.error("User ID not found. Please log in again.")

    except Exception as e:
        st.error(f"Error loading impact analysis: {str(e)}")
        logger.error(f"Error loading impact analysis: {str(e)}") 