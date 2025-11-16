import streamlit as st
import plotly.graph_objects as go
import pandas as pd
import re
import logging
import firebase_admin
from firebase_admin import firestore, auth
import os
from openai import OpenAI
from datetime import datetime
import requests

# API Configuration - can be set via environment variable for different deployments
API_URL = os.getenv('API_BASE_URL', 'http://localhost:8080')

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
def fetch_lab_results(user_id, token):
    """Fetch and cache lab results from API"""
    try:
        if check_session_expired():
            return None
            
        headers = {
            'Authorization': f'Bearer {token}'
        }
        response = requests.get(
            f"{API_URL}/api/lab-results/{user_id}",
            headers=headers
        )
        if response.status_code == 401:  # Unauthorized - token expired
            st.session_state.authentication_status = None
            st.warning("Your session has expired. Please log in again.")
            if st.button("Go to Login"):
                st.switch_page("Home.py")
            return None
        if response.status_code == 200:
            return response.json()
        return None
    except Exception as e:
        logger.error(f"Error fetching lab results: {str(e)}")
        return None

# Initialize session state variables for custom prompts if they don't exist
if 'wellness_goal_prompt' not in st.session_state:
    st.session_state.wellness_goal_prompt = ""
if 'show_wellness_prompt_input' not in st.session_state:
    st.session_state.show_wellness_prompt_input = False
if 'wellness_prompt_success' not in st.session_state:
    st.session_state.wellness_prompt_success = False

def toggle_wellness_prompt_input():
    st.session_state.show_wellness_prompt_input = not st.session_state.show_wellness_prompt_input
    st.session_state.wellness_prompt_success = False

def cancel_wellness_prompt():
    st.session_state.show_wellness_prompt_input = False
    st.session_state.wellness_prompt_success = False

def save_wellness_prompt():
    st.session_state.wellness_prompt_success = True
    st.session_state.show_wellness_prompt_input = False

@st.cache_data(ttl=3600, show_spinner=False)  # Cache for 1 hour
def fetch_recommendations(abnormal_tests, token):
    """Fetch and cache recommendations from API"""
    try:
        # Prepare request data
        request_data = {
            "abnormal_tests": abnormal_tests
        }
        
        # Add custom prompt if available
        if st.session_state.wellness_goal_prompt:
            request_data["custom_prompt"] = st.session_state.wellness_goal_prompt
            
        # Make API call
        response = requests.post(
            f"{API_URL}/api/recommendations",
            headers={
                'Authorization': f'Bearer {token}'
            },
            json=request_data
        )
        
        if response.status_code == 200:
            result = response.json()
            return result.get('data', {})
        else:
            logger.error(f"Error response: {response.text}")
            return {}
    except Exception as e:
        logger.error(f"Error getting batch recommendations: {str(e)}")
        return {}

# Add this helper function after the existing imports and before the main code
def process_test_value(value_str, range_str):
    """Helper function to process test values and determine status"""
    try:
        if not value_str.replace('.', '').replace('-', '').isdigit():
            return None, None, None
            
        value = float(value_str.split()[0])
        
        # First try the standard min-max range format
        range_match = re.search(r'(\d+\.?\d*)\s*-\s*(\d+\.?\d*)', range_str)
        
        if range_match:
            min_val = float(range_match.group(1))
            max_val = float(range_match.group(2))
            
            if value < min_val:
                return value, "LOW", "red"
            elif value > max_val:
                return value, "HIGH", "red"
            return value, "NORMAL", "green"
            
        # Check for less than format (<200)
        less_than_match = re.search(r'<(\d+\.?\d*)', range_str)
        if less_than_match:
            max_val = float(less_than_match.group(1))
            return value, "HIGH" if value >= max_val else "NORMAL", "red" if value >= max_val else "green"
            
        # Check for greater than format (>100)
        greater_than_match = re.search(r'>(\d+\.?\d*)', range_str)
        if greater_than_match:
            min_val = float(greater_than_match.group(1))
            return value, "LOW" if value <= min_val else "NORMAL", "red" if value <= min_val else "green"
            
        return value, "UNKNOWN", None
        
    except (ValueError, AttributeError):
        return None, None, None

def get_batch_improvement_recommendations(abnormal_tests):
    """Get improvement recommendations for all abnormal tests in one call"""
    return fetch_recommendations(abnormal_tests, st.session_state.id_token)

# Initialize logger
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Initialize Firestore client if not already initialized
if not firebase_admin._apps:
    firebase_admin.initialize_app(options={
        'projectId': os.getenv('GOOGLE_CLOUD_PROJECT')
    })
db = firestore.client()

st.set_page_config(page_title="Metric Analysis", page_icon=None)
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

st.title("Metric Comparison")

# Initialize variables at the start
test_data = []
recommendations_found = False

# Get the current user's ID token and user ID
if 'authentication_status' in st.session_state and st.session_state.authentication_status:
    # Get token from the correct session state variable
    if 'id_token' in st.session_state:
        id_token = st.session_state.id_token
    else:
        st.error("Session expired. Please log in again.")
        st.stop()
        
    user_id = st.session_state.user_id
    
    try:
        # Move refresh button to main content
        col1, col2 = st.columns([6, 1])
        with col2:
            if st.button("Refresh"):
                # Clear both caches to force a refresh
                fetch_lab_results.clear()
                fetch_recommendations.clear()
                st.rerun()

        # Show loading spinner when initially loading
        with st.spinner("Loading your health metrics..."):
            start_time = datetime.now()
            
            # Use cached function to fetch data
            api_data = fetch_lab_results(
                st.session_state.user_id,
                st.session_state.id_token
            )
            
            if api_data:
                test_data = api_data['data'].get('testResults', [])
                lab_results = []  # Keep this for compatibility
            else:
                st.error("Failed to fetch lab results")
                st.stop()

            end_time = datetime.now()
            logger.info(f"Time to fetch/load data: {end_time - start_time}")

        logger.info(f"Found {len(test_data)} test results")
        
        if not test_data and not lab_results:
            st.info("No lab results available. Please upload medical documents to view analytics.")
        else:
            # Visual Results Section
            st.subheader("Visual Results")
            
            try:
                if test_data:
                    # Create tabs for different views
                    graph_tab, table_tab = st.tabs(["📈 Graph View", "📊 Table View"])
                    
                    with table_tab:
                        # Optimize table data creation - do it once
                        table_data = []
                        for test in test_data:
                            try:
                                value_str = str(test.get('value', '0')).split()[0]
                                range_str = test.get('range', '')
                                
                                value, status, _ = process_test_value(value_str, range_str)
                                if value is not None and status is not None:
                                    table_data.append({
                                        'Test Name': test.get('name', ''),
                                        'Value': f"{value} {test.get('units', '')}",
                                        'Normal Range': range_str,
                                        'Status': status
                                    })
                            except (ValueError, AttributeError) as e:
                                continue
                        
                        if table_data:
                            df = pd.DataFrame(table_data)
                            
                            # Simplified styling function
                            def highlight_status(val):
                                return 'color: red' if val in ['HIGH', 'LOW'] else 'color: green' if val == 'NORMAL' else ''
                            
                            styled_df = df.style.applymap(highlight_status, subset=['Status'])
                            st.dataframe(styled_df, use_container_width=True)
                        else:
                            st.info("No test results available for table view.")
                    
                    with graph_tab:
                        # Process test data for visualization once
                        numeric_tests = []
                        for test in test_data:
                            try:
                                value_str = str(test.get('value', '')).split()[0]
                                if value_str.replace('.', '').replace('-', '').isdigit():
                                    numeric_tests.append(test)
                            except (ValueError, AttributeError):
                                continue
                        
                        if numeric_tests:
                            # Create single figure with all data
                            fig = go.Figure()
                            
                            # Process all data at once
                            x_values = []
                            y_values = []
                            colors = []
                            hover_texts = []
                            
                            for test in sorted(numeric_tests, key=lambda x: x.get('name', '')):
                                try:
                                    value = float(test.get('value', '0').split()[0])
                                    range_str = test.get('range', '0-100')
                                    range_match = re.search(r'(\d+\.?\d*)\s*-\s*(\d+\.?\d*)', range_str)
                                    
                                    if range_match:
                                        min_val = float(range_match.group(1))
                                        max_val = float(range_match.group(2))
                                        
                                        color = 'red' if value < min_val or value > max_val else 'green'
                                        status = "TOO LOW" if value < min_val else "TOO HIGH" if value > max_val else "NORMAL"
                                        
                                        x_values.append(test.get('name', ''))
                                        y_values.append(value)
                                        colors.append(color)
                                        
                                        hover_text = (
                                            f"Value: {value} {test.get('units', '')}<br>"
                                            f"Status: {status}<br>"
                                            f"Range: {range_str}"
                                        )
                                        hover_texts.append(hover_text)
                                        
                                except (ValueError, AttributeError):
                                    continue
                            
                            # Single trace addition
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
                            
                            # Single layout update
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
                            
                            st.plotly_chart(fig, use_container_width=True)
                        else:
                            st.info("No numeric test results found for visualization.")
                else:
                    st.info("No test results available. Please upload medical documents to view analytics.")
            except Exception as e:
                logger.error(f"Error creating visualization: {str(e)}")
                st.error("Error creating visualization. Please try again later.")
            
            # Health Impact Analysis Section
            st.subheader("Health Impact Analysis (AI-Powered)")
            try:
                # Create a fallback analysis from the test data
                fallback_analysis = {
                    "status": "success",
                    "summary": "Analysis based on your latest lab results.",
                    "test_analysis": {}
                }
                
                # Initialize counters before using them
                high_count = 0
                low_count = 0
                normal_count = 0
                
                for test in test_data:
                    try:
                        value_str = str(test.get('value', '0')).split()[0]
                        range_str = test.get('range', '')
                        
                        value, status, _ = process_test_value(value_str, range_str)
                        if value is not None and status is not None:
                            if status == "HIGH":
                                high_count += 1
                            elif status == "LOW":
                                low_count += 1
                            else:
                                normal_count += 1
                                
                            fallback_analysis["test_analysis"][test.get('name', '')] = {
                                "status": status,
                                "analysis": f"Value is {status.lower()} compared to reference range",
                                "recommendations": [
                                    "Consult with your healthcare provider for personalized advice",
                                    "Continue monitoring this value regularly",
                                    "Follow the recommendations in the Test Improvement section below"
                                ]
                            }
                    except (ValueError, TypeError, AttributeError):
                        continue

                # Create tabs for different analysis views
                summary_tab, trends_tab = st.tabs(["📊 Summary", "📈 Trends"])
                
                with summary_tab:
                    st.markdown("### Overall Health Summary")
                    st.write(fallback_analysis.get('summary'))
                    
                    # Process test data for analysis using same logic as graph/table
                    high_count = 0
                    low_count = 0
                    normal_count = 0
                    
                    for test in test_data:
                        try:
                            value_str = str(test.get('value', '0')).split()[0]
                            if value_str.replace('.', '').replace('-', '').isdigit():
                                value = float(value_str)
                                range_str = test.get('range', '')
                                
                                # First try the standard min-max range format
                                range_match = re.search(r'(\d+\.?\d*)\s*-\s*(\d+\.?\d*)', range_str)
                                
                                if range_match:
                                    min_val = float(range_match.group(1))
                                    max_val = float(range_match.group(2))
                                    
                                    if value < min_val:
                                        low_count += 1
                                    elif value > max_val:
                                        high_count += 1
                                    else:
                                        normal_count += 1
                                else:
                                    # Check for less than format (<200)
                                    less_than_match = re.search(r'<(\d+\.?\d*)', range_str)
                                    if less_than_match:
                                        max_val = float(less_than_match.group(1))
                                        normal_count += 1
                                    else:
                                        # Check for greater than format (>100)
                                        greater_than_match = re.search(r'>(\d+\.?\d*)', range_str)
                                        if greater_than_match:
                                            min_val = float(greater_than_match.group(1))
                                            normal_count += 1
                                        else:
                                            # If no valid range format is found, mark as unknown
                                            normal_count += 1
                        except (ValueError, AttributeError) as e:
                            logger.error(f"Error processing test for summary: {test.get('name', 'Unknown')} - {str(e)}")
                            continue
                    
                    # Display metrics
                    col1, col2, col3 = st.columns(3)
                    with col1:
                        st.metric("High Values", high_count, delta=None, 
                                delta_color="inverse")
                    with col2:
                        st.metric("Low Values", low_count, delta=None, 
                                delta_color="inverse")
                    with col3:
                        st.metric("Normal Values", normal_count, delta=None, 
                                delta_color="normal")
                
                with trends_tab:
                    st.markdown("### Health Trends")
                    
                    try:
                        # Create data for bar chart
                        trend_data = []
                        for test in test_data:
                            try:
                                value_str = str(test.get('value', '0')).split()[0]
                                if value_str.replace('.', '').replace('-', '').isdigit():
                                    value = float(value_str)
                                    range_str = test.get('range', '')
                                    
                                    # First try the standard min-max range format
                                    range_match = re.search(r'(\d+\.?\d*)\s*-\s*(\d+\.?\d*)', range_str)
                                    
                                    if range_match:
                                        min_val = float(range_match.group(1))
                                        max_val = float(range_match.group(2))
                                        
                                        # Determine status and color
                                        if value < min_val:
                                            status = "Below Range"
                                            color = 'red'
                                        elif value > max_val:
                                            status = "Above Range"
                                            color = 'red'
                                        else:
                                            status = "Within Range"
                                            color = 'green'
                                        
                                        trend_data.append({
                                            'name': test.get('name', ''),
                                            'value': value,
                                            'min': min_val,
                                            'max': max_val,
                                            'units': test.get('units', ''),
                                            'status': status,
                                            'color': color
                                        })
                            except (ValueError, AttributeError) as e:
                                continue
                        
                        if trend_data:
                            # Create bar chart using plotly
                            fig = go.Figure()
                            
                            # Add bars for current values
                            fig.add_trace(go.Bar(
                                name='Current Value',
                                x=[t['name'] for t in trend_data],
                                y=[t['value'] for t in trend_data],
                                marker_color=[t['color'] for t in trend_data],
                                text=[f"{t['value']} {t['units']}<br>{t['status']}" for t in trend_data],
                                hovertemplate="<b>%{x}</b><br>" +
                                            "Value: %{text}<br>" +
                                            "Range: %{customdata[0]} - %{customdata[1]}<br>" +
                                            "<extra></extra>",
                                customdata=[[t['min'], t['max']] for t in trend_data]
                            ))
                            
                            # Update layout
                            fig.update_layout(
                                title="Test Values vs Normal Ranges",
                                height=400,
                                showlegend=False,
                                xaxis=dict(
                                    title="",
                                    tickangle=45,
                                    gridcolor='rgba(128, 128, 128, 0.2)',
                                ),
                                yaxis=dict(
                                    title="Value",
                                    gridcolor='rgba(128, 128, 128, 0.2)',
                                    zeroline=True,
                                    zerolinecolor='rgba(128, 128, 128, 0.2)',
                                ),
                                plot_bgcolor='white',
                                paper_bgcolor='white',
                                margin=dict(l=50, r=50, t=50, b=100)
                            )
                            
                            # Display the chart
                            st.plotly_chart(fig, use_container_width=True)
                            
                            # Add a brief explanation
                            st.markdown("""
                            **Chart Explanation:**
                            - Green bars indicate values within normal range
                            - Red bars indicate values outside normal range
                            - Hover over bars to see exact values and ranges
                            """)
                        else:
                            st.info("No numeric test results available for trend analysis.")
                            
                    except Exception as e:
                        logger.error(f"Error creating trend chart: {str(e)}")
                        st.error("Error creating trend analysis. Please try again later.")
            
            except Exception as e:
                logger.error(f"Error in health impact analysis: {str(e)}")
                st.error("An error occurred while analyzing your health data. Please check the Test Improvement Recommendations section below for detailed recommendations.")
                    
    except Exception as e:
        logger.error(f"Error loading analytics: {str(e)}")
        st.error(f"Error loading analytics: {str(e)}")
else:
    st.warning("Please log in to view analytics.")

# Improvement Recommendations Section
st.header("Wellness Goal Suggestions")

# Add custom prompt functionality
col1, col2 = st.columns([3, 1])
with col1:
    st.write("Get personalized recommendations for improving your test results.")
with col2:
    # Show success message if prompt was just saved
    if st.session_state.wellness_prompt_success:
        st.success("Custom prompt saved!")

    # Button to show/hide custom prompt input
    if not st.session_state.show_wellness_prompt_input:
        button_text = "Add Custom Prompt for Wellness Goal Suggestions"
        if st.session_state.wellness_goal_prompt:
            button_text = "Edit Custom Prompt ✓"
        st.button(button_text, key="wellness_prompt_button", on_click=toggle_wellness_prompt_input)

# Show custom prompt input if toggled
if st.session_state.show_wellness_prompt_input:
    with st.container():
        st.write("Customize how the AI generates wellness goal recommendations:")
        st.session_state.wellness_goal_prompt = st.text_area(
            "Custom Wellness Goal Prompt", 
            value=st.session_state.wellness_goal_prompt,
            height=150,
            key="wellness_goal_prompt_input",
            help="Enter a custom prompt to guide the AI in generating wellness goal recommendations."
        )
        col1, col2 = st.columns([1, 5])
        with col1:
            st.button("Save Prompt", key="save_wellness_prompt", on_click=save_wellness_prompt)
        with col2:
            st.button("Cancel", key="cancel_wellness_prompt", on_click=cancel_wellness_prompt)

# Display custom prompt indicator if active
if st.session_state.wellness_goal_prompt and not st.session_state.show_wellness_prompt_input:
    st.info("Using custom prompt for recommendations")

if test_data:
    # Collect all abnormal tests first
    abnormal_tests = []
    for test in test_data:
        try:
            value = str(test.get('value', '0'))
            range_str = test.get('range', '')
            
            # First try the standard min-max range format
            range_match = re.search(r'(\d+\.?\d*)\s*-\s*(\d+\.?\d*)', range_str)
            
            if range_match:
                try:
                    current = float(value.split()[0])
                    min_val = float(range_match.group(1))
                    max_val = float(range_match.group(2))
                    
                    # Check if value is outside normal range
                    if current < min_val or current > max_val:
                        abnormal_tests.append({
                            'name': test.get('name', ''),
                            'current': current,
                            'range': range_str,
                            'status': 'LOW' if current < min_val else 'HIGH',
                            'units': test.get('units', '')
                        })
                except (ValueError, TypeError):
                    continue
                    
        except Exception as e:
            logger.error(f"Error processing test {test.get('name')}: {str(e)}")
            continue
    
    if abnormal_tests:
        # Get recommendations for all abnormal tests in one call
        with st.spinner("Generating new recommendations..."):
            recommendations_dict = get_batch_improvement_recommendations(abnormal_tests)
        
        # Display recommendations
        for test_info in abnormal_tests:
            test_name = test_info['name']
            if test_name in recommendations_dict:
                recommendations = recommendations_dict[test_name]
                with st.expander(f"🎯 {test_name} Improvement Plan"):
                    st.markdown(f"""
                    ### Current Status
                    - Current Value: {test_info['current']} {test_info['units']}
                    - Target Range: {recommendations['target_range']} {test_info['units']}
                    - Status: {recommendations['status']}
                    
                    ### Expected Timeline
                    {recommendations['timeline']}
                    
                    ### Recommended Actions
                    """)
                    
                    if 'actions' in recommendations:
                        # Create a DataFrame for actions
                        actions_df = pd.DataFrame(recommendations['actions'])
                        
                        # Group actions by category
                        grouped_actions = {}
                        for _, row in actions_df.iterrows():
                            category = row['category']
                            action = row['action']
                            if category not in grouped_actions:
                                grouped_actions[category] = []
                            grouped_actions[category].append(action)
                        
                        # Create a new DataFrame with grouped actions
                        grouped_df_data = []
                        for category, actions in grouped_actions.items():
                            # Add the first action for the category
                            grouped_df_data.append({
                                'category': category,
                                'action': actions[0],
                                'impact': 'Helps improve test values'
                            })
                            # Add subsequent actions without repeating the category
                            for action in actions[1:]:
                                grouped_df_data.append({
                                    'category': '',  # Empty category for subsequent actions
                                    'action': action,
                                    'impact': 'Helps improve test values'
                                })
                        
                        # Create new DataFrame with grouped data
                        grouped_df = pd.DataFrame(grouped_df_data)
                        
                        # Style the DataFrame
                        def highlight_category(val):
                            colors = {
                                'Physical Activity': 'background-color: #e3f2fd',
                                'Dietary Behaviors': 'background-color: #f1f8e9',
                                'Lifestyle Factors': 'background-color: #fff3e0'
                            }
                            return colors.get(val, '')
                        
                        # Display the DataFrame with styling if category column exists
                        if 'category' in grouped_df.columns:
                            # Reorder columns to show category, action, and impact
                            grouped_df = grouped_df[['category', 'action', 'impact']]
                            styled_df = grouped_df.style.map(
                                highlight_category, 
                                subset=['category']
                            )
                            st.dataframe(styled_df, use_container_width=True)
                        else:
                            st.dataframe(grouped_df, use_container_width=True)
                        
                        st.markdown("""
                        ### Tracking Progress
                        To see the impact of these actions:
                        1. Track your recommended actions in the Health Tracking page
                        2. Get new lab tests after the suggested timeline
                        3. Return here to see your progress
                        """)
    else:
        st.info("All your test results are within normal ranges. Keep up the good work!")

