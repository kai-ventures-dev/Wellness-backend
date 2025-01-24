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

try:
    # Get lab results from Firestore
    lab_results = db.collection('users').document(st.session_state.user['localId']).collection('labResults').order_by('uploadDate', direction=firestore.Query.DESCENDING).stream()
    
    # Convert lab results to a dictionary
    lab_results_dict = {lab.id: lab.to_dict() for lab in lab_results}

    # Visual Results Section
    if lab_results_dict:
        # Initialize test_data
        test_data = []
        for lab_data in lab_results_dict.values():
            if lab_data.get('testResults'):
                test_data.extend(lab_data['testResults'])

        # Add tabs for different visualization types
        viz_tab1, viz_tab2 = st.tabs(["Visual Results", "Table View"])
        
        with viz_tab1:
            st.subheader("Visual Results")
            if test_data:
                # Add guide before visualization
                with st.expander("How to read the results", expanded=True):
                    st.markdown("""
                    ### Understanding Your Test Results
                    
                    #### Visual Elements:
                    - **Connected Line**: Shows the trend across your test values
                    - **Markers**:
                        - Green: Value is within normal range
                        - Red: Value is outside normal range
                    - **Light Green Areas**: Show the normal range for each test
                    
                    #### Reading the Results:
                    - Each point represents a test value
                    - The light green areas show the normal ranges
                    - Points are connected to show the relationship between different tests
                    - Hover over points to see detailed information
                    
                    > Always consult with your healthcare provider to interpret your test results properly.
                    """)
                
                # Create a single figure for all test results
                fig = go.Figure()
                
                # Sort tests by name for consistent display
                sorted_tests = sorted(test_data, key=lambda x: x.get('name', ''))
                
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
                
        with viz_tab2:
            st.subheader("Detailed Comparison View")
            if test_data:
                # Create a detailed table view
                detailed_data = []
                for test in test_data:
                    detailed_data.append({
                        "Test Name": test.get('name', ''),
                        "Value": f"{test.get('value', '')} {test.get('units', '')}",
                        "Reference Range": test.get('range', ''),
                        "Status": test.get('status', '')
                    })
                
                if detailed_data:
                    df = pd.DataFrame(detailed_data)
                    # Add styling to highlight abnormal results
                    def highlight_abnormal(row):
                        if row['Status'].lower() == 'abnormal':
                            return ['background-color: #ffcdd2']*len(row)
                        return ['background-color: #c8e6c9']*len(row)
                    
                    styled_df = df.style.apply(highlight_abnormal, axis=1)
                    st.dataframe(styled_df, use_container_width=True)
            else:
                st.info("No test results available for comparison.")

        # Lab Results Summary
        st.subheader("Lab Results Summary")
        try:
            # Create a summary table
            summary_data = []
            for lab_id, lab_data in lab_results_dict.items():
                # Check if lab_data is a dictionary and has the required fields
                if isinstance(lab_data, dict):
                    # Handle upload date
                    upload_date = lab_data.get('uploadDate')
                    if upload_date:
                        if isinstance(upload_date, datetime):
                            formatted_date = upload_date.strftime('%Y-%m-%d %H:%M:%S')
                        elif isinstance(upload_date, str):
                            try:
                                formatted_date = datetime.fromisoformat(upload_date).strftime('%Y-%m-%d %H:%M:%S')
                            except ValueError:
                                formatted_date = upload_date
                        else:
                            formatted_date = str(upload_date)
                    else:
                        formatted_date = "N/A"
                    
                    # Count total tests
                    test_results = lab_data.get('testResults', [])
                    if isinstance(test_results, list):
                        num_tests = len(test_results)
                    else:
                        num_tests = 0
                    
                    summary_data.append({
                        "Date": formatted_date,
                        "Tests Performed": num_tests
                    })
            
            if summary_data:
                df = pd.DataFrame(summary_data)
                # Sort by date in descending order
                df['Date'] = pd.to_datetime(df['Date'], errors='coerce')
                df = df.sort_values('Date', ascending=False)
                df['Date'] = df['Date'].dt.strftime('%Y-%m-%d %H:%M:%S')
                st.dataframe(df, use_container_width=True)
            else:
                st.info("No lab results available yet.")
        except Exception as e:
            logger.error(f"Error in lab results summary: {str(e)}")
            st.warning("Unable to display lab results summary at this time.")
    else:
        st.info("No lab results available. Please upload medical documents to view analytics.")

    # Update the Impact Analysis Section
    st.subheader("Health Impact Analysis (AI-Powered)")

    try:
        # Get the current user's ID token
        id_token = st.session_state.user['idToken']
        user_id = st.session_state.user['localId']
        
        # Call the impact analysis endpoint
        response = requests.get(
            f"http://localhost:8080/api/health/impact-analysis/{user_id}",
            headers={'Authorization': f'Bearer {id_token}'}
        )
        
        if response.status_code == 200:
            analysis_data = response.json()
            
            if analysis_data.get("status") == "no_actions":
                st.info(analysis_data.get("message", "No health actions recorded yet."))
                
                # Display getting started recommendations
                st.markdown("### Getting Started")
                for rec in analysis_data.get("recommendations", []):
                    with st.expander(f"🎯 {rec.get('category', 'General')}"):
                        st.markdown(f"""
                        #### How to Begin
                        {rec.get('description', '')}
                        
                        #### Next Steps
                        {rec.get('benefits', '')}
                        
                        #### Timeline
                        {rec.get('timeline', '')}
                        """)
            
            elif analysis_data.get("status") == "no_results":
                st.info(analysis_data.get("message", "No lab results found for analysis."))
            
            elif analysis_data.get("status") == "analysis_error":
                st.warning(analysis_data.get("message", "Analysis is currently unavailable."))
                if st.checkbox("Show error details"):
                    st.error(f"Error: {analysis_data.get('error', 'Unknown error')}")
            
            else:
                # Create tabs for different views
                analysis_tabs = st.tabs(["Summary", "Test Analysis", "Recommendations"])
                
                with analysis_tabs[0]:
                    st.markdown("""
                    ### AI Analysis Summary
                    Our AI has analyzed your lab results and health actions to provide personalized insights.
                    Below are key findings and recommendations for improving your health metrics.
                    """)
                    
                    # Display correlations if available
                    correlations = analysis_data.get("correlations", {})
                    if correlations and isinstance(correlations, dict):
                        st.markdown("#### Key Findings")
                        for action_type, details in correlations.items():
                            if isinstance(details, dict):
                                frequency = details.get('frequency', 0)
                                correlation_text = details.get('correlation', 'No correlation data available')
                                
                                st.markdown(f"""
                                - **{action_type}** (Frequency: {frequency}/week)
                                  {correlation_text}
                                """)
                    elif isinstance(correlations, list):
                        # Handle the old format for backward compatibility
                        st.markdown("#### Key Findings")
                        for correlation in correlations:
                            if isinstance(correlation, dict):
                                action = correlation.get('action_type', 'Unknown Action')
                                strength = correlation.get('strength', 'unknown')
                                direction = correlation.get('direction', 'unknown')
                                test = correlation.get('test_name', 'Unknown Test')
                                
                                st.markdown(f"""
                                - **{action}** shows a {strength.lower()} 
                                {direction.lower()} impact on {test}
                                """)
                
                with analysis_tabs[1]:
                    st.markdown("### Detailed Test Analysis")
                    
                    # Display test analysis
                    test_analysis = analysis_data.get("test_analysis", {})
                    if isinstance(test_analysis, dict):
                        for test_name, analysis in test_analysis.items():
                            if isinstance(analysis, dict):
                                with st.expander(f"📊 {test_name}"):
                                    # Get the analysis text
                                    analysis_text = analysis.get('analysis', 'No analysis available')
                                    status = analysis.get('status', 'No status available')
                                    recommendations = analysis.get('recommendations', 'No recommendations available')
                                    
                                    # Display the analysis in a structured format
                                    st.markdown(f"""
                                    #### Current Status
                                    {status}
                                    
                                    #### Analysis
                                    {analysis_text}
                                    
                                    #### Recommendations
                                    {recommendations}
                                    """)
                                    
                                    # If there are specific metrics, display them
                                    metrics = analysis.get('metrics', {})
                                    if isinstance(metrics, dict) and metrics:
                                        cols = st.columns(len(metrics))
                                        for i, (metric_name, value) in enumerate(metrics.items()):
                                            with cols[i]:
                                                st.metric(
                                                    label=metric_name.replace('_', ' ').title(),
                                                    value=value
                                                )
                
                with analysis_tabs[2]:
                    st.markdown("### Personalized Recommendations")
                    
                    # Display recommendations
                    recommendations = analysis_data.get("recommendations", [])
                    if isinstance(recommendations, list):
                        for rec in recommendations:
                            if isinstance(rec, dict):
                                category = rec.get('category', 'General')
                                with st.expander(f"🎯 {category} Recommendations"):
                                    st.markdown(f"""
                                    #### Actions to Take
                                    {rec.get('description', 'No description available')}
                                    
                                    #### Expected Benefits
                                    {rec.get('benefits', 'No benefits data available')}
                                    
                                    #### Timeline
                                    {rec.get('timeline', 'No timeline available')}
                                    """)
                    
                    # Display improvement timeline
                    timeline = analysis_data.get("timeline", {})
                    if isinstance(timeline, dict) and timeline.get("milestones"):
                        st.markdown("### Expected Timeline for Improvements")
                        milestones = timeline.get("milestones", [])
                        
                        if isinstance(milestones, list) and milestones:
                            dates = []
                            descriptions = []
                            
                            for milestone in milestones:
                                if isinstance(milestone, dict):
                                    dates.append(milestone.get("date", "No date"))
                                    descriptions.append(milestone.get("description", "No description"))
                            
                            if dates and descriptions:
                                df = pd.DataFrame({
                                    "Date": dates,
                                    "Milestone": descriptions
                                })
                                
                                st.dataframe(
                                    df,
                                    column_config={
                                        "Date": "Expected Date",
                                        "Milestone": "Expected Improvement"
                                    },
                                    use_container_width=True
                                )
        else:
            st.error("Failed to fetch AI analysis. Please try again later.")
            
    except Exception as e:
        logger.error(f"Error in impact analysis section: {str(e)}")
        st.error(f"Error analyzing health data: {str(e)}")

    # Improvement Recommendations Section
    st.subheader("Test Improvement Recommendations")
    
    if test_data:
        recommendations_found = False
        for test in test_data:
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
        
        if not recommendations_found:
            st.info("All your test results are within normal ranges. Keep up the good work!")

except Exception as e:
    st.error(f"Error loading analytics: {str(e)}")
    logger.error(f"Error loading analytics: {str(e)}") 