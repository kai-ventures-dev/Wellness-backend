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
track_tab, activities_tab, impact_tab, improvement_tab, recommendations_tab = st.tabs(["Track Actions", "View Activities", "Impact Analysis", "📈 Health Improvements", "💡 Recommendations"])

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
        return None

@st.cache_data(ttl=3600, show_spinner=False)
def generate_comprehensive_health_analysis(user_id, activities_summary, lab_results):
    """Generate comprehensive health impact analysis using the new service"""
    try:
        from app.services.health_impact_analyzer import HealthImpactAnalyzer
        
        # Use the new analyzer service
        analysis_result = HealthImpactAnalyzer.analyze_user_health_impact(user_id, 90)
        
        if analysis_result['status'] == 'success':
            return analysis_result
        else:
            return None
            
    except Exception as e:
        return None

with impact_tab:
    st.subheader("🔬 Comprehensive Health Impact Analysis")
    
    # Analysis options
    col1, col2 = st.columns([2, 1])
    with col1:
        analysis_period = st.selectbox(
            "Analysis Period",
            [30, 60, 90, 180],
            format_func=lambda x: f"{x} days",
            help="Select the time period to analyze"
        )
    
    with col2:
        analysis_type = st.selectbox(
            "Analysis Type",
            ["Comprehensive", "Exercise Focus", "Sleep Focus", "Diet Focus"],
            help="Choose what to focus on"
        )
    
    # Generate analysis button
    if st.button("🔍 Generate Comprehensive Analysis", type="primary"):
        try:
            if 'user_id' not in st.session_state:
                st.error("User ID not found. Please log in again.")
                st.stop()

            user_id = st.session_state.user_id
            
            with st.spinner("Performing comprehensive health analysis..."):
                # Use the new comprehensive analysis
                analysis_result = generate_comprehensive_health_analysis(user_id, [], [])
                
                if analysis_result and analysis_result['status'] == 'success':
                    st.session_state.comprehensive_analysis = analysis_result
                    st.success("Analysis completed!")
                else:
                    st.error("Could not complete analysis. Please ensure you have both health activities and lab results.")
                    
        except Exception as e:
            st.error(f"Error generating analysis: {str(e)}")
    
    # Display comprehensive analysis results
    if hasattr(st.session_state, 'comprehensive_analysis') and st.session_state.comprehensive_analysis:
        analysis = st.session_state.comprehensive_analysis
        
        # Display health change alerts
        if 'correlations' in analysis and 'health_changes' in analysis['correlations']:
            health_changes = analysis['correlations']['health_changes']
            
            # Display positive changes
            if health_changes['positive']:
                st.subheader("✅ Positive Health Changes")
                for change in health_changes['positive']:
                    with st.container():
                        st.success(
                            f"**{change['metric']}**: {change['message']}\n\n"
                            f"Current Value: {change['value']} (Normal Range: {change['range']})"
                        )
            
            # Display negative changes
            if health_changes['negative']:
                st.subheader("⚠️ Health Alerts")
                for change in health_changes['negative']:
                    with st.container():
                        st.warning(
                            f"**{change['metric']}**: {change['message']}\n\n"
                            f"Current Value: {change['value']} (Normal Range: {change['range']})"
                        )
            
            if not health_changes['positive'] and not health_changes['negative']:
                st.info("No health changes to display. Upload lab results to see health status alerts.")
        
        # Display insights
        st.subheader("📈 Key Insights")
        for insight in analysis.get('insights', []):
            st.info(insight)
        
        # Display correlations
        st.subheader("🔗 Activity-Health Correlations")
        correlations = analysis.get('correlations', {})
        
        if correlations.get('exercise_impact'):
            with st.expander("🏋‍♂️ Exercise Impact"):
                exercise_data = correlations['exercise_impact']
                col1, col2, col3 = st.columns(3)
                
                with col1:
                    st.metric("Exercise Sessions", exercise_data.get('frequency', 0))
                
                with col2:
                    st.metric("Avg Duration", f"{exercise_data.get('average_duration', 0):.1f} min")
                
                with col3:
                    intensity_data = exercise_data.get('intensity_distribution', {})
                    most_common = max(intensity_data, key=intensity_data.get) if intensity_data else "N/A"
                    st.metric("Most Common Intensity", most_common)
                
                # Health metrics impact
                if exercise_data.get('health_metrics_impact'):
                    st.write("**Impact on Health Metrics:**")
                    for metric, data in exercise_data['health_metrics_impact'].items():
                        st.write(f"• {metric.replace('_', ' ').title()}: {data['status']}")
                        st.write(f"  Recommendation: {data['exercise_recommendation']}")
        
        # Display recommendations
        st.subheader("💡 Personalized Recommendations")
        recommendations = analysis.get('recommendations', [])
        
        for i, rec in enumerate(recommendations):
            priority_color = "🔴" if rec['priority'] == 'high' else "🟡" if rec['priority'] == 'medium' else "🟢"
            st.write(f"{priority_color} **{rec['title']}**")
            st.write(f"   {rec['description']}")
            st.write("")
        
        # Display summary
        st.subheader("📋 Analysis Summary")
        st.write(analysis.get('summary', 'No summary available'))
        
        # Add export functionality
        if st.button("📥 Export Analysis Report"):
            # Create a downloadable report
            report_content = f"""
            Health Impact Analysis Report
            Generated on: {datetime.now().strftime('%Y-%m-%d %H:%M')}
            
            {analysis.get('summary', '')}
            
            Key Insights:
            {chr(10).join(f"• {insight}" for insight in analysis.get('insights', []))}
            
            Recommendations:
            {chr(10).join(f"• {rec['title']}: {rec['description']}" for rec in analysis.get('recommendations', []))}
            """
            
            st.download_button(
                label="Download Report",
                data=report_content,
                file_name=f"health_impact_analysis_{datetime.now().strftime('%Y%m%d')}.txt",
                mime="text/plain"
            )

# Health Improvements Tab
with improvement_tab:
    st.subheader("📈 Health Improvement Tracking")
    st.markdown("Track how your activities are improving your health metrics over time")
    
    if 'user_id' not in st.session_state:
        st.error("User ID not found. Please log in again.")
        st.stop()
    
    user_id = st.session_state.user_id
    
    # Time period selection
    col1, col2 = st.columns([2, 1])
    
    with col1:
        time_period = st.selectbox(
            "Analysis Period",
            [30, 60, 90, 180],
            index=2,
            format_func=lambda x: f"{x} days"
        )
        
        if st.button("🔄 Analyze Health Improvements", type="primary"):
            with st.spinner("Analyzing your health improvements..."):
                try:
                    import requests
                    
                    token = st.session_state.get('auth_token')
                    if not token:
                        st.error("Authentication token not found. Please log in again.")
                        st.stop()
                    
                    headers = {
                        'Authorization': f'Bearer {token}',
                        'Content-Type': 'application/json'
                    }
                    
                    # Get health improvement analysis
                    response = requests.get(
                        f"/api/health/improvement-summary/{user_id}?time_period={time_period}",
                        headers=headers
                    )
                    
                    if response.status_code == 200:
                        result = response.json()
                        if result.get('status') == 'success':
                            data = result.get('data', {})
                            st.session_state.health_improvement_data = data
                            st.success("Health improvement analysis completed!")
                            st.rerun()
                        else:
                            st.error(f"Analysis failed: {result.get('message', 'Unknown error')}")
                    else:
                        st.error(f"API request failed: {response.status_code}")
                        
                except Exception as e:
                    st.error(f"Error analyzing health improvements: {str(e)}")
    
    with col2:
        st.subheader("Quick Actions")
        
        if st.button("📊 Detailed Analysis"):
            st.session_state.show_detailed_improvement = True
        
        if st.button("📈 Trend Charts"):
            st.session_state.show_improvement_charts = True
    
    # Display health improvement results
    if 'health_improvement_data' in st.session_state:
        data = st.session_state.health_improvement_data
        
        # Natural response
        st.subheader("📈 Health Improvement Analysis")
        natural_response = data.get('natural_response', '')
        
        if natural_response:
            st.write(natural_response)
        else:
            st.info("No analysis available. Please ensure you have uploaded medical documents and tracked some activities.")
        
        # Health trends summary
        health_trends = data.get('health_trends', {})
        positive_trends = health_trends.get('positive', [])
        negative_trends = health_trends.get('negative', [])
        
        if positive_trends or negative_trends:
            st.subheader("📊 Health Trends Summary")
            
            col1, col2 = st.columns(2)
            
            with col1:
                if positive_trends:
                    st.success("✅ Improving Metrics")
                    for trend in positive_trends[:3]:
                        st.write(f"• {trend['test_name']}: {trend['change_percentage']}% {trend['trend']}")
            
            with col2:
                if negative_trends:
                    st.warning("⚠️ Metrics Needing Attention")
                    for trend in negative_trends[:3]:
                        st.write(f"• {trend['test_name']}: {trend['change_percentage']}% {trend['trend']}")
        
        # Recommendations
        recommendations = data.get('recommendations', [])
        if recommendations:
            st.subheader("💡 Recommended Activities")
            for i, rec in enumerate(recommendations[:3], 1):
                with st.container():
                    st.write(f"**{i}. {rec['activity'].title()}**")
                    st.write(f"*{rec['reason']}*")
                    if rec.get('benefits'):
                        st.write(f"Benefits: {rec['benefits']}")
                    st.divider()
        
        # Analysis period info
        st.caption(f"Analysis based on the last {data.get('analysis_period_days', 90)} days of data")

# Recommendations Tab
with recommendations_tab:
    st.subheader("💡 Personalized Health Recommendations")
    st.markdown("Get AI-powered recommendations based on your health data and activities")
    
    if 'user_id' not in st.session_state:
        st.error("User ID not found. Please log in again.")
        st.stop()
    
    user_id = st.session_state.user_id
    
    # Generate recommendations section
    col1, col2 = st.columns([2, 1])
    
    with col1:
        st.subheader("Generate New Recommendations")
        
        if st.button("🔄 Generate Personalized Recommendations", type="primary"):
            with st.spinner("Analyzing your health data and generating recommendations..."):
                try:
                    # Make API call to generate recommendations
                    import requests
                    
                    token = st.session_state.get('auth_token')
                    if not token:
                        st.error("Authentication token not found. Please log in again.")
                        st.stop()
                    
                    headers = {
                        'Authorization': f'Bearer {token}',
                        'Content-Type': 'application/json'
                    }
                    
                    response = requests.post(
                        f"/api/recommendations/generate/{user_id}",
                        headers=headers,
                        json={'analysis_period': 90}
                    )
                    
                    if response.status_code == 200:
                        result = response.json()
                        if result.get('status') == 'success':
                            st.success(f"Generated {result.get('total_generated', 0)} personalized recommendations!")
                            st.session_state.recommendations_generated = True
                            st.rerun()
                        else:
                            st.error(f"Failed to generate recommendations: {result.get('message', 'Unknown error')}")
                    else:
                        st.error(f"API request failed: {response.status_code}")
                        
                except Exception as e:
                    st.error(f"Error generating recommendations: {str(e)}")
    
    with col2:
        st.subheader("Quick Actions")
        
        if st.button("📊 View Recommendation Stats"):
            st.session_state.show_recommendation_stats = True
        
        if st.button("⭐ Rate Recommendations"):
            st.session_state.show_rating_interface = True
    
    # Display existing recommendations
    st.subheader("Your Current Recommendations")
    
    try:
        import requests
        
        token = st.session_state.get('auth_token')
        if not token:
            st.error("Authentication token not found. Please log in again.")
            st.stop()
        
        headers = {
            'Authorization': f'Bearer {token}',
            'Content-Type': 'application/json'
        }
        
        # Get user recommendations
        response = requests.get(f"/api/recommendations/user/{user_id}", headers=headers)
        
        if response.status_code == 200:
            result = response.json()
            if result.get('status') == 'success':
                recommendations = result.get('recommendations', [])
                
                if not recommendations:
                    st.info("No recommendations found. Click 'Generate Personalized Recommendations' to get started!")
                else:
                    # Filter options
                    col1, col2, col3 = st.columns(3)
                    
                    with col1:
                        category_filter = st.selectbox(
                            "Filter by Category",
                            ["All"] + list(set([r.get('category', 'Unknown').title() for r in recommendations]))
                        )
                    
                    with col2:
                        priority_filter = st.selectbox(
                            "Filter by Priority",
                            ["All", "High", "Medium", "Low"]
                        )
                    
                    with col3:
                        rating_filter = st.selectbox(
                            "Filter by Rating",
                            ["All", "Rated", "Not Rated"]
                        )
                    
                    # Apply filters
                    filtered_recommendations = recommendations
                    
                    if category_filter != "All":
                        filtered_recommendations = [r for r in filtered_recommendations 
                                                  if r.get('category', '').title() == category_filter]
                    
                    if priority_filter != "All":
                        filtered_recommendations = [r for r in filtered_recommendations 
                                                  if r.get('priority', '').title() == priority_filter]
                    
                    if rating_filter == "Rated":
                        filtered_recommendations = [r for r in filtered_recommendations 
                                                  if r.get('rating') is not None]
                    elif rating_filter == "Not Rated":
                        filtered_recommendations = [r for r in filtered_recommendations 
                                                  if r.get('rating') is None]
                    
                    st.write(f"Showing {len(filtered_recommendations)} of {len(recommendations)} recommendations")
                    
                    # Display recommendations
                    for i, recommendation in enumerate(filtered_recommendations):
                        with st.expander(f"💡 {recommendation.get('title', 'Untitled')}", expanded=True):
                            priority_emoji = "🔴" if recommendation.get('priority') == 'high' else "🟡" if recommendation.get('priority') == 'medium' else "🟢"
                            
                            col1, col2 = st.columns([3, 1])
                            
                            with col1:
                                st.write(f"**Category:** {recommendation.get('category', 'Unknown').title()}")
                                st.write(f"**Priority:** {priority_emoji} {recommendation.get('priority', 'medium').title()}")
                                
                                # Show if recommendation is data-driven
                                if recommendation.get('data_based'):
                                    st.success("📊 Based on your health data and activities")
                                
                                st.write(f"**Description:** {recommendation.get('description', 'No description available')}")
                            
                            with col2:
                                # Show data insights if available
                                if recommendation.get('current_activities'):
                                    st.write("**Current Activities:**")
                                    for activity in recommendation['current_activities']:
                                        st.write(f"• {activity}")
                                
                                if recommendation.get('current_exercise_frequency'):
                                    st.write(f"**Exercise Frequency:** {recommendation['current_exercise_frequency']} sessions")
                                
                                if recommendation.get('current_duration'):
                                    st.write(f"**Current Duration:** {recommendation['current_duration']:.0f} min")
                                
                                if recommendation.get('current_intensity'):
                                    st.write(f"**Current Intensity:** {recommendation['current_intensity']}")
                            
                            # Show health metrics this recommendation targets
                            health_metrics = recommendation.get('target_metrics', [])
                            if health_metrics:
                                st.write("**Target Health Metrics:**")
                                for metric in health_metrics:
                                    st.write(f"• {metric.replace('_', ' ').title()}")
                            
                            # Rating section
                            if recommendation.get('rating'):
                                st.write(f"**Your Rating:** {'⭐' * recommendation['rating']} ({recommendation['rating']}/5)")
                                if recommendation.get('rating_comment'):
                                    st.write(f"**Comment:** {recommendation['rating_comment']}")
                            else:
                                st.write("**Not rated yet**")
                                
                                # Rating interface
                                col1, col2 = st.columns([1, 1])
                                
                                with col1:
                                    rating = st.selectbox(
                                        "Rate this recommendation:",
                                        [1, 2, 3, 4, 5],
                                        format_func=lambda x: f"{x} {'⭐' * x}",
                                        key=f"rating_{recommendation['id']}"
                                    )
                                
                                with col2:
                                    if st.button("Submit Rating", key=f"submit_{recommendation['id']}"):
                                        comment = st.text_area(
                                            "Add a comment (optional):",
                                            key=f"comment_{recommendation['id']}",
                                            max_chars=200
                                        )
                                        
                                        # Submit rating
                                        rating_response = requests.post(
                                            f"/api/recommendations/rate/{recommendation['id']}",
                                            headers=headers,
                                            json={'rating': rating, 'comment': comment}
                                        )
                                        
                                        if rating_response.status_code == 200:
                                            st.success("Rating submitted successfully!")
                                            st.rerun()
                                        else:
                                            st.error("Failed to submit rating.")
            else:
                st.error(f"Failed to load recommendations: {result.get('message', 'Unknown error')}")
        else:
            st.error(f"API request failed: {response.status_code}")
            
    except Exception as e:
        st.error(f"Error loading recommendations: {str(e)}")
    
    # Recommendation insights
    if st.session_state.get('show_recommendation_stats'):
        st.subheader("📊 Recommendation Insights")
        
        try:
            response = requests.get(f"/api/recommendations/insights/{user_id}", headers=headers)
            
            if response.status_code == 200:
                result = response.json()
                if result.get('status') == 'success':
                    insights = result.get('insights', {})
                    stats = insights.get('stats', {})
                    
                    # Display statistics
                    col1, col2, col3, col4 = st.columns(4)
                    
                    with col1:
                        st.metric("Total Recommendations", stats.get('total_recommendations', 0))
                    
                    with col2:
                        st.metric("Active Recommendations", stats.get('active_recommendations', 0))
                    
                    with col3:
                        st.metric("Rated Recommendations", stats.get('rated_recommendations', 0))
                    
                    with col4:
                        if stats.get('average_rating', 0) > 0:
                            st.metric("Average Rating", f"{stats.get('average_rating', 0):.1f} ⭐")
                        else:
                            st.metric("Average Rating", "N/A")
                    
                    # Display insights
                    if insights.get('insights'):
                        st.subheader("Personalized Insights")
                        for insight in insights['insights']:
                            st.info(insight)
                else:
                    st.error(f"Failed to load insights: {result.get('message', 'Unknown error')}")
            else:
                st.error(f"API request failed: {response.status_code}")
                
        except Exception as e:
            st.error(f"Error loading insights: {str(e)}")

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
