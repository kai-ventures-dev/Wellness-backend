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

# API Configuration
API_URL = "http://localhost:8080"  # Flask backend URL

def get_improvement_recommendations(test_name, current_value, reference_range):
    """Get recommended actions for improving a test value"""
    recommendations = {
        'Cholesterol': {
            'HIGH': {
                'actions': [
                    {'category': 'Physical Activity', 'action': 'Regular aerobic exercise', 'frequency': '30 mins, 5 times/week', 'impact': '5-10% reduction in 3 months'},
                    {'category': 'Dietary Behaviors', 'action': 'Reduce saturated fats', 'frequency': 'Daily', 'impact': '10-15% reduction in 6 months'},
                    {'category': 'Dietary Behaviors', 'action': 'Increase fiber intake', 'frequency': '25-30g daily', 'impact': '3-5% reduction in 3 months'}
                ],
                'timeline': '3-6 months for significant improvement'
            },
            'LOW': {
                'actions': [
                    {'category': 'Dietary Behaviors', 'action': 'Increase healthy fats', 'frequency': 'Daily', 'impact': '5-10% increase in 3 months'},
                    {'category': 'Lifestyle Factors', 'action': 'Regular meals', 'frequency': '3-4 times daily', 'impact': '3-5% improvement in 2 months'}
                ],
                'timeline': '2-3 months for improvement'
            }
        },
        'Glucose': {
            'HIGH': {
                'actions': [
                    {'category': 'Physical Activity', 'action': 'Post-meal walks', 'frequency': '15 mins after meals', 'impact': '10-20% reduction in glucose spikes'},
                    {'category': 'Dietary Behaviors', 'action': 'Low glycemic index foods', 'frequency': 'Every meal', 'impact': '15-25% reduction in average levels'}
                ],
                'timeline': '2-4 weeks for noticeable improvement'
            }
        }
    }
    
    try:
        range_match = re.search(r'(\d+\.?\d*)\s*-\s*(\d+\.?\d*)', reference_range)
        if range_match:
            min_val = float(range_match.group(1))
            max_val = float(range_match.group(2))
            current = float(current_value.split()[0])
            
            if current > max_val:
                status = 'HIGH'
            elif current < min_val:
                status = 'LOW'
            else:
                return None
            
            test_key = next((key for key in recommendations.keys() 
                           if key.lower() in test_name.lower()), None)
            
            if test_key and status in recommendations[test_key]:
                return {
                    'status': status,
                    'current': current,
                    'target_range': f"{min_val}-{max_val}",
                    **recommendations[test_key][status]
                }
    except (ValueError, AttributeError):
        pass
    return None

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
                        
                        # Process test data for visualization
                        numeric_tests = []
                        for test in test_data:
                            try:
                                value_str = str(test.get('value', '')).split()[0]
                                if value_str.replace('.', '').replace('-', '').isdigit():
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
                                        hover_texts.append(
                                            f"Value: {value} {test.get('units', '')}<br>"
                                            f"Status: {status}<br>"
                                            f"Normal Range: {min_val}-{max_val}"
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
                # Call the impact analysis endpoint
                response = requests.get(
                    f"{API_URL}/api/health/impact-analysis/{user_id}",
                    headers={"Authorization": f"Bearer {id_token}"}
                )
                
                if response.status_code == 200:
                    analysis_data = response.json()
                    if analysis_data and analysis_data.get('status') == 'success':
                        # Create tabs for different analysis views
                        summary_tab, details_tab, trends_tab = st.tabs(["📊 Summary", "📋 Detailed Analysis", "📈 Trends"])
                        
                        with summary_tab:
                            st.markdown("### Overall Health Summary")
                            st.write(analysis_data.get('summary', 'Analysis based on your latest lab results.'))
                            
                            # Count abnormal values
                            high_count = sum(1 for test in analysis_data.get('test_analysis', {}).values() 
                                          if test.get('status') == 'HIGH')
                            low_count = sum(1 for test in analysis_data.get('test_analysis', {}).values() 
                                         if test.get('status') == 'LOW')
                            normal_count = sum(1 for test in analysis_data.get('test_analysis', {}).values() 
                                            if test.get('status') == 'NORMAL')
                            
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
                            for test_name, analysis in analysis_data.get('test_analysis', {}).items():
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
                    else:
                        st.warning("No analysis data available. Please upload more medical documents for a comprehensive analysis.")
                else:
                    st.error("Failed to fetch AI analysis. Please try again later.")
            except Exception as e:
                logger.error(f"Error fetching impact analysis: {str(e)}")
                st.error("Error fetching impact analysis. Please try again later.")
                
    except Exception as e:
        logger.error(f"Error loading analytics: {str(e)}")
        st.error(f"Error loading analytics: {str(e)}")
else:
    st.warning("Please log in to view analytics.")

# Improvement Recommendations Section
st.subheader("Test Improvement Recommendations")

if test_data:
    recommendations_found = False
    for test in test_data:
        try:
            recommendations = get_improvement_recommendations(
                test.get('name', ''),
                test.get('value', ''),
                test.get('range', '')
            )
            
            if recommendations:
                recommendations_found = True
                with st.expander(f"🎯 {test['name']} Improvement Plan"):
                    st.markdown(f"""
                    ### Current Status
                    - Current Value: {test['value']}
                    - Target Range: {recommendations['target_range']}
                    - Status: {recommendations['status']}
                    
                    ### Expected Timeline
                    {recommendations['timeline']}
                    
                    ### Recommended Actions
                    """)
                    
                    if 'actions' in recommendations:
                        # Create a DataFrame for actions
                        actions_df = pd.DataFrame(recommendations['actions'])
                        
                        # Style the DataFrame
                        def highlight_category(val):
                            colors = {
                                'Physical Activity': 'background-color: #e3f2fd',
                                'Dietary Behaviors': 'background-color: #f1f8e9',
                                'Lifestyle Factors': 'background-color: #fff3e0'
                            }
                            return colors.get(val, '')
                        
                        styled_df = actions_df.style.map(
                            highlight_category, 
                            subset=['category']
                        )
                        
                        st.dataframe(styled_df, use_container_width=True)
                        
                        st.markdown("""
                        ### Tracking Progress
                        To see the impact of these actions:
                        1. Track your recommended actions in the Health Tracking page
                        2. Get new lab tests after the suggested timeline
                        3. Return here to see your progress
                        """)
        except Exception as e:
            logger.error(f"Error getting recommendations for test {test.get('name')}: {str(e)}")
            continue

    if not recommendations_found:
        st.info("All your test results are within normal ranges. Keep up the good work!")