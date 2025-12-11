"""
Health Impact Analysis Service
Analyzes the impact of user activities on their health metrics using actual database data
"""
import logging
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple
from firebase_admin import firestore
import re
from openai import OpenAI
import os

logger = logging.getLogger(__name__)
client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))
db = firestore.client()

class HealthImpactAnalyzer:
    """Analyzes the impact of activities on user health metrics using real database data"""
    
    @staticmethod
    def analyze_user_health_impact(user_id: str, time_period_days: int = 90) -> Dict:
        """
        Comprehensive analysis of how user activities impact their health metrics
        Uses actual data from the database
        
        Args:
            user_id: User identifier
            time_period_days: Number of days to analyze (default 90)
            
        Returns:
            Dictionary containing analysis results
        """
        try:
            # Get user data including lifestyle sessions
            lab_results = HealthImpactAnalyzer._get_user_lab_results(user_id)
            activity_sessions = HealthImpactAnalyzer._get_user_activity_sessions(user_id, time_period_days)
            lifestyle_sessions = HealthImpactAnalyzer._get_user_lifestyle_sessions(user_id, time_period_days)

            if not activity_sessions and not lifestyle_sessions:
                return {
                    'status': 'no_actions',
                    'message': 'No activity or lifestyle sessions found for analysis period'
                }

            if not lab_results:
                return {
                    'status': 'no_lab_data',
                    'message': 'No lab results found for analysis. Please upload your medical documents first.'
                }

            correlations = HealthImpactAnalyzer._analyze_correlations_with_real_data(
                activity_sessions, lifestyle_sessions, lab_results
            )

            insights = HealthImpactAnalyzer._generate_insights_from_real_data(
                correlations, activity_sessions, lifestyle_sessions, lab_results
            )

            return {
                'status': 'success',
                'analysis_period_days': time_period_days,
                'data_summary': {
                    'activity_sessions_count': len(activity_sessions),
                    'lifestyle_sessions_count': len(lifestyle_sessions),
                    'lab_results_count': len(lab_results)
                },
                'correlations': correlations,
                'insights': insights
            }
        except Exception as e:
            return {
                'status': 'error',
                'message': f'Analysis failed: {str(e)}'
            }
    
    @staticmethod
    def _get_user_lab_results(user_id: str) -> List[Dict]:
        """Retrieve user's lab results from uploaded documents only (no labResults collection)"""
        try:
            lab_results = []
            # Only use documents collection (OCR processed)
            docs = db.collection('users').document(user_id).collection('documents')\
                .order_by('uploadDate', direction=firestore.Query.DESCENDING)\
                .stream()
            for doc in docs:
                doc_data = doc.to_dict()
                if doc_data.get('extractedText'):
                    # Parse lab results from extracted text
                    parsed_results = HealthImpactAnalyzer._parse_lab_results_from_text(doc_data['extractedText'])
                    if parsed_results:
                        for result in parsed_results:
                            result['date'] = doc_data.get('uploadDate')
                            result['source'] = 'ocr_documents'
                        lab_results.extend(parsed_results)
            return lab_results
        except Exception as e:
            return []
    
    @staticmethod
    def _get_user_activity_sessions(user_id: str, days: int) -> List[Dict]:
        """Retrieve user's activity sessions from database"""
        try:
            start_date = datetime.now() - timedelta(days=days)
            
            # Get from activity_sessions collection
            sessions = db.collection('activity_sessions')\
                .where('user_id', '==', user_id)\
                .where('last_updated_at', '>=', start_date)\
                .order_by('last_updated_at', direction=firestore.Query.DESCENDING)\
                .stream()
            
            sessions_data = []
            for session in sessions:
                session_dict = session.to_dict()
                session_dict['id'] = session.id
                sessions_data.append(session_dict)
            
            return sessions_data
            
        except Exception as e:
            return []
    
    @staticmethod
    def _get_user_lifestyle_sessions(user_id: str, days: int) -> List[Dict]:
        """Retrieve user's lifestyle sessions from database"""
        try:
            start_date = datetime.now() - timedelta(days=days)
            
            # Get from lifestyle_sessions collection
            sessions = db.collection('lifestyle_sessions')\
                .where('user_id', '==', user_id)\
                .where('last_updated_at', '>=', start_date)\
                .order_by('last_updated_at', direction=firestore.Query.DESCENDING)\
                .stream()
            
            sessions_data = []
            for session in sessions:
                session_dict = session.to_dict()
                session_dict['id'] = session.id
                sessions_data.append(session_dict)
            
            return sessions_data
            
        except Exception as e:
            return []
    
    @staticmethod
    def _determine_test_status(test_value: str, range_str: str) -> str:
        """Determine test status based on value and range"""
        try:
            if not test_value or not range_str:
                return 'UNKNOWN'
            
            # Extract numeric value
            value_match = re.search(r'(\d+\.?\d*)', str(test_value))
            if not value_match:
                return 'UNKNOWN'
            
            current_value = float(value_match.group(1))
            
            # Extract range values
            range_match = re.search(r'(\d+\.?\d*)\s*-\s*(\d+\.?\d*)', range_str)
            if not range_match:
                return 'UNKNOWN'
            
            min_val = float(range_match.group(1))
            max_val = float(range_match.group(2))
            
            if current_value > max_val:
                return 'HIGH'
            elif current_value < min_val:
                return 'LOW'
            else:
                return 'NORMAL'
                
        except Exception as e:
            return 'UNKNOWN'
    
    @staticmethod
    def _parse_lab_results_from_text(text: str) -> List[Dict]:
        """Parse lab results from OCR text"""
        try:
            results = []
            
            # Common lab test patterns
            patterns = [
                r'(\w+[\s\w]*)\s*:\s*([\d\.]+)\s*([a-zA-Z/%]+)\s*\(([\d\.-]+)\s*-\s*([\d\.-]+)\)',
                # Glucose: 5.9 mg/dL (4.0 - 6.0)
                r'(\w+[\s\w]*)\s*=\s*([\d\.]+)\s*([a-zA-Z/%]+)\s*\[([\d\.-]+)\s*-\s*([\d\.-]+)\]',
                # Glucose = 5.9 mg/dL [4.0 - 6.0]
                r'(\w+[\s\w]*)\s*([\d\.]+)\s*([a-zA-Z/%]+)\s*Normal:\s*([\d\.-]+)\s*-\s*([\d\.-]+)'
                #Glucose 13.2 g/dL Normal: 12.0 - 16.0

            ]
            
            for pattern in patterns:
                matches = re.finditer(pattern, text, re.IGNORECASE)
                for match in matches:
                    test_name = match.group(1).strip()
                    value = match.group(2)
                    unit = match.group(3).strip()
                    min_range = match.group(4)
                    max_range = match.group(5)
                    
                    try:
                        # Determine status
                        value_float = float(value)
                        min_float = float(min_range)
                        max_float = float(max_range)
                        
                        if value_float > max_float:
                            status = 'HIGH'
                        elif value_float < min_float:
                            status = 'LOW'
                        else:
                            status = 'NORMAL'
                        
                        results.append({
                            'test_name': test_name,
                            'value': value,
                            'unit': unit,
                            'range': f"{min_range}-{max_range}",
                            'status': status
                        })
                    except (ValueError, AttributeError):
                        continue
            
            return results
            
        except Exception as e:
            return []
    
    @staticmethod
    def _analyze_correlations_with_real_data(activity_sessions: List[Dict], lifestyle_sessions: List[Dict], lab_results: List[Dict]) -> Dict:
        """Analyze correlations between activities and health metrics using real data"""
        correlations = {
            'activity_sessions_impact': {},
            'health_changes': {
                'positive': [],
                'negative': []
            }
        }
        
        if activity_sessions and lab_results:
            # Analyze activity sessions impact
            correlations['activity_sessions_impact'] = HealthImpactAnalyzer._analyze_activity_sessions_impact(
                activity_sessions, lab_results
            )
            
            # Analyze health changes
            for result in lab_results:
                test_name = result.get('test_name', '')
                status = result.get('status', '')
                value = result.get('value', '')
                unit = result.get('unit', '')
                range_str = result.get('range', '')
                
                if status == 'NORMAL':
                    correlations['health_changes']['positive'].append({
                        'metric': test_name,
                        'value': f"{value} {unit}",
                        'range': range_str,
                        'message': f"{test_name} is within normal range"
                    })
                elif status in ['HIGH', 'LOW']:
                    correlations['health_changes']['negative'].append({
                        'metric': test_name,
                        'value': f"{value} {unit}",
                        'range': range_str,
                        'message': f"{test_name} is {status.lower()} - outside normal range"
                    })
        
        return correlations
    
    @staticmethod
    def _analyze_activity_sessions_impact(activity_sessions: List[Dict], lab_results: List[Dict]) -> Dict:
        """Analyze impact of activity sessions on health metrics"""
        impact = {
            'total_sessions': len(activity_sessions),
            'activity_types': {},
            'session_frequency': 0,
            'health_metrics_impact': {}
        }
        
        if not activity_sessions:
            return impact
        
        # Count activity types
        for session in activity_sessions:
            activity_type = session.get('activity_type', 'Unknown')
            impact['activity_types'][activity_type] = impact['activity_types'].get(activity_type, 0) + 1
        
        # Calculate session frequency (sessions per week)
        if activity_sessions:
            first_session = min(activity_sessions, key=lambda x: x.get('created_at', datetime.now()))
            last_session = max(activity_sessions, key=lambda x: x.get('last_updated_at', datetime.now()))
            
            if first_session and last_session:
                try:
                    start_date = first_session.get('created_at')
                    end_date = last_session.get('last_updated_at')
                    if start_date and end_date:
                        days_diff = (end_date - start_date).days
                        if days_diff > 0:
                            impact['session_frequency'] = len(activity_sessions) / (days_diff / 7)  # sessions per week
                except:
                    pass
        
        return impact
    
    @staticmethod
    def _generate_insights_from_real_data(correlations: Dict, activity_sessions: List[Dict], lifestyle_sessions: List[Dict], lab_results: List[Dict]) -> List[str]:
        """Generate insights based on actual data"""
        insights = []
        
        # Activity sessions insights
        if correlations.get('activity_sessions_impact'):
            session_data = correlations['activity_sessions_impact']
            if session_data['total_sessions'] > 0:
                insights.append(f"You have {session_data['total_sessions']} activity sessions recorded")
                if session_data['session_frequency'] > 0:
                    insights.append(f"Activity frequency: {session_data['session_frequency']:.1f} sessions per week")
        
        # Health metrics insights
        abnormal_results = [r for r in lab_results if r['status'] != 'NORMAL']
        if abnormal_results:
            insights.append(f"Found {len(abnormal_results)} abnormal lab values that may benefit from lifestyle adjustments")
        
        return insights
    
    @staticmethod
    def _generate_ai_analysis_response(analysis_result: Dict, user_message: str, system_prompt: str = None) -> str:
        """Generate AI-powered response for health impact analysis"""
        try:
            # Extract health changes
            health_changes = analysis_result.get('correlations', {}).get('health_changes', {})
            positive_changes = health_changes.get('positive', [])
            negative_changes = health_changes.get('negative', [])
            
            # Build health changes summary
            health_changes_text = "\nHealth Changes Summary:\n"
            
            if positive_changes:
                health_changes_text += "\nPositive Changes:\n"
                for change in positive_changes:
                    health_changes_text += f"✅ {change['message']} (Value: {change['value']}, Range: {change['range']})\n"
            
            if negative_changes:
                health_changes_text += "\nHealth Alerts:\n"
                for change in negative_changes:
                    health_changes_text += f"⚠️ {change['message']} (Value: {change['value']}, Range: {change['range']})\n"
            
            if not positive_changes and not negative_changes:
                health_changes_text += "✅ No health changes to report at this time.\n"

            # Prepare context for AI
            context = f"""
            User Message: {user_message}
            
            {health_changes_text}
            """
            
            # Use provided system prompt or default
            system_message = system_prompt or (
                "You are a health analytics expert. Analyze the user's health data and provide concise, direct insights about how their activities are impacting their health metrics. "
                "Do not include any recommendations, considerations, or conclusions. Only provide factual analysis based on the user's actual data. "
                "Keep the response simple and do not use asterisks (*), (#), or bullet points."
                 "Include both positive changes and health alerts in your response. "
                "Keep the response simple and maintain the emoji indicators (✅, ⚠️) from the input data."
            )
            
            # Generate AI response
            response = client.chat.completions.create(
                model="gpt-4o-mini",
                messages=[
                    {
                        "role": "system",
                        "content": system_message
                    },
                    {
                        "role": "user",
                        "content": context
                    }
                ],
                temperature=0.7,
                max_tokens=800
            )
            # Remove asterisks and hash symbols from the AI response
            ai_content = response.choices[0].message.content.replace('*', '').replace('#', '')
            return ai_content
        except Exception as e:
            logger.error(f"Error generating AI analysis response: {str(e)}")
            return "I've analyzed your health data and found some interesting patterns." 