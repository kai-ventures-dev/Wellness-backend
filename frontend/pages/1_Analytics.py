import streamlit as st
import plotly.graph_objects as go
import pandas as pd
from datetime import datetime
import re
import logging
import firebase_admin
from firebase_admin import firestore, auth
import os
import requests
from openai import OpenAI
import json

# API Configuration
API_URL = "http://localhost:8080"  # Flask backend URL

# Initialize OpenAI client
client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))

def get_improvement_recommendations(test_name, current_value, reference_range):
    """Get recommended actions for improving a test value using GPT"""
    try:
        range_match = re.search(r'(\d+\.?\d*)\s*-\s*(\d+\.?\d*)', reference_range)
        if range_match:
            # Try to convert current value to float, skip if not possible
            try:
                current = float(current_value.split()[0])
            except (ValueError, TypeError):
                logger.warning(f"Could not convert value '{current_value}' to float for test {test_name}")
                return None

            min_val = float(range_match.group(1))
            max_val = float(range_match.group(2))
            
            if current > max_val:
                status = 'HIGH'
            elif current < min_val:
                status = 'LOW'
            else:
                return None

            # Create prompt for GPT
            system_prompt = """You are a healthcare expert providing recommendations for improving test results. 
            For the given test result that is outside normal range, provide specific, actionable recommendations.
            Include dietary changes, lifestyle modifications, and physical activities that can help improve the test value."""

            user_prompt = f"""Analyze and provide recommendations for:
            Test Name: {test_name}
            Current Value: {current}
            Normal Range: {min_val}-{max_val}
            Status: {status} (outside normal range)
            
            Provide specific recommendations to help bring this value back to normal range.
            Format your response to include:
            1. Status (HIGH/LOW)
            2. List of actions with their categories (Physical Activity/Dietary Behaviors/Lifestyle Factors)
            3. Expected timeline for improvement"""

            try:
                # Get response from GPT
                response = client.chat.completions.create(
                    model="gpt-4",  # Using GPT-4 for better medical knowledge
                    messages=[
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt}
                    ],
                    temperature=0.7
                )

                # Parse the response text into structured format
                response_text = response.choices[0].message.content
                
                # Convert the response text into our expected structure
                result = {
                    "status": status,
                    "actions": [],
                    "timeline": "2-4 weeks for noticeable improvement"  # Default timeline
                }
                
                # Parse the response text to extract actions and timeline
                lines = response_text.split('\n')
                current_category = None
                for line in lines:
                    line = line.strip()
                    if 'timeline' in line.lower():
                        result['timeline'] = line.split(':', 1)[1].strip() if ':' in line else line
                    elif line.endswith(':'):
                        current_category = line[:-1].strip()
                    elif line.startswith('-') and current_category:
                        action = line[1:].strip()
                        if action:
                            result['actions'].append({
                                "category": current_category,
                                "action": action,
                                "impact": "Helps improve test values"  # Default impact
                            })
                
                # Add the current value and target range
                result['current'] = current
                result['target_range'] = f"{min_val}-{max_val}"
                
                return result
            except Exception as api_error:
                logger.error(f"GPT API error: {str(api_error)}")
                return None

    except (ValueError, AttributeError) as e:
        logger.error(f"Error getting recommendations: {str(e)}")
    return None

def get_batch_improvement_recommendations(abnormal_tests):
    """Get recommended actions for multiple abnormal test values using a single GPT call"""
    try:
        # Create prompt for GPT with all abnormal tests
        system_prompt = """You are a healthcare expert providing recommendations for improving test results. 
        For each test result that is outside normal range, provide specific, actionable recommendations.
        
        Format your response for each test exactly as follows:
        
        ===TEST NAME: [Test Name]===
        STATUS: [HIGH/LOW]
        TIMELINE: [Expected timeline for improvement]
        
        RECOMMENDATIONS:
        Physical Activity:
        - [specific exercise recommendation]
        - [another exercise recommendation if applicable]
        
        Dietary Behaviors:
        - [specific dietary recommendation]
        - [another dietary recommendation if applicable]
        
        Lifestyle Factors:
        - [specific lifestyle recommendation]
        - [another lifestyle recommendation if applicable]
        
        ===END TEST==="""

        # Format all abnormal tests in the user prompt
        tests_info = []
        for test in abnormal_tests:
            tests_info.append(f"""
            Test Name: {test['name']}
            Current Value: {test['current']} {test.get('units', '')}
            Normal Range: {test['range']}
            Status: {test['status']}""")

        user_prompt = f"""Analyze and provide recommendations for the following test results:
        {'\n---\n'.join(tests_info)}
        
        Provide specific, actionable recommendations for each test following the exact format specified."""

        try:
            # Get response from GPT
            response = client.chat.completions.create(
                model="gpt-4",
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt}
                ],
                temperature=0.7
            )

            # Parse the response text
            response_text = response.choices[0].message.content
            
            # Split response by test sections
            test_sections = response_text.split('===TEST NAME:')
            
            # Process each test section
            recommendations_dict = {}
            for section in test_sections[1:]:  # Skip the first empty split
                try:
                    # Extract test name
                    test_name = section.split('===')[0].strip()
                    
                    # Find matching test info
                    matching_test = next((test for test in abnormal_tests 
                                       if test['name'].lower() in test_name.lower()), None)
                    
                    if matching_test:
                        # Initialize result structure
                        result = {
                            "status": matching_test['status'],
                            "actions": [],
                            "timeline": "2-4 weeks for noticeable improvement",  # Default timeline
                            "current": matching_test['current'],
                            "target_range": matching_test['range']
                        }
                        
                        # Extract timeline
                        if 'TIMELINE:' in section:
                            timeline = section.split('TIMELINE:')[1].split('\n')[0].strip()
                            result['timeline'] = timeline
                        
                        # Process recommendations by category
                        categories = ['Physical Activity:', 'Dietary Behaviors:', 'Lifestyle Factors:']
                        current_category = None
                        
                        for line in section.split('\n'):
                            line = line.strip()
                            
                            if line in categories:
                                current_category = line[:-1]  # Remove the colon
                            elif line.startswith('-') and current_category:
                                action = line[1:].strip()
                                if action:
                                    result['actions'].append({
                                        "category": current_category,
                                        "action": action,
                                        "impact": "Helps improve test values"  # Default impact
                                    })
                        
                        recommendations_dict[matching_test['name']] = result
                
                except Exception as section_error:
                    logger.error(f"Error processing section: {str(section_error)}")
                    continue
            
            return recommendations_dict

        except Exception as api_error:
            logger.error(f"GPT API error: {str(api_error)}")
            return {}

    except Exception as e:
        logger.error(f"Error getting batch recommendations: {str(e)}")
        return {}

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
    st.stop()

# Add logout button to sidebar
with st.sidebar:
    if st.session_state.authentication_status:
        if st.button("Logout"):
            st.session_state.user = None
            st.session_state.authentication_status = None
            st.rerun()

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
        # Fetch lab results from Firestore
        logger.info(f"Fetching lab results for user: {user_id}")
        lab_results_ref = db.collection('users').document(user_id).collection('labResults').stream()
        lab_results = []
        test_data = []
        
        for doc in lab_results_ref:
            lab_data = doc.to_dict()
            logger.info(f"Processing lab result document: {doc.id}")
            if lab_data:
                logger.info(f"Lab data fields: {list(lab_data.keys())}")
                # Check if testResults exists in the document
                if 'testResults' in lab_data and lab_data['testResults']:
                    logger.info(f"Found {len(lab_data['testResults'])} test results")
                    test_data.extend(lab_data['testResults'])
                # Also check for extracted text that might contain test results
                elif 'extractedText' in lab_data:
                    logger.info(f"Found extracted text in document")
                    lab_results.append(lab_data)
        
        logger.info(f"Found {len(test_data)} test results and {len(lab_results)} lab documents")
        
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
                        # Create DataFrame for table view
                        table_data = []
                        for test in test_data:
                            try:
                                value = float(test.get('value', '0').split()[0])
                                range_str = test.get('range', '')
                                range_match = re.search(r'(\d+\.?\d*)\s*-\s*(\d+\.?\d*)', range_str)
                                
                                if range_match:
                                    min_val = float(range_match.group(1))
                                    max_val = float(range_match.group(2))
                                    
                                    # Determine status
                                    if value < min_val:
                                        status = "LOW"
                                    elif value > max_val:
                                        status = "HIGH"
                                    else:
                                        status = "NORMAL"
                                    
                                    table_data.append({
                                        'Test Name': test.get('name', ''),
                                        'Value': f"{value} {test.get('units', '')}",
                                        'Normal Range': f"{min_val}-{max_val} {test.get('units', '')}",
                                        'Status': status
                                    })
                            except (ValueError, AttributeError) as e:
                                continue
                        
                        if table_data:
                            df = pd.DataFrame(table_data)
                            
                            # Style the DataFrame
                            def highlight_status(val):
                                if val == 'HIGH' or val == 'LOW':
                                    return 'color: red'
                                elif val == 'NORMAL':
                                    return 'color: green'
                                return ''
                            
                            styled_df = df.style.applymap(
                                highlight_status,
                                subset=['Status']
                            )
                            
                            st.dataframe(styled_df, use_container_width=True)
                        else:
                            st.info("No test results available for table view.")
                    
                    with graph_tab:
                        # Add guide for graph view
                        with st.expander("📖 How to read the graph"):
                            st.markdown("""
                            This visualization shows your test results:
                            - The green bar represents the normal range for each test
                            - The marker shows your actual test value
                            - Red markers indicate values outside the normal range
                            - Hover over points to see exact values and ranges
                            """)
                        
                        # Add explanation type selector
                        explanation_type = st.selectbox(
                            "Select explanation type",
                            options=["Simple", "Technical"],
                            key="explanation_type",
                            index=0  # Default to Simple
                        )
                        
                        # Process test data for visualization
                        numeric_tests = []
                        for test in test_data:
                            try:
                                value_str = str(test.get('value', '')).split()[0]
                                if value_str.replace('.', '').replace('-', '').isdigit():
                                    # Get LOINC code from test data
                                    loinc_code = test.get('loinc', '')
                                    if loinc_code:
                                        # Fetch explanation from Firestore
                                        doc_ref = db.collection('common_lab_results').document(str(loinc_code))
                                        doc = doc_ref.get()
                                        if doc.exists:
                                            doc_data = doc.to_dict()
                                            test['simple_explanation'] = doc_data.get('Basic_Explanation', 'No explanation available')
                                            test['technical_explanation'] = doc_data.get('Technical_Explanation', 'No explanation available')
                                    numeric_tests.append(test)
                            except (ValueError, AttributeError) as e:
                                logger.error(f"Error processing test value: {str(e)}")
                                continue
                        
                        if numeric_tests:
                            # Create a single figure for all test results
                            fig = go.Figure()
                            
                            # Sort tests by name for consistent display
                            sorted_tests = sorted(numeric_tests, key=lambda x: x.get('name', ''))
                            
                            # Process test data
                            x_values = []
                            y_values = []
                            colors = []
                            hover_texts = []
                            
                            for test in sorted_tests:
                                try:
                                    value = float(test.get('value', '0').split()[0])
                                    range_str = test.get('range', '')
                                    range_match = re.search(r'(\d+\.?\d*)\s*-\s*(\d+\.?\d*)', range_str)
                                    
                                    if range_match:
                                        min_val = float(range_match.group(1))
                                        max_val = float(range_match.group(2))
                                        
                                        # Determine status and color
                                        if value < min_val:
                                            status = "TOO LOW"
                                            color = 'red'
                                        elif value > max_val:
                                            status = "TOO HIGH"
                                            color = 'red'
                                        else:
                                            status = "NORMAL"
                                            color = 'green'
                                        
                                        x_values.append(test.get('name', ''))
                                        y_values.append(value)
                                        colors.append(color)
                                        
                                        # Add explanation based on selected type
                                        explanation = test.get('simple_explanation' if explanation_type == "Simple" else 'technical_explanation', 'No explanation available')
                                        
                                        hover_texts.append(
                                            f"Value: {value} {test.get('units', '')}<br>"
                                            f"Status: {status}<br>"
                                            f"Normal Range: {min_val}-{max_val}<br>"
                                            f"LOINC: {test.get('loinc', 'N/A')}<br>"
                                            f"Explanation: {explanation}"
                                        )
                                        
                                        # Add reference range as shaded area
                                        fig.add_shape(
                                            type="rect",
                                            x0=len(y_values)-1-0.4,
                                            x1=len(y_values)-1+0.4,
                                            y0=min_val,
                                            y1=max_val,
                                            fillcolor="rgba(0, 255, 0, 0.1)",
                                            line=dict(width=0),
                                            layer="below"
                                        )
                                except (ValueError, AttributeError) as e:
                                    continue
                            
                            if y_values:
                                # Add the line connecting points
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
                                
                                # Update layout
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
                                
                                # Display the figure
                                st.plotly_chart(fig, use_container_width=True)
                            else:
                                st.info("No numeric test results available for visualization.")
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
                
                # Process test data for analysis
                high_count = 0
                low_count = 0
                normal_count = 0
                
                for test in test_data:
                    try:
                        value = float(test.get('value', '0').split()[0])
                        range_str = test.get('range', '')
                        range_match = re.search(r'(\d+\.?\d*)\s*-\s*(\d+\.?\d*)', range_str)
                        
                        if range_match:
                            min_val = float(range_match.group(1))
                            max_val = float(range_match.group(2))
                            
                            status = "NORMAL"
                            if value < min_val:
                                status = "LOW"
                                low_count += 1
                            elif value > max_val:
                                status = "HIGH"
                                high_count += 1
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
                summary_tab, details_tab, trends_tab = st.tabs(["📊 Summary", "📋 Detailed Analysis", "📈 Trends"])
                
                with summary_tab:
                    st.markdown("### Overall Health Summary")
                    st.write(fallback_analysis.get('summary'))
                    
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
                
                with details_tab:
                    st.markdown("### Detailed Test Analysis")
                    for test_name, analysis in fallback_analysis.get('test_analysis', {}).items():
                        with st.expander(f"📊 {test_name}"):
                            status_color = {
                                'HIGH': '🔴 High',
                                'LOW': '🔴 Low',
                                'NORMAL': '🟢 Normal'
                            }.get(analysis.get('status'), '⚪ Unknown')
                            
                            st.markdown(f"**Status:** {status_color}")
                            st.markdown(f"**Analysis:** {analysis.get('analysis', 'No analysis available')}")
                            
                            if analysis.get('recommendations'):
                                st.markdown("**Recommendations:**")
                                for rec in analysis['recommendations']:
                                    st.markdown(f"- {rec}")
                
                with trends_tab:
                    st.markdown("### Health Trends")
                    st.info("Trend analysis will be available once you have multiple test results over time.")
                    st.markdown("""
                    To track your health trends:
                    1. Upload new lab results regularly
                    2. Follow the recommended actions
                    3. Monitor changes in your test values
                    """)
                    
            except Exception as e:
                logger.error(f"Error in health impact analysis: {str(e)}")
                st.error("An error occurred while analyzing your health data. Please check the Test Improvement Recommendations section below for detailed recommendations.")
                
    except Exception as e:
        logger.error(f"Error loading analytics: {str(e)}")
        st.error(f"Error loading analytics: {str(e)}")
else:
    st.warning("Please log in to view analytics.")

# Improvement Recommendations Section
st.subheader("Wellness Goal Suggestions")

if test_data:
    # Collect all abnormal tests first
    abnormal_tests = []
    for test in test_data:
        try:
            value = str(test.get('value', '0'))
            range_str = test.get('range', '')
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