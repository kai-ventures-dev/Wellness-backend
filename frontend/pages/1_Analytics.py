import streamlit as st
import plotly.graph_objects as go
import pandas as pd
from datetime import datetime
import re
import logging
import firebase_admin
from firebase_admin import firestore
import os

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

except Exception as e:
    st.error(f"Error loading analytics: {str(e)}")
    logger.error(f"Error loading analytics: {str(e)}") 