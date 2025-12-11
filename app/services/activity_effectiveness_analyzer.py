"""
Activity Effectiveness Analyzer Service
Analyzes which activities are most effective for a user's specific health profile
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

class ActivityEffectivenessAnalyzer:
    """Analyzes which activities are most effective for a user's health profile"""
    
    # Class variable to store health impacts for reasoning
    _health_impacts_cache = {}
    
    @staticmethod
    def analyze_activity_effectiveness(user_id: str, time_period_days: int = 90) -> Dict:
        """
        Analyze which activities are most effective for the user's health profile
        
        Args:
            user_id: User identifier
            time_period_days: Number of days to analyze (default 90)
            
        Returns:
            Dictionary containing effectiveness analysis results
        """
        try:
            # Clear health impacts cache for fresh analysis
            ActivityEffectivenessAnalyzer._health_impacts_cache = {}
            
            # Get user data
            user_documents = ActivityEffectivenessAnalyzer._get_user_documents(user_id)
            lab_results = ActivityEffectivenessAnalyzer._extract_lab_results_from_documents(user_documents)
            health_conditions = ActivityEffectivenessAnalyzer._identify_health_conditions(lab_results, user_documents)
            activity_sessions = ActivityEffectivenessAnalyzer._get_user_activity_sessions(user_id, time_period_days)
            health_actions = ActivityEffectivenessAnalyzer._get_user_health_actions(user_id, time_period_days)

            if not activity_sessions and not health_actions:
                return {
                    'status': 'no_activities',
                    'message': 'No activity sessions found for analysis period'
                }

            # Check if user has uploaded documents
            if not user_documents:
                return {
                    'status': 'no_health_data',
                    'message': 'No health documents found for analysis. Please upload your medical documents first.'
                }
            
            # Analyze activity effectiveness with enhanced health data
            effectiveness_scores = ActivityEffectivenessAnalyzer._calculate_effectiveness_scores_enhanced(
                activity_sessions, health_actions, lab_results, health_conditions, user_documents
            )

            # Generate dynamic insights based on actual health data
            insights = ActivityEffectivenessAnalyzer._generate_dynamic_insights(
                effectiveness_scores, activity_sessions, lab_results, health_conditions, user_documents
            )

            return {
                'status': 'success',
                'analysis_period_days': time_period_days,
                'data_summary': {
                    'activity_sessions_count': len(activity_sessions),
                    'health_actions_count': len(health_actions),
                    'lab_results_count': len(lab_results),
                    'health_conditions_count': len(health_conditions),
                    'documents_analyzed': len(user_documents)
                },
                'effectiveness_scores': effectiveness_scores,
                'insights': insights,
                'health_conditions': health_conditions,
                'lab_results_summary': ActivityEffectivenessAnalyzer._summarize_lab_results(lab_results)
            }
        except Exception as e:
            logger.error(f"Error in activity effectiveness analysis: {str(e)}")
            return {
                'status': 'error',
                'message': f'Analysis failed: {str(e)}'
            }
    
    @staticmethod
    def track_health_improvements(user_id: str, time_period_days: int = 90) -> Dict:
        """
        Track health improvements over time and provide natural analysis
        This method analyzes whether activities are actually improving health metrics
        
        Args:
            user_id: User identifier
            time_period_days: Number of days to analyze (default 90)
            
        Returns:
            Dictionary containing natural health improvement analysis
        """
        try:
            # Get user data
            user_documents = ActivityEffectivenessAnalyzer._get_user_documents(user_id)
            lab_results = ActivityEffectivenessAnalyzer._extract_lab_results_from_documents(user_documents)
            health_conditions = ActivityEffectivenessAnalyzer._identify_health_conditions(lab_results, user_documents)
            activity_sessions = ActivityEffectivenessAnalyzer._get_user_activity_sessions(user_id, time_period_days)
            health_actions = ActivityEffectivenessAnalyzer._get_user_health_actions(user_id, time_period_days)
            
            if not user_documents:
                return {
                    'status': 'no_health_data',
                    'message': 'No health documents found. Please upload your medical documents first.'
                }
            
            if not activity_sessions and not health_actions:
                return {
                    'status': 'no_activities',
                    'message': 'No activities found for analysis period.'
                }
            
            # Analyze health trends
            health_trends = ActivityEffectivenessAnalyzer._analyze_health_trends(lab_results, user_documents)
            
            # Generate natural analysis
            analysis = ActivityEffectivenessAnalyzer._generate_natural_health_analysis(
                health_trends, activity_sessions, health_actions, health_conditions, lab_results
            )
            
            return {
                'status': 'success',
                'analysis_period_days': time_period_days,
                'health_trends': health_trends,
                'natural_analysis': analysis,
                'health_conditions': health_conditions,
                'data_summary': {
                    'activity_sessions_count': len(activity_sessions),
                    'health_actions_count': len(health_actions),
                    'lab_results_count': len(lab_results),
                    'health_metrics_tracked': len(health_trends)
                }
            }
            
        except Exception as e:
            logger.error(f"Error in health improvement tracking: {str(e)}")
            return {
                'status': 'error',
                'message': f'Analysis failed: {str(e)}'
            }
    
    @staticmethod
    def _get_user_documents(user_id: str) -> List[Dict]:
        """Retrieve all user documents with extracted text"""
        try:
            documents = []
            docs = db.collection('users').document(user_id).collection('documents')\
                .order_by('uploadDate', direction=firestore.Query.DESCENDING)\
                .stream()
            
            for doc in docs:
                doc_data = doc.to_dict()
                if doc_data.get('extractedText'):
                    documents.append({
                        'id': doc.id,
                        'filename': doc_data.get('filename', 'Unknown'),
                        'content': doc_data['extractedText'],
                        'uploadDate': doc_data.get('uploadDate'),
                        'status': doc_data.get('status', 'processed')
                    })
            
            return documents
        except Exception as e:
            logger.error(f"Error getting user documents: {str(e)}")
            return []
    
    @staticmethod
    def _extract_lab_results_from_documents(documents: List[Dict]) -> List[Dict]:
        """Extract lab results from all user documents with enhanced parsing"""
        lab_results = []
        
        for doc in documents:
            content = doc['content']
            filename = doc['filename']
            
            # Enhanced lab result patterns
            patterns = [
                # Standard lab format: Test Name: Value Unit (Range)
                r'(\w+[\s\w]*)\s*:\s*([\d\.]+)\s*([a-zA-Z/%]+)\s*\(([\d\.-]+)\s*-\s*([\d\.-]+)\)',
                # Alternative format: Test Name = Value Unit [Range]
                r'(\w+[\s\w]*)\s*=\s*([\d\.]+)\s*([a-zA-Z/%]+)\s*\[([\d\.-]+)\s*-\s*([\d\.-]+)\]',
                # Medical format: Test Name Value Unit Normal: Range
                r'(\w+[\s\w]*)\s*([\d\.]+)\s*([a-zA-Z/%]+)\s*Normal:\s*([\d\.-]+)\s*-\s*([\d\.-]+)',
                # Simple format: Test Name Value Unit
                r'(\w+[\s\w]*)\s*([\d\.]+)\s*([a-zA-Z/%]+)',
                # Blood pressure format: BP: Systolic/Diastolic
                r'(BP|Blood Pressure)\s*:?\s*(\d+)\s*/\s*(\d+)',
                # Heart rate format: HR: Value
                r'(HR|Heart Rate)\s*:?\s*(\d+)',
                # Weight format: Weight: Value kg/lbs
                r'(Weight|BMI)\s*:?\s*([\d\.]+)\s*(kg|lbs|kg/m²)'
            ]
            
            for pattern in patterns:
                matches = re.finditer(pattern, content, re.IGNORECASE)
                for match in matches:
                    try:
                        # Extract test name and validate it's not just a number
                        test_name = match.group(1).strip()
                        
                        # Skip if test name is just a number (like "1", "198", etc.)
                        if test_name.isdigit() or (len(test_name) <= 3 and test_name.replace('.', '').isdigit()):
                            continue
                        
                        # Skip if test name is too short or doesn't contain letters
                        if len(test_name) < 2 or not any(c.isalpha() for c in test_name):
                            continue
                        
                        if 'BP' in pattern or 'Blood Pressure' in pattern:
                            # Handle blood pressure specially
                            systolic = float(match.group(2))
                            diastolic = float(match.group(3))
                            
                            # Determine BP status
                            if systolic >= 140 or diastolic >= 90:
                                status = 'HIGH'
                            elif systolic < 90 or diastolic < 60:
                                status = 'LOW'
                            else:
                                status = 'NORMAL'
                            
                            lab_results.append({
                                'test_name': 'Blood Pressure',
                                'value': f"{systolic}/{diastolic}",
                                'unit': 'mmHg',
                                'range': '90-140/60-90',
                                'status': status,
                                'source': filename,
                                'systolic': systolic,
                                'diastolic': diastolic
                            })
                            
                        elif 'HR' in pattern or 'Heart Rate' in pattern:
                            # Handle heart rate
                            hr_value = float(match.group(2))
                            
                            if hr_value > 100:
                                status = 'HIGH'
                            elif hr_value < 60:
                                status = 'LOW'
                            else:
                                status = 'NORMAL'
                            
                            lab_results.append({
                                'test_name': 'Heart Rate',
                                'value': str(hr_value),
                                'unit': 'bpm',
                                'range': '60-100',
                                'status': status,
                                'source': filename
                            })
                            
                        elif 'Weight' in pattern or 'BMI' in pattern:
                            # Handle weight/BMI
                            weight_value = float(match.group(2))
                            unit = match.group(3)
                            
                            if 'BMI' in test_name:
                                if weight_value >= 30:
                                    status = 'HIGH'
                                elif weight_value < 18.5:
                                    status = 'LOW'
                                else:
                                    status = 'NORMAL'
                                range_str = '18.5-29.9'
                            else:
                                # Weight - simplified logic
                                status = 'NORMAL'  # Would need height for proper BMI calculation
                                range_str = 'Varies'
                            
                            lab_results.append({
                                'test_name': test_name,
                                'value': str(weight_value),
                                'unit': unit,
                                'range': range_str,
                                'status': status,
                                'source': filename
                            })
                            
                        else:
                            # Standard lab result format
                            value = match.group(2)
                            unit = match.group(3).strip()
                            
                            # Try to get range if available
                            min_range = match.group(4) if len(match.groups()) >= 4 else None
                            max_range = match.group(5) if len(match.groups()) >= 5 else None
                            
                            if min_range and max_range:
                                try:
                                    value_float = float(value)
                                    min_float = float(min_range)
                                    max_float = float(max_range)
                                    
                                    if value_float > max_float:
                                        status = 'HIGH'
                                    elif value_float < min_float:
                                        status = 'LOW'
                                    else:
                                        status = 'NORMAL'
                                    
                                    range_str = f"{min_range}-{max_range}"
                                except (ValueError, AttributeError):
                                    status = 'UNKNOWN'
                                    range_str = f"{min_range}-{max_range}"
                            else:
                                status = 'UNKNOWN'
                                range_str = 'Unknown'
                            
                            lab_results.append({
                                'test_name': test_name,
                                'value': value,
                                'unit': unit,
                                'range': range_str,
                                'status': status,
                                'source': filename
                            })
                            
                    except (ValueError, AttributeError, IndexError) as e:
                        logger.debug(f"Error parsing lab result: {str(e)}")
                        continue
        
        return lab_results
    
    @staticmethod
    def _identify_health_conditions(lab_results: List[Dict], documents: List[Dict]) -> List[Dict]:
        """Identify health conditions from lab results and document content"""
        conditions = []
        
        # Extract conditions from lab results
        for result in lab_results:
            test_name = result.get('test_name', '').lower()
            status = result.get('status', 'NORMAL')
            value = result.get('value', '')
            
            if status != 'NORMAL':
                condition = ActivityEffectivenessAnalyzer._map_lab_result_to_condition(
                    test_name, status, value, result
                )
                if condition:
                    conditions.append(condition)
        
        # Extract conditions from document content using pattern matching
        for doc in documents:
            doc_conditions = ActivityEffectivenessAnalyzer._extract_conditions_from_text(doc['content'])
            conditions.extend(doc_conditions)
        
        # Remove duplicates and return
        unique_conditions = []
        seen_conditions = set()
        
        for condition in conditions:
            condition_key = f"{condition['condition']}_{condition['severity']}"
            if condition_key not in seen_conditions:
                seen_conditions.add(condition_key)
                unique_conditions.append(condition)
        
        return unique_conditions
    
    @staticmethod
    def _map_lab_result_to_condition(test_name: str, status: str, value: str, result: Dict) -> Optional[Dict]:
        """Map lab result to specific health condition"""
        condition_mapping = {
            'glucose': {
                'HIGH': {'condition': 'Diabetes', 'severity': 'moderate', 'description': 'Elevated blood sugar levels'},
                'LOW': {'condition': 'Hypoglycemia', 'severity': 'mild', 'description': 'Low blood sugar levels'}
            },
            'blood pressure': {
                'HIGH': {'condition': 'Hypertension', 'severity': 'moderate', 'description': 'High blood pressure'},
                'LOW': {'condition': 'Hypotension', 'severity': 'mild', 'description': 'Low blood pressure'}
            },
            'cholesterol': {
                'HIGH': {'condition': 'Hypercholesterolemia', 'severity': 'moderate', 'description': 'High cholesterol levels'}
            },
            'triglycerides': {
                'HIGH': {'condition': 'Hypertriglyceridemia', 'severity': 'moderate', 'description': 'High triglyceride levels'}
            },
            'hemoglobin': {
                'LOW': {'condition': 'Anemia', 'severity': 'moderate', 'description': 'Low hemoglobin levels'}
            },
            'iron': {
                'LOW': {'condition': 'Iron Deficiency', 'severity': 'moderate', 'description': 'Low iron levels'}
            },
            'vitamin d': {
                'LOW': {'condition': 'Vitamin D Deficiency', 'severity': 'mild', 'description': 'Low vitamin D levels'}
            },
            'thyroid': {
                'HIGH': {'condition': 'Hyperthyroidism', 'severity': 'moderate', 'description': 'Overactive thyroid'},
                'LOW': {'condition': 'Hypothyroidism', 'severity': 'moderate', 'description': 'Underactive thyroid'}
            },
            'creatinine': {
                'HIGH': {'condition': 'Kidney Issues', 'severity': 'moderate', 'description': 'Elevated creatinine levels'}
            },
            'alt': {
                'HIGH': {'condition': 'Liver Issues', 'severity': 'moderate', 'description': 'Elevated liver enzymes'}
            },
            'ast': {
                'HIGH': {'condition': 'Liver Issues', 'severity': 'moderate', 'description': 'Elevated liver enzymes'}
            }
        }
        
        # Check for matches in test name
        for key, conditions in condition_mapping.items():
            if key in test_name:
                if status in conditions:
                    condition_info = conditions[status]
                    return {
                        'condition': condition_info['condition'],
                        'severity': condition_info['severity'],
                        'description': condition_info['description'],
                        'source': 'lab_result',
                        'test_name': result.get('test_name'),
                        'value': value,
                        'status': status
                    }
        
        return None
    
    @staticmethod
    def _extract_conditions_from_text(text: str) -> List[Dict]:
        """Extract health conditions from document text using pattern matching"""
        conditions = []
        
        # Common health condition patterns
        condition_patterns = [
            (r'diabetes|diabetic', 'Diabetes', 'moderate'),
            (r'hypertension|high blood pressure|htn', 'Hypertension', 'moderate'),
            (r'heart disease|cardiovascular disease|cvd', 'Heart Disease', 'severe'),
            (r'asthma', 'Asthma', 'moderate'),
            (r'arthritis', 'Arthritis', 'moderate'),
            (r'obesity|overweight', 'Obesity', 'moderate'),
            (r'anxiety|anxious', 'Anxiety', 'mild'),
            (r'depression|depressive', 'Depression', 'moderate'),
            (r'insomnia|sleep problems', 'Sleep Issues', 'mild'),
            (r'back pain|back problems', 'Back Pain', 'moderate'),
            (r'joint pain|joint problems', 'Joint Pain', 'moderate'),
            (r'allergies|allergic', 'Allergies', 'mild'),
            (r'migraine|headaches', 'Migraines', 'moderate'),
            (r'thyroid|hypothyroid|hyperthyroid', 'Thyroid Issues', 'moderate'),
            (r'kidney|renal', 'Kidney Issues', 'moderate'),
            (r'liver|hepatic', 'Liver Issues', 'moderate')
        ]
        
        for pattern, condition, severity in condition_patterns:
            if re.search(pattern, text, re.IGNORECASE):
                conditions.append({
                    'condition': condition,
                    'severity': severity,
                    'description': f'Detected {condition.lower()} in medical documents',
                    'source': 'document_text'
                })
        
        return conditions
    
    @staticmethod
    def _get_user_activity_sessions(user_id: str, days: int) -> List[Dict]:
        """Retrieve user's activity sessions from database"""
        try:
            start_date = datetime.now() - timedelta(days=days)
            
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
            logger.error(f"Error retrieving activity sessions for {user_id}: {str(e)}")
            return []
    
    @staticmethod
    def _get_user_health_actions(user_id: str, days: int) -> List[Dict]:
        """Get user's health actions from the last N days"""
        try:
            start_date = datetime.now() - timedelta(days=days)
            
            actions = db.collection('users').document(user_id).collection('health_actions')\
                .where('timestamp', '>=', start_date)\
                .order_by('timestamp', direction=firestore.Query.DESCENDING)\
                .stream()
            
            return [action.to_dict() for action in actions]
        except Exception as e:
            logger.error(f"Error retrieving health actions for {user_id}: {str(e)}")
            return []
    
    @staticmethod
    def _parse_lab_results_from_text(text: str) -> List[Dict]:
        """Parse lab results from OCR text"""
        try:
            results = []
            
            # Common lab test patterns
            patterns = [
                r'(\w+[\s\w]*)\s*:\s*([\d\.]+)\s*([a-zA-Z/%]+)\s*\(([\d\.-]+)\s*-\s*([\d\.-]+)\)',
                r'(\w+[\s\w]*)\s*=\s*([\d\.]+)\s*([a-zA-Z/%]+)\s*\[([\d\.-]+)\s*-\s*([\d\.-]+)\]',
                r'(\w+[\s\w]*)\s*([\d\.]+)\s*([a-zA-Z/%]+)\s*Normal:\s*([\d\.-]+)\s*-\s*([\d\.-]+)'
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
            logger.error(f"Error parsing lab results from text: {str(e)}")
            return []
    
    @staticmethod
    def _calculate_effectiveness_scores_enhanced(activity_sessions: List[Dict], health_actions: List[Dict], 
                                               lab_results: List[Dict], health_conditions: List[Dict], 
                                               documents: List[Dict]) -> Dict:
        """Calculate effectiveness scores with enhanced health data analysis"""
        effectiveness_scores = {}
        
        # Get all unique activities
        all_activities = set()
        
        # From activity sessions
        for session in activity_sessions:
            activity_type = session.get('activity_type', 'Unknown')
            all_activities.add(activity_type)
        
        # From health actions
        for action in health_actions:
            action_type = action.get('action_type', 'Unknown')
            all_activities.add(action_type)
        
        # Calculate effectiveness for each activity with enhanced health data
        for activity in all_activities:
            score = ActivityEffectivenessAnalyzer._calculate_activity_effectiveness_enhanced(
                activity, activity_sessions, health_actions, lab_results, health_conditions, documents
            )
            effectiveness_scores[activity] = score
        
        # Sort by effectiveness score (highest first)
        sorted_scores = dict(sorted(effectiveness_scores.items(), key=lambda x: x[1]['score'], reverse=True))
        
        return sorted_scores
    
    @staticmethod
    def _calculate_activity_effectiveness_enhanced(activity_name: str, activity_sessions: List[Dict], 
                                                 health_actions: List[Dict], lab_results: List[Dict],
                                                 health_conditions: List[Dict], documents: List[Dict]) -> Dict:
        """Calculate enhanced effectiveness score for a specific activity"""
        
        # Base score starts at 50 (neutral)
        base_score = 50
        
        # Get activity data
        activity_data = [s for s in activity_sessions if s.get('activity_type') == activity_name]
        health_action_data = [a for a in health_actions if a.get('action_type') == activity_name]
        
        # Calculate frequency score (0-20 points)
        frequency_score = 0
        total_activities = len(activity_data) + len(health_action_data)
        if total_activities > 0:
            frequency_score = min(20, total_activities * 2)  # 2 points per activity, max 20
        
        # Calculate enhanced health impact score (0-35 points)
        health_impact_score = ActivityEffectivenessAnalyzer._calculate_health_impact_score_enhanced(
            activity_name, lab_results, health_conditions, documents
        )
        
        # Calculate consistency score (0-20 points)
        consistency_score = ActivityEffectivenessAnalyzer._calculate_consistency_score(activity_data)
        
        # Calculate intensity/duration score (0-25 points)
        intensity_score = ActivityEffectivenessAnalyzer._calculate_intensity_score(activity_data)
        
        # Calculate final score - ensure all values are numeric
        base_score = float(base_score)
        frequency_score = float(frequency_score)
        health_impact_score = float(health_impact_score)
        consistency_score = float(consistency_score)
        intensity_score = float(intensity_score)
        
        final_score = base_score + frequency_score + health_impact_score + consistency_score + intensity_score
        
        # Ensure score is between 0 and 100
        final_score = max(0, min(100, final_score))
        
        # Generate dynamic reasoning based on actual health data
        reasoning = ActivityEffectivenessAnalyzer._generate_dynamic_reasoning(
            activity_name, final_score, frequency_score, health_impact_score, 
            consistency_score, intensity_score, lab_results, health_conditions
        )
        
        return {
            'score': round(final_score, 1),
            'frequency_score': frequency_score,
            'health_impact_score': health_impact_score,
            'consistency_score': consistency_score,
            'intensity_score': intensity_score,
            'reasoning': reasoning,
            'activity_count': total_activities,
            'health_conditions_addressed': ActivityEffectivenessAnalyzer._get_addressed_conditions(
                activity_name, health_conditions
            )
        }
    
    @staticmethod
    def _generate_activity_reasoning_enhanced(activity_name: str, final_score: float, frequency_score: float, 
                                          consistency_score: float, intensity_score: float, health_impact_score: float) -> str:
        """Generate reasoning for activity effectiveness with enhanced health data"""
        
        # Get activity-specific benefits
        activity_benefits = ActivityEffectivenessAnalyzer._get_activity_benefits(activity_name)
        
        # Build personalized reasoning
        reasoning_parts = []
        
        # Activity-specific health benefits
        if activity_benefits:
            reasoning_parts.append(f"it provides {activity_benefits}")
        
        # Frequency analysis
        if frequency_score > 20:
            reasoning_parts.append("you already engage in this activity regularly")
        elif frequency_score > 10:
            reasoning_parts.append("you do this activity occasionally, which is a good start")
        else:
            reasoning_parts.append("this activity would be beneficial to add to your routine")
        
        # Consistency analysis
        if consistency_score > 15:
            reasoning_parts.append("you maintain good consistency with this activity")
        elif consistency_score > 10:
            reasoning_parts.append("you show moderate consistency, which can be improved")
        else:
            reasoning_parts.append("increasing consistency would maximize its benefits")
        
        # Intensity analysis
        if intensity_score > 20:
            reasoning_parts.append("you perform this activity with good intensity and duration")
        elif intensity_score > 10:
            reasoning_parts.append("you perform this activity with moderate intensity")
        else:
            reasoning_parts.append("increasing intensity or duration would enhance its effectiveness")
        
        # Health impact reasoning
        if health_impact_score > 20:
            reasoning_parts.append("it directly addresses your specific health concerns")
        elif health_impact_score > 10:
            reasoning_parts.append("it can help with some of your health metrics")
        else:
            reasoning_parts.append("it provides general health benefits")
        
        # Overall effectiveness
        if final_score >= 80:
            effectiveness = "highly effective"
        elif final_score >= 60:
            effectiveness = "effective"
        elif final_score >= 40:
            effectiveness = "moderately effective"
        else:
            effectiveness = "less effective"
        
        reasoning = f"{activity_name.title()} is {effectiveness} for your health because {', '.join(reasoning_parts)}."
        
        return reasoning
    
    @staticmethod
    def _get_activity_benefits(activity_name: str) -> str:
        """Get activity-specific health benefits"""
        activity_benefits = {
            'walking': 'excellent cardiovascular benefits and is accessible to everyone',
            'running': 'superior cardiovascular fitness and calorie burning',
            'cycling': 'great cardiovascular workout with low joint impact',
            'swimming': 'full-body workout that\'s gentle on joints',
            'yoga': 'flexibility, stress reduction, and mind-body connection',
            'weightlifting': 'muscle strength, bone density, and metabolic benefits',
            'tennis': 'cardiovascular fitness, coordination, and social interaction',
            'soccer': 'cardiovascular endurance, agility, and team coordination',
            'hiking': 'cardiovascular fitness with nature exposure and stress relief',
            'dancing': 'cardiovascular fitness, coordination, and mood enhancement',
            'meditation': 'stress reduction, mental clarity, and emotional balance',
            'pilates': 'core strength, flexibility, and posture improvement',
            'boxing': 'cardiovascular fitness, strength, and stress relief',
            'basketball': 'cardiovascular fitness, coordination, and social interaction',
            'volleyball': 'cardiovascular fitness, coordination, and team building',
            'golf': 'moderate cardiovascular activity with focus and precision',
            'rowing': 'full-body cardiovascular workout with low impact',
            'elliptical': 'cardiovascular fitness with low joint stress',
            'stair_climbing': 'cardiovascular fitness and leg strength',
            'jump_rope': 'excellent cardiovascular workout and coordination',
            'strength_training': 'muscle building, bone health, and metabolic boost',
            'cardio': 'cardiovascular health and calorie burning',
            'exercise': 'overall fitness and health improvement',
            'workout': 'comprehensive fitness benefits',
            'training': 'sport-specific fitness and skill development'
        }
        
        return activity_benefits.get(activity_name.lower(), 'general health and fitness benefits')
    
    @staticmethod
    def _get_user_health_conditions(lab_results: List[Dict]) -> List[str]:
        """Extract health conditions from lab results"""
        conditions = []
        
        for result in lab_results:
            test_name = result.get('test_name', '').lower()
            status = result.get('status', 'NORMAL')
            
            if status != 'NORMAL':
                if 'glucose' in test_name or 'sugar' in test_name:
                    if status == 'HIGH':
                        conditions.append('high blood sugar')
                    elif status == 'LOW':
                        conditions.append('low blood sugar')
                elif 'cholesterol' in test_name:
                    if status == 'HIGH':
                        conditions.append('high cholesterol')
                elif 'blood pressure' in test_name or 'bp' in test_name:
                    if status == 'HIGH':
                        conditions.append('high blood pressure')
                    elif status == 'LOW':
                        conditions.append('low blood pressure')
                elif 'weight' in test_name or 'bmi' in test_name:
                    if status == 'HIGH':
                        conditions.append('weight management')
                elif 'thyroid' in test_name:
                    if status == 'HIGH':
                        conditions.append('hyperthyroidism')
                    elif status == 'LOW':
                        conditions.append('hypothyroidism')
                elif 'iron' in test_name:
                    if status == 'LOW':
                        conditions.append('iron deficiency')
                elif 'vitamin' in test_name:
                    if status == 'LOW':
                        conditions.append('vitamin deficiency')
        
        return list(set(conditions))  # Remove duplicates
    
    @staticmethod
    def _get_relevant_health_conditions(activity_name: str, health_conditions: List[str]) -> List[str]:
        """Get health conditions that are relevant to a specific activity"""
        activity_condition_mapping = {
            'walking': ['high blood sugar', 'high blood pressure', 'weight management', 'high cholesterol'],
            'running': ['high blood sugar', 'high blood pressure', 'weight management', 'high cholesterol'],
            'cycling': ['high blood sugar', 'high blood pressure', 'weight management', 'high cholesterol'],
            'swimming': ['high blood pressure', 'weight management', 'joint problems'],
            'yoga': ['high blood pressure', 'stress', 'flexibility issues'],
            'weightlifting': ['weight management', 'bone density', 'muscle weakness'],
            'tennis': ['high blood sugar', 'high blood pressure', 'weight management'],
            'soccer': ['high blood sugar', 'high blood pressure', 'weight management'],
            'hiking': ['high blood pressure', 'weight management', 'stress'],
            'dancing': ['high blood sugar', 'high blood pressure', 'weight management'],
            'meditation': ['high blood pressure', 'stress', 'anxiety'],
            'pilates': ['back problems', 'posture issues', 'core weakness'],
            'boxing': ['high blood pressure', 'stress', 'weight management'],
            'basketball': ['high blood sugar', 'high blood pressure', 'weight management'],
            'volleyball': ['high blood sugar', 'high blood pressure', 'weight management'],
            'golf': ['high blood pressure', 'stress', 'weight management'],
            'rowing': ['high blood pressure', 'weight management', 'back problems'],
            'elliptical': ['high blood pressure', 'weight management', 'joint problems'],
            'stair_climbing': ['high blood pressure', 'weight management', 'leg strength'],
            'jump_rope': ['high blood sugar', 'high blood pressure', 'weight management'],
            'strength_training': ['weight management', 'bone density', 'muscle weakness'],
            'cardio': ['high blood sugar', 'high blood pressure', 'weight management', 'high cholesterol'],
            'exercise': ['high blood sugar', 'high blood pressure', 'weight management'],
            'workout': ['high blood sugar', 'high blood pressure', 'weight management'],
            'training': ['high blood sugar', 'high blood pressure', 'weight management']
        }
        
        relevant_conditions = activity_condition_mapping.get(activity_name.lower(), [])
        return [condition for condition in health_conditions if condition in relevant_conditions]
    
    @staticmethod
    def _calculate_health_impact_score_enhanced(activity_name: str, lab_results: List[Dict], health_conditions: List[Dict], documents: List[Dict]) -> float:
        """Calculate health impact score based on lab results and documents"""
        score = 0
        
        # Define comprehensive activity-health metric relationships with impact weights
        activity_health_relationships = {
            'walking': {
                'glucose': {'weight': 15, 'impact': 'lowers blood sugar'},
                'blood pressure': {'weight': 12, 'impact': 'reduces blood pressure'},
                'weight': {'weight': 10, 'impact': 'aids weight management'},
                'cholesterol': {'weight': 8, 'impact': 'improves cholesterol levels'},
                'stress': {'weight': 6, 'impact': 'reduces stress'}
            },
            'running': {
                'glucose': {'weight': 18, 'impact': 'significantly lowers blood sugar'},
                'blood pressure': {'weight': 15, 'impact': 'reduces blood pressure'},
                'weight': {'weight': 12, 'impact': 'excellent for weight management'},
                'cholesterol': {'weight': 10, 'impact': 'improves cholesterol levels'},
                'cardiovascular': {'weight': 8, 'impact': 'strengthens heart'}
            },
            'cycling': {
                'glucose': {'weight': 16, 'impact': 'lowers blood sugar'},
                'blood pressure': {'weight': 14, 'impact': 'reduces blood pressure'},
                'weight': {'weight': 11, 'impact': 'aids weight management'},
                'cholesterol': {'weight': 9, 'impact': 'improves cholesterol levels'},
                'joints': {'weight': 7, 'impact': 'low impact on joints'}
            },
            'swimming': {
                'blood pressure': {'weight': 15, 'impact': 'reduces blood pressure'},
                'weight': {'weight': 12, 'impact': 'aids weight management'},
                'joints': {'weight': 10, 'impact': 'excellent for joint health'},
                'cardiovascular': {'weight': 8, 'impact': 'strengthens heart'},
                'stress': {'weight': 6, 'impact': 'reduces stress'}
            },
            'yoga': {
                'blood pressure': {'weight': 16, 'impact': 'reduces blood pressure'},
                'stress': {'weight': 14, 'impact': 'significantly reduces stress'},
                'flexibility': {'weight': 10, 'impact': 'improves flexibility'},
                'balance': {'weight': 8, 'impact': 'improves balance'},
                'mindfulness': {'weight': 6, 'impact': 'enhances mental clarity'}
            },
            'weightlifting': {
                'weight': {'weight': 15, 'impact': 'builds muscle and burns fat'},
                'bone density': {'weight': 12, 'impact': 'strengthens bones'},
                'metabolism': {'weight': 10, 'impact': 'boosts metabolism'},
                'glucose': {'weight': 8, 'impact': 'improves insulin sensitivity'},
                'strength': {'weight': 6, 'impact': 'increases strength'}
            },
            'tennis': {
                'glucose': {'weight': 14, 'impact': 'lowers blood sugar'},
                'blood pressure': {'weight': 12, 'impact': 'reduces blood pressure'},
                'weight': {'weight': 10, 'impact': 'aids weight management'},
                'coordination': {'weight': 8, 'impact': 'improves coordination'},
                'social': {'weight': 6, 'impact': 'provides social interaction'}
            },
            'soccer': {
                'glucose': {'weight': 16, 'impact': 'lowers blood sugar'},
                'blood pressure': {'weight': 14, 'impact': 'reduces blood pressure'},
                'weight': {'weight': 12, 'impact': 'excellent for weight management'},
                'endurance': {'weight': 10, 'impact': 'builds endurance'},
                'teamwork': {'weight': 6, 'impact': 'promotes teamwork'}
            },
            'hiking': {
                'blood pressure': {'weight': 14, 'impact': 'reduces blood pressure'},
                'weight': {'weight': 11, 'impact': 'aids weight management'},
                'stress': {'weight': 10, 'impact': 'reduces stress'},
                'cardiovascular': {'weight': 8, 'impact': 'strengthens heart'},
                'nature': {'weight': 6, 'impact': 'provides nature exposure'}
            },
            'meditation': {
                'stress': {'weight': 18, 'impact': 'significantly reduces stress'},
                'blood pressure': {'weight': 14, 'impact': 'reduces blood pressure'},
                'sleep': {'weight': 10, 'impact': 'improves sleep quality'},
                'anxiety': {'weight': 8, 'impact': 'reduces anxiety'},
                'focus': {'weight': 6, 'impact': 'improves focus'}
            },
            'dancing': {
                'glucose': {'weight': 14, 'impact': 'lowers blood sugar'},
                'blood pressure': {'weight': 12, 'impact': 'reduces blood pressure'},
                'weight': {'weight': 10, 'impact': 'aids weight management'},
                'mood': {'weight': 8, 'impact': 'improves mood'},
                'coordination': {'weight': 6, 'impact': 'improves coordination'}
            }
        }
        
        # Get relevant health metrics for this activity
        relevant_metrics = activity_health_relationships.get(activity_name.lower(), {})
        
        # Calculate score based on user's actual health conditions
        total_score = 0
        health_impacts = []
        
        for result in lab_results:
            test_name = result.get('test_name', '').lower()
            status = result.get('status', 'NORMAL')
            value = result.get('value', '')
            
            # Check if this test is relevant to the activity
            for metric, details in relevant_metrics.items():
                if metric in test_name and status != 'NORMAL':
                    # Calculate impact based on severity
                    base_weight = details['weight']
                    impact_description = details['impact']
                    
                    # Adjust weight based on severity
                    severity_multiplier = 1.0
                    if status == 'HIGH':
                        try:
                            # Try to parse the value to determine severity
                            if value and isinstance(value, str):
                                import re
                                value_match = re.search(r'(\d+\.?\d*)', value)
                                if value_match:
                                    numeric_value = float(value_match.group(1))
                                    # Higher values get higher multipliers
                                    if 'glucose' in test_name and numeric_value > 200:
                                        severity_multiplier = 1.5
                                    elif 'blood pressure' in test_name and numeric_value > 140:
                                        severity_multiplier = 1.4
                                    elif 'cholesterol' in test_name and numeric_value > 240:
                                        severity_multiplier = 1.3
                        except:
                            severity_multiplier = 1.2
                    elif status == 'LOW':
                        severity_multiplier = 0.8
                    
                    # Calculate final score for this metric
                    metric_score = base_weight * severity_multiplier
                    total_score += metric_score
                    
                    # Add impact description
                    health_impacts.append(f"{impact_description} (your {test_name} is {status.lower()})")
        
        # Cap the total score at 40 points
        final_score = min(40, total_score)
        
        # Store health impacts for reasoning
        if health_impacts:
            # Store impacts per activity
            if not hasattr(ActivityEffectivenessAnalyzer, '_health_impacts_cache'):
                ActivityEffectivenessAnalyzer._health_impacts_cache = {}
            ActivityEffectivenessAnalyzer._health_impacts_cache[activity_name.lower()] = health_impacts
        
        return final_score
    
    @staticmethod
    def _calculate_consistency_score(activity_data: List[Dict]) -> float:
        """Calculate consistency score based on activity frequency"""
        if not activity_data:
            return 0
        
        # Calculate average days between activities
        dates = []
        for activity in activity_data:
            if activity.get('created_at'):
                dates.append(activity['created_at'])
            elif activity.get('last_updated_at'):
                dates.append(activity['last_updated_at'])
        
        if len(dates) < 2:
            return 10  # Bonus for having at least one activity
        
        # Sort dates and calculate intervals
        try:
            dates.sort()
            intervals = []
            for i in range(1, len(dates)):
                try:
                    interval = (dates[i] - dates[i-1]).days
                    intervals.append(interval)
                except (TypeError, AttributeError):
                    continue
            
            # Calculate average interval
            if intervals:
                avg_interval = sum(intervals) / len(intervals)
            else:
                return 5  # Default score if we can't calculate intervals
        except Exception:
            return 5  # Default score if date processing fails
        
        # Score based on consistency (shorter intervals = higher score)
        if avg_interval <= 3:  # Daily or every few days
            return 20
        elif avg_interval <= 7:  # Weekly
            return 15
        elif avg_interval <= 14:  # Bi-weekly
            return 10
        else:
            return 5
    
    @staticmethod
    def _calculate_intensity_score(activity_data: List[Dict]) -> float:
        """Calculate intensity/duration score"""
        if not activity_data:
            return 0
        
        total_duration = 0
        intensity_count = 0
        
        for activity in activity_data:
            duration = activity.get('duration', 0)
            intensity = activity.get('intensity', 'moderate')
            
            # Convert duration to float if it's a string or number
            try:
                if duration:
                    if isinstance(duration, str):
                        # Try to extract numeric value from string (e.g., "30 minutes" -> 30)
                        import re
                        duration_match = re.search(r'(\d+)', str(duration))
                        if duration_match:
                            duration = float(duration_match.group(1))
                        else:
                            duration = 0
                    else:
                        duration = float(duration)
                    total_duration += duration
            except (ValueError, TypeError):
                duration = 0
            
            # Score intensity levels
            if intensity == 'high':
                intensity_count += 3
            elif intensity == 'moderate':
                intensity_count += 2
            elif intensity == 'low':
                intensity_count += 1
        
        # Calculate average duration
        avg_duration = total_duration / len(activity_data) if activity_data else 0
        
        # Score based on duration and intensity
        duration_score = min(15, avg_duration / 2)  # 2 minutes = 1 point, max 15
        intensity_score = min(15, intensity_count * 2)  # 2 points per intensity level, max 15
        
        return duration_score + intensity_score
    
    @staticmethod
    def _generate_activity_reasoning(activity_name: str, final_score: float, frequency_score: float, 
                                   health_impact_score: float, consistency_score: float, 
                                   intensity_score: float, lab_results: List[Dict]) -> str:
        """Generate reasoning for activity effectiveness with health data"""
        
        # Get activity-specific benefits
        activity_benefits = ActivityEffectivenessAnalyzer._get_activity_benefits(activity_name)
        
        # Get specific health conditions from lab results
        health_conditions = ActivityEffectivenessAnalyzer._get_user_health_conditions(lab_results)
        
        reasoning_parts = []
        
        # Activity-specific health benefits
        if activity_benefits:
            reasoning_parts.append(f"it provides {activity_benefits}")
        
        # Health condition-specific reasoning
        if health_conditions:
            relevant_conditions = ActivityEffectivenessAnalyzer._get_relevant_health_conditions(activity_name, health_conditions)
            if relevant_conditions:
                reasoning_parts.append(f"it specifically helps with {', '.join(relevant_conditions)}")
        
        # Health impact reasoning with specific details
        if health_impact_score > 20:
            # Get specific health impacts for this activity
            activity_impacts = ActivityEffectivenessAnalyzer._health_impacts_cache.get(activity_name.lower(), [])
            if activity_impacts:
                reasoning_parts.append(f"it directly addresses your health concerns: {', '.join(activity_impacts[:2])}")
            else:
                reasoning_parts.append("it directly addresses your specific health concerns")
        elif health_impact_score > 10:
            reasoning_parts.append("it can help with some of your health metrics")
        else:
            reasoning_parts.append("it provides general health benefits")
        
        # Frequency analysis
        if frequency_score > 15:
            reasoning_parts.append("you already engage in this activity regularly")
        elif frequency_score > 10:
            reasoning_parts.append("you do this activity occasionally, which is a good start")
        else:
            reasoning_parts.append("this activity would be beneficial to add to your routine")
        
        # Consistency analysis
        if consistency_score > 15:
            reasoning_parts.append("you maintain good consistency with this activity")
        elif consistency_score > 10:
            reasoning_parts.append("you show moderate consistency, which can be improved")
        else:
            reasoning_parts.append("increasing consistency would maximize its benefits")
        
        # Intensity analysis
        if intensity_score > 20:
            reasoning_parts.append("you perform this activity with good intensity and duration")
        elif intensity_score > 10:
            reasoning_parts.append("you perform this activity with moderate intensity")
        else:
            reasoning_parts.append("increasing intensity or duration would enhance its effectiveness")
        
        # Overall effectiveness
        if final_score >= 80:
            effectiveness = "highly effective"
        elif final_score >= 60:
            effectiveness = "effective"
        elif final_score >= 40:
            effectiveness = "moderately effective"
        else:
            effectiveness = "less effective"
        
        reasoning = f"{activity_name.title()} is {effectiveness} for your health because {', '.join(reasoning_parts)}."
        
        return reasoning
    
    @staticmethod
    def _generate_dynamic_reasoning(activity_name: str, final_score: float, frequency_score: float, 
                                  health_impact_score: float, consistency_score: float, 
                                  intensity_score: float, lab_results: List[Dict], 
                                  health_conditions: List[Dict]) -> str:
        """Generate dynamic reasoning based on actual health data"""
        
        # Get activity-specific benefits
        activity_benefits = ActivityEffectivenessAnalyzer._get_activity_benefits(activity_name)
        
        # Get specific health conditions
        addressed_conditions = ActivityEffectivenessAnalyzer._get_addressed_conditions(activity_name, health_conditions)
        
        reasoning_parts = []
        
        # Activity-specific health benefits
        if activity_benefits:
            reasoning_parts.append(f"it provides {activity_benefits}")
        
        # Health condition-specific reasoning
        if addressed_conditions:
            if len(addressed_conditions) == 1:
                reasoning_parts.append(f"it specifically helps with your {addressed_conditions[0].lower()}")
            else:
                condition_list = ', '.join([c.lower() for c in addressed_conditions[:-1]]) + f" and {addressed_conditions[-1].lower()}"
                reasoning_parts.append(f"it helps manage your {condition_list}")
        
        # Health impact reasoning with specific details
        if health_impact_score > 25:
            # Get specific health impacts for this activity
            activity_impacts = ActivityEffectivenessAnalyzer._health_impacts_cache.get(activity_name.lower(), [])
            if activity_impacts:
                reasoning_parts.append(f"it directly addresses your health metrics: {', '.join(activity_impacts[:2])}")
            else:
                reasoning_parts.append("it has significant positive effects on your health metrics")
        elif health_impact_score > 15:
            reasoning_parts.append("it shows moderate benefits for your health conditions")
        elif health_impact_score > 0:
            reasoning_parts.append("it provides some benefits for your health profile")
        
        # Frequency analysis
        if frequency_score > 15:
            reasoning_parts.append("you maintain a regular practice")
        elif frequency_score > 10:
            reasoning_parts.append("you engage in this activity occasionally")
        else:
            reasoning_parts.append("increasing frequency would enhance benefits")
        
        # Consistency analysis
        if consistency_score > 15:
            reasoning_parts.append("you show excellent consistency")
        elif consistency_score > 10:
            reasoning_parts.append("you maintain moderate consistency")
        else:
            reasoning_parts.append("more consistent practice would maximize benefits")
        
        # Intensity analysis
        if intensity_score > 20:
            reasoning_parts.append("you perform it with optimal intensity and duration")
        elif intensity_score > 10:
            reasoning_parts.append("you maintain good intensity levels")
        else:
            reasoning_parts.append("increasing intensity or duration could improve results")
        
        # Overall effectiveness
        if final_score >= 80:
            effectiveness = "highly effective"
        elif final_score >= 60:
            effectiveness = "effective"
        elif final_score >= 40:
            effectiveness = "moderately effective"
        else:
            effectiveness = "potentially beneficial"
        
        reasoning = f"{activity_name.title()} is {effectiveness} for your health because {', '.join(reasoning_parts)}."
        
        return reasoning
    
    @staticmethod
    def _get_addressed_conditions(activity_name: str, health_conditions: List[Dict]) -> List[str]:
        """Get health conditions that are directly addressed by an activity"""
        addressed_conditions = []
        for condition in health_conditions:
            if condition['condition'] in ActivityEffectivenessAnalyzer._get_relevant_health_conditions(activity_name, [condition['condition']]):
                addressed_conditions.append(condition['condition'])
        return list(set(addressed_conditions)) # Remove duplicates
    
    @staticmethod
    def _generate_dynamic_insights(effectiveness_scores: Dict, activity_sessions: List[Dict], 
                                 lab_results: List[Dict], health_conditions: List[Dict],
                                 documents: List[Dict]) -> List[str]:
        """Generate dynamic insights based on actual health data"""
        insights = []
        
        if not effectiveness_scores:
            insights.append("No activities found to analyze")
            return insights
        
        # Most effective activities
        top_activities = list(effectiveness_scores.items())[:3]
        if top_activities:
            most_effective = top_activities[0]
            activity_name = most_effective[0]
            activity_data = most_effective[1]
            
            # Get health conditions this activity addresses
            addressed_conditions = activity_data.get('health_conditions_addressed', [])
            
            # Get specific health impacts from cache
            health_impacts = ActivityEffectivenessAnalyzer._health_impacts_cache.get(activity_name.lower(), [])
            
            # Build the insight message
            insight_msg = f"Your most effective activity is {activity_name} with a score of {activity_data['score']}/100"
            
            # Add health impacts with clean formatting
            if health_impacts:
                # Clean up the impact messages
                cleaned_impacts = []
                for impact in health_impacts[:2]:  # Take top 2 impacts
                    # Remove any test result details
                    impact = re.sub(r'\(.*?\)', '', impact).strip()
                    # Clean up any remaining parentheses
                    impact = re.sub(r'\s+', ' ', impact).strip()
                    cleaned_impacts.append(impact)
                
                if cleaned_impacts:
                    impact_msg = f" - {cleaned_impacts[0]}"
                    if len(cleaned_impacts) > 1:
                        impact_msg += f" and {cleaned_impacts[1]}"
                    insight_msg += impact_msg
            
            # Add addressed conditions if available
            if addressed_conditions:
                conditions_msg = ""
                if len(addressed_conditions) == 1:
                    conditions_msg = f", beneficial for managing {addressed_conditions[0].lower()}"
                else:
                    conditions_list = ', '.join(c.lower() for c in addressed_conditions[:-1])
                    conditions_msg = f", beneficial for managing {conditions_list} and {addressed_conditions[-1].lower()}"
                insight_msg += conditions_msg
            
            insights.append(insight_msg)
        
        # Health condition context
        if health_conditions:
            severe_conditions = [c for c in health_conditions if c['severity'] == 'severe']
            moderate_conditions = [c for c in health_conditions if c['severity'] == 'moderate']
            mild_conditions = [c for c in health_conditions if c['severity'] == 'mild']
            
            # Format condition messages
            def format_conditions(conditions, severity):
                if not conditions:
                    return None
                    
                conditions_list = [c['condition'].lower() for c in conditions]
                count = len(conditions_list)
                
                if count == 1:
                    return f"You have 1 {severity} health condition to manage: {conditions_list[0]}"
                else:
                    conditions_str = ', '.join(conditions_list[:-1]) + f" and {conditions_list[-1]}"
                    return f"You have {count} {severity} health conditions to manage: {conditions_str}"
            
            # Add conditions in order of severity
            if severe_conditions:
                insights.append(format_conditions(severe_conditions, "severe"))
            if moderate_conditions:
                insights.append(format_conditions(moderate_conditions, "moderate"))
            if mild_conditions:
                insights.append(format_conditions(mild_conditions, "mild"))
        
        # Activity patterns
        high_impact_activities = [k for k, v in effectiveness_scores.items() if v['health_impact_score'] > 25]
        if high_impact_activities:
            if len(high_impact_activities) == 1:
                insights.append(f"Activity with highest health impact: {high_impact_activities[0]}")
            else:
                activities_str = ', '.join(high_impact_activities[:-1]) + f" and {high_impact_activities[-1]}"
                insights.append(f"Activities with highest health impact: {activities_str}")
        
        # Improvement opportunities
        low_consistency = [k for k, v in effectiveness_scores.items() if v['consistency_score'] < 10]
        if low_consistency:
            if len(low_consistency) == 1:
                insights.append(f"Recommendation: Increase consistency in {low_consistency[0]} to enhance its benefits")
            else:
                activities_str = ', '.join(low_consistency[:-1]) + f" and {low_consistency[-1]}"
                insights.append(f"Recommendation: Increase consistency in {activities_str} to enhance their benefits")
        
        return insights
    
    @staticmethod
    def _summarize_lab_results(lab_results: List[Dict]) -> Dict:
        """Summarize lab results for response"""
        summary = {
            'total_results': len(lab_results),
            'abnormal_results': 0,
            'high_results': 0,
            'low_results': 0,
            'key_metrics': []
        }
        
        for result in lab_results:
            if result['status'] != 'NORMAL':
                summary['abnormal_results'] += 1
                if result['status'] == 'HIGH':
                    summary['high_results'] += 1
                elif result['status'] == 'LOW':
                    summary['low_results'] += 1
                
                # Add to key metrics if important
                if any(key in result['test_name'].lower() for key in ['glucose', 'blood pressure', 'cholesterol', 'thyroid']):
                    summary['key_metrics'].append({
                        'test_name': result['test_name'],
                        'value': result['value'],
                        'status': result['status'],
                        'unit': result.get('unit', ''),
                        'range': result.get('range', '')
                    })
        
        return summary
    
    @staticmethod
    def _generate_ai_effectiveness_response(analysis_result: Dict, user_message: str) -> str:
        """Generate AI-powered response for activity effectiveness analysis"""
        try:
            effectiveness_scores = analysis_result.get('effectiveness_scores', {})
            
            if not effectiveness_scores:
                return "I couldn't find any activities to analyze for effectiveness."
            
            # Create a simple, direct response
            response = "Here are your most effective activities based on your health data:\n\n"
            
            # Show top 3 most effective activities
            top_activities = list(effectiveness_scores.items())[:3]
            
            for i, (activity, data) in enumerate(top_activities, 1):
                score = data['score']
                reasoning = data['reasoning']
                
                response += f"{i}. {activity.title()}: {score}/100\n"
                response += f"   {reasoning}\n\n"
            
            # Add summary insight
            if analysis_result.get('insights'):
                response += "Key Insight: " + analysis_result['insights'][0]
            
            return response
            
        except Exception as e:
            return "I've analyzed your activities and found some interesting patterns in their effectiveness for your health." 
    
    @staticmethod
    def _analyze_health_trends(lab_results: List[Dict], documents: List[Dict]) -> Dict:
        """Analyze health trends over time from lab results and documents"""
        trends = {}
        
        # Group lab results by test type and analyze trends
        test_groups = {}
        for result in lab_results:
            test_name = result.get('test_name', '').lower()
            if test_name not in test_groups:
                test_groups[test_name] = []
            test_groups[test_name].append(result)
        
        # Analyze trends for each test type
        for test_name, results in test_groups.items():
            if len(results) >= 2:  # Need at least 2 data points for trend analysis
                trend_analysis = ActivityEffectivenessAnalyzer._calculate_test_trend(results)
                if trend_analysis:
                    trends[test_name] = trend_analysis
        
        return trends
    
    @staticmethod
    def _calculate_test_trend(results: List[Dict]) -> Dict:
        """Calculate trend for a specific test type"""
        try:
            # Sort results by date (if available) or use order
            sorted_results = sorted(results, key=lambda x: x.get('source', ''))
            
            if len(sorted_results) < 2:
                return None
            
            # Extract numeric values
            values = []
            statuses = []
            
            for result in sorted_results:
                value_str = result.get('value', '')
                status = result.get('status', 'NORMAL')
                
                # Try to extract numeric value
                try:
                    if '/' in value_str:  # Handle blood pressure format
                        parts = value_str.split('/')
                        if len(parts) == 2:
                            # Use systolic value for trend
                            numeric_value = float(parts[0])
                            values.append(numeric_value)
                            statuses.append(status)
                    else:
                        # Extract numeric value from string
                        import re
                        value_match = re.search(r'(\d+\.?\d*)', value_str)
                        if value_match:
                            numeric_value = float(value_match.group(1))
                            values.append(numeric_value)
                            statuses.append(status)
                except (ValueError, TypeError):
                    continue
            
            if len(values) < 2:
                return None
            
            # Calculate trend
            first_value = values[0]
            last_value = values[-1]
            change = last_value - first_value
            change_percentage = (change / first_value) * 100 if first_value != 0 else 0
            
            # Determine trend direction
            if change > 0:
                trend = 'increasing'
            elif change < 0:
                trend = 'decreasing'
            else:
                trend = 'stable'
            
            # Determine if trend is positive or negative based on test type
            is_positive_trend = ActivityEffectivenessAnalyzer._is_positive_trend(
                sorted_results[0].get('test_name', '').lower(), trend, change
            )
            
            return {
                'test_name': sorted_results[0].get('test_name'),
                'first_value': first_value,
                'last_value': last_value,
                'change': change,
                'change_percentage': round(change_percentage, 2),
                'trend': trend,
                'is_positive': is_positive_trend,
                'data_points': len(values),
                'current_status': statuses[-1] if statuses else 'UNKNOWN'
            }
            
        except Exception as e:
            logger.error(f"Error calculating test trend: {str(e)}")
            return None
    
    @staticmethod
    def _is_positive_trend(test_name: str, trend: str, change: float) -> bool:
        """Determine if a trend is positive for health based on test type"""
        # For most health metrics, decreasing values are positive (except for beneficial metrics)
        beneficial_metrics = [
            'vitamin d', 'iron', 'hemoglobin', 'hdl', 'good cholesterol',
            'testosterone', 'energy', 'mood', 'sleep quality'
        ]
        
        harmful_metrics = [
            'glucose', 'blood sugar', 'cholesterol', 'triglycerides', 'ldl',
            'blood pressure', 'systolic', 'diastolic', 'weight', 'bmi',
            'creatinine', 'alt', 'ast', 'stress', 'anxiety'
        ]
        
        test_lower = test_name.lower()
        
        # Check if it's a beneficial metric
        for beneficial in beneficial_metrics:
            if beneficial in test_lower:
                return trend == 'increasing' or change > 0
        
        # Check if it's a harmful metric
        for harmful in harmful_metrics:
            if harmful in test_lower:
                return trend == 'decreasing' or change < 0
        
        # Default: assume decreasing is positive for most health metrics
        return trend == 'decreasing' or change < 0
    
    @staticmethod
    def _correlate_activities_with_health_improvements(activity_sessions: List[Dict], 
                                                     health_actions: List[Dict],
                                                     lab_results: List[Dict], 
                                                     health_trends: Dict) -> Dict:
        """Correlate activities with health improvements - REMOVED: No longer needed for natural analysis"""
        # This function has been removed as it was part of the old scoring system
        # The natural analysis approach doesn't use correlation scores
        return {}
    
    @staticmethod
    def _calculate_activity_health_correlation(activity_name: str, activity_data: List[Dict], 
                                             health_action_data: List[Dict], 
                                             health_trends: Dict) -> Dict:
        """Calculate activity-health correlation - REMOVED: No longer needed for natural analysis"""
        # This function has been removed as it was part of the old scoring system
        # The natural analysis approach doesn't use correlation calculations
        return {}
    
    @staticmethod
    def _generate_correlation_reasoning(activity_name: str, positive_correlations: int, 
                                      total_metrics: int, improvement_rate: float, 
                                      improvement_details: List[Dict]) -> str:
        """Generate correlation reasoning - REMOVED: No longer needed for natural analysis"""
        # This function has been removed as it was part of the old scoring system
        # The natural analysis approach uses different reasoning methods
        return ""
    
    @staticmethod
    def _calculate_improvement_scores(activity_correlations: Dict, health_trends: Dict) -> Dict:
        """Calculate improvement scores - REMOVED: No longer needed for natural analysis"""
        # This function has been removed as it was part of the old scoring system
        # The natural analysis approach doesn't use numerical scores
        return {}
    
    @staticmethod
    def _generate_improvement_insights(health_trends: Dict, activity_correlations: Dict, 
                                     activity_sessions: List[Dict], health_actions: List[Dict]) -> List[str]:
        """Generate improvement insights - REMOVED: No longer needed for natural analysis"""
        # This function has been removed as it was part of the old scoring system
        # The natural analysis approach generates insights differently
        return []
    
    @staticmethod
    def _generate_natural_health_analysis(health_trends: Dict, activity_sessions: List[Dict], 
                                        health_actions: List[Dict], health_conditions: List[Dict],
                                        lab_results: List[Dict]) -> Dict:
        """Generate natural, conversational health improvement analysis"""
        
        # Get all activities
        all_activities = set()
        for session in activity_sessions:
            all_activities.add(session.get('activity_type', 'Unknown'))
        for action in health_actions:
            all_activities.add(action.get('action_type', 'Unknown'))
        
        # Analyze overall health progress
        positive_trends = [trend for trend in health_trends.values() if trend.get('is_positive', False)]
        negative_trends = [trend for trend in health_trends.values() if not trend.get('is_positive', False)]
        total_trends = len(health_trends)
        
        # Determine overall health status
        if total_trends == 0:
            overall_status = "insufficient_data"
        elif len(positive_trends) >= len(negative_trends) * 2:
            overall_status = "significantly_improving"
        elif len(positive_trends) > len(negative_trends):
            overall_status = "moderately_improving"
        elif len(positive_trends) == len(negative_trends):
            overall_status = "stable"
        else:
            overall_status = "declining"
        
        # Analyze activity effectiveness
        activity_analysis = ActivityEffectivenessAnalyzer._analyze_activity_effectiveness_natural(
            all_activities, health_trends, health_conditions
        )
        
        # Generate recommendations
        recommendations = ActivityEffectivenessAnalyzer._generate_activity_recommendations(
            health_conditions, all_activities, health_trends
        )
        
        # Create natural response
        natural_response = ActivityEffectivenessAnalyzer._create_natural_response(
            overall_status, positive_trends, negative_trends, activity_analysis, recommendations,
            health_conditions, lab_results
        )
        
        return {
            'overall_status': overall_status,
            'positive_trends': positive_trends,
            'negative_trends': negative_trends,
            'activity_analysis': activity_analysis,
            'recommendations': recommendations,
            'natural_response': natural_response
        }
    
    @staticmethod
    def _analyze_activity_effectiveness_natural(activities: set, health_trends: Dict, 
                                              health_conditions: List[Dict]) -> Dict:
        """Analyze activity effectiveness in natural terms"""
        
        activity_effectiveness = {}
        
        for activity in activities:
            # Check which health metrics this activity can improve
            relevant_metrics = ActivityEffectivenessAnalyzer._get_activity_relevant_metrics(activity)
            
            # Count how many of those metrics are improving
            improving_metrics = []
            not_improving_metrics = []
            
            for metric_name, trend in health_trends.items():
                if ActivityEffectivenessAnalyzer._activity_improves_metric(activity, metric_name):
                    if trend.get('is_positive', False):
                        improving_metrics.append({
                            'metric': metric_name,
                            'improvement': f"{trend['change_percentage']}% {trend['trend']}"
                        })
                    else:
                        not_improving_metrics.append({
                            'metric': metric_name,
                            'change': f"{trend['change_percentage']}% {trend['trend']}"
                        })
            
            # Determine effectiveness
            if improving_metrics and not not_improving_metrics:
                effectiveness = "very_effective"
            elif improving_metrics and len(improving_metrics) > len(not_improving_metrics):
                effectiveness = "moderately_effective"
            elif improving_metrics:
                effectiveness = "somewhat_effective"
            else:
                effectiveness = "not_effective"
            
            activity_effectiveness[activity] = {
                'effectiveness': effectiveness,
                'improving_metrics': improving_metrics,
                'not_improving_metrics': not_improving_metrics,
                'relevant_metrics': relevant_metrics
            }
        
        return activity_effectiveness
    
    @staticmethod
    def _get_activity_relevant_metrics(activity_name: str) -> List[str]:
        """Get health metrics that an activity can improve"""
        activity_metric_mapping = {
            'walking': ['glucose', 'blood pressure', 'weight', 'cholesterol', 'stress'],
            'running': ['glucose', 'blood pressure', 'weight', 'cholesterol', 'cardiovascular'],
            'cycling': ['glucose', 'blood pressure', 'weight', 'cholesterol', 'joints'],
            'swimming': ['blood pressure', 'weight', 'joints', 'cardiovascular', 'stress'],
            'yoga': ['blood pressure', 'stress', 'flexibility', 'balance', 'anxiety'],
            'weightlifting': ['weight', 'bone density', 'metabolism', 'glucose', 'strength'],
            'tennis': ['glucose', 'blood pressure', 'weight', 'coordination'],
            'soccer': ['glucose', 'blood pressure', 'weight', 'endurance'],
            'hiking': ['blood pressure', 'weight', 'stress', 'cardiovascular'],
            'meditation': ['stress', 'blood pressure', 'sleep', 'anxiety', 'focus'],
            'dancing': ['glucose', 'blood pressure', 'weight', 'mood', 'coordination'],
            'pilates': ['back problems', 'posture', 'core strength'],
            'boxing': ['blood pressure', 'stress', 'weight'],
            'basketball': ['glucose', 'blood pressure', 'weight'],
            'volleyball': ['glucose', 'blood pressure', 'weight'],
            'golf': ['blood pressure', 'stress', 'weight'],
            'rowing': ['blood pressure', 'weight', 'back problems'],
            'elliptical': ['blood pressure', 'weight', 'joints'],
            'stair_climbing': ['blood pressure', 'weight', 'leg strength'],
            'jump_rope': ['glucose', 'blood pressure', 'weight'],
            'strength_training': ['weight', 'bone density', 'metabolism'],
            'cardio': ['glucose', 'blood pressure', 'weight', 'cholesterol'],
            'exercise': ['glucose', 'blood pressure', 'weight'],
            'workout': ['glucose', 'blood pressure', 'weight'],
            'training': ['glucose', 'blood pressure', 'weight']
        }
        
        return activity_metric_mapping.get(activity_name.lower(), [])
    
    @staticmethod
    def _generate_activity_recommendations(health_conditions: List[Dict], current_activities: set, 
                                         health_trends: Dict) -> List[Dict]:
        """Generate activity recommendations based on health conditions and current trends"""
        
        recommendations = []
        
        # Map health conditions to recommended activities with specific benefits and improvement targets
        condition_activity_mapping = {
            'Diabetes': [
                {'activity': 'walking', 'benefit': 'lowers blood sugar naturally by improving insulin sensitivity', 'frequency': '30 minutes daily', 'target_improvement': 'blood sugar control'},
                {'activity': 'swimming', 'benefit': 'low-impact cardio that improves insulin sensitivity and burns calories', 'frequency': '3-4 times weekly', 'target_improvement': 'blood sugar and weight management'},
                {'activity': 'cycling', 'benefit': 'helps control blood glucose levels and improves cardiovascular health', 'frequency': '30-45 minutes daily', 'target_improvement': 'blood sugar and heart health'},
                {'activity': 'yoga', 'benefit': 'reduces stress which affects blood sugar and improves flexibility', 'frequency': '20 minutes daily', 'target_improvement': 'stress reduction and blood sugar stability'}
            ],
            'Hypertension': [
                {'activity': 'walking', 'benefit': 'gradually reduces blood pressure through consistent cardiovascular exercise', 'frequency': '30 minutes daily', 'target_improvement': 'blood pressure reduction'},
                {'activity': 'swimming', 'benefit': 'excellent for cardiovascular health with no joint stress', 'frequency': '3-4 times weekly', 'target_improvement': 'blood pressure and heart health'},
                {'activity': 'meditation', 'benefit': 'reduces stress and blood pressure through relaxation techniques', 'frequency': '10-15 minutes daily', 'target_improvement': 'stress reduction and blood pressure'},
                {'activity': 'yoga', 'benefit': 'combines movement with stress reduction and breathing exercises', 'frequency': '20 minutes daily', 'target_improvement': 'blood pressure and stress management'}
            ],
            'Heart Disease': [
                {'activity': 'walking', 'benefit': 'safe cardiovascular exercise that strengthens the heart muscle', 'frequency': '30 minutes daily', 'target_improvement': 'heart strength and circulation'},
                {'activity': 'swimming', 'benefit': 'full-body cardio with low joint stress and excellent heart benefits', 'frequency': '3 times weekly', 'target_improvement': 'cardiovascular fitness'},
                {'activity': 'cycling', 'benefit': 'strengthens heart muscle and improves cardiovascular endurance', 'frequency': '30 minutes daily', 'target_improvement': 'heart health and endurance'},
                {'activity': 'yoga', 'benefit': 'improves circulation and reduces stress on the heart', 'frequency': '20 minutes daily', 'target_improvement': 'circulation and stress reduction'}
            ],
            'Obesity': [
                {'activity': 'walking', 'benefit': 'burns calories and is sustainable for long-term weight management', 'frequency': '45 minutes daily', 'target_improvement': 'calorie burning and weight loss'},
                {'activity': 'swimming', 'benefit': 'full-body workout with low joint impact and high calorie burn', 'frequency': '4 times weekly', 'target_improvement': 'weight loss and muscle toning'},
                {'activity': 'cycling', 'benefit': 'effective calorie burning and builds leg strength', 'frequency': '45 minutes daily', 'target_improvement': 'calorie burning and fitness'},
                {'activity': 'weightlifting', 'benefit': 'builds muscle and boosts metabolism for long-term weight management', 'frequency': '3 times weekly', 'target_improvement': 'muscle building and metabolism'}
            ],
            'High Cholesterol': [
                {'activity': 'walking', 'benefit': 'improves cholesterol profile by increasing HDL and reducing LDL', 'frequency': '30 minutes daily', 'target_improvement': 'cholesterol balance'},
                {'activity': 'running', 'benefit': 'increases HDL (good cholesterol) and improves overall lipid profile', 'frequency': '20-30 minutes daily', 'target_improvement': 'HDL increase and cholesterol management'},
                {'activity': 'cycling', 'benefit': 'cardiovascular exercise for cholesterol management and heart health', 'frequency': '30 minutes daily', 'target_improvement': 'cholesterol and cardiovascular health'},
                {'activity': 'swimming', 'benefit': 'full-body cardio for heart health and cholesterol improvement', 'frequency': '3 times weekly', 'target_improvement': 'cardiovascular health and cholesterol'}
            ],
            'Stress': [
                {'activity': 'meditation', 'benefit': 'directly reduces stress hormones and calms the nervous system', 'frequency': '10-15 minutes daily', 'target_improvement': 'stress hormone reduction'},
                {'activity': 'yoga', 'benefit': 'combines movement with mindfulness and breathing for stress relief', 'frequency': '20 minutes daily', 'target_improvement': 'stress reduction and relaxation'},
                {'activity': 'walking', 'benefit': 'releases endorphins and reduces stress through natural movement', 'frequency': '30 minutes daily', 'target_improvement': 'mood improvement and stress relief'},
                {'activity': 'swimming', 'benefit': 'relaxing full-body exercise that reduces stress and tension', 'frequency': '3 times weekly', 'target_improvement': 'stress reduction and muscle relaxation'}
            ],
            'Anxiety': [
                {'activity': 'meditation', 'benefit': 'calms the mind and reduces anxiety through focused breathing', 'frequency': '10-15 minutes daily', 'target_improvement': 'anxiety reduction and mental calmness'},
                {'activity': 'yoga', 'benefit': 'combines breathing with gentle movement to soothe anxiety', 'frequency': '20 minutes daily', 'target_improvement': 'anxiety relief and mental clarity'},
                {'activity': 'walking', 'benefit': 'releases tension and improves mood through natural movement', 'frequency': '30 minutes daily', 'target_improvement': 'mood improvement and anxiety reduction'},
                {'activity': 'swimming', 'benefit': 'rhythmic exercise that soothes anxiety and promotes relaxation', 'frequency': '3 times weekly', 'target_improvement': 'anxiety relief and stress reduction'}
            ],
            'Back Pain': [
                {'activity': 'swimming', 'benefit': 'strengthens back muscles without impact and improves posture', 'frequency': '3 times weekly', 'target_improvement': 'back strength and pain reduction'},
                {'activity': 'pilates', 'benefit': 'core strengthening for back support and improved posture', 'frequency': '20 minutes daily', 'target_improvement': 'core strength and back support'},
                {'activity': 'yoga', 'benefit': 'improves flexibility and posture while reducing back tension', 'frequency': '20 minutes daily', 'target_improvement': 'flexibility and posture improvement'},
                {'activity': 'walking', 'benefit': 'gentle movement that improves circulation and reduces stiffness', 'frequency': '20 minutes daily', 'target_improvement': 'circulation and mobility'}
            ],
            'Joint Problems': [
                {'activity': 'swimming', 'benefit': 'zero-impact full-body exercise that strengthens without joint stress', 'frequency': '3-4 times weekly', 'target_improvement': 'strength without joint impact'},
                {'activity': 'cycling', 'benefit': 'low-impact cardio for joint health and cardiovascular fitness', 'frequency': '30 minutes daily', 'target_improvement': 'cardiovascular health and joint mobility'},
                {'activity': 'yoga', 'benefit': 'improves flexibility and joint mobility through gentle stretching', 'frequency': '20 minutes daily', 'target_improvement': 'flexibility and joint range of motion'},
                {'activity': 'elliptical', 'benefit': 'low-impact cardio alternative that protects joints', 'frequency': '30 minutes daily', 'target_improvement': 'cardiovascular fitness and joint protection'}
            ],
            'Sleep Issues': [
                {'activity': 'meditation', 'benefit': 'calms the mind for better sleep and reduces sleep anxiety', 'frequency': '10 minutes before bed', 'target_improvement': 'sleep quality and relaxation'},
                {'activity': 'yoga', 'benefit': 'gentle stretching promotes relaxation and better sleep patterns', 'frequency': '15 minutes before bed', 'target_improvement': 'sleep preparation and relaxation'},
                {'activity': 'walking', 'benefit': 'regulates sleep-wake cycle and promotes natural tiredness', 'frequency': '30 minutes daily', 'target_improvement': 'sleep cycle regulation'},
                {'activity': 'swimming', 'benefit': 'tiring exercise that promotes deep sleep and relaxation', 'frequency': '3 times weekly', 'target_improvement': 'sleep quality and physical tiredness'}
            ]
        }
        
        # Generate recommendations for each health condition
        for condition in health_conditions:
            condition_name = condition.get('condition', '').lower()
            
            for mapped_condition, recommended_activities in condition_activity_mapping.items():
                if mapped_condition.lower() in condition_name or condition_name in mapped_condition.lower():
                    for activity_info in recommended_activities:
                        activity = activity_info['activity']
                        if activity not in current_activities:
                            # Check if this activity would help with current health trends
                            would_help = False
                            for trend_name, trend in health_trends.items():
                                if ActivityEffectivenessAnalyzer._activity_improves_metric(activity, trend_name):
                                    if not trend.get('is_positive', False):
                                        would_help = True
                                        break
                            
                            if would_help:
                                recommendations.append({
                                    'activity': activity,
                                    'reason': f"Helps manage {condition.get('condition', 'your health condition')}",
                                    'benefits': activity_info['benefit'],
                                    'frequency': activity_info['frequency'],
                                    'target_improvement': activity_info['target_improvement'],
                                    'priority': 'high' if condition.get('severity') == 'severe' else 'medium'
                                })
        
        # If no specific condition-based recommendations, provide general health recommendations
        if not recommendations and health_trends:
            # Instead of generic recommendations, analyze the specific health trends
            declining_metrics = []
            for trend_name, trend in health_trends.items():
                if not trend.get('is_positive', False):
                    clean_name = ActivityEffectivenessAnalyzer._clean_test_name(trend_name)
                    declining_metrics.append(clean_name)
            
            if declining_metrics:
                # Create specific recommendations based on declining metrics
                specific_recommendations = []
                
                if any('blood pressure' in metric.lower() for metric in declining_metrics):
                    specific_recommendations.append({
                        'activity': 'walking',
                        'reason': 'Addresses your declining blood pressure',
                        'benefits': 'gradually reduces blood pressure through consistent cardiovascular exercise',
                        'frequency': '30 minutes daily',
                        'target_improvement': 'blood pressure reduction'
                    })
                
                if any('blood sugar' in metric.lower() or 'glucose' in metric.lower() for metric in declining_metrics):
                    specific_recommendations.append({
                        'activity': 'swimming',
                        'reason': 'Targets your blood sugar concerns',
                        'benefits': 'low-impact cardio that improves insulin sensitivity and burns calories',
                        'frequency': '3-4 times weekly',
                        'target_improvement': 'blood sugar control'
                    })
                
                if any('cholesterol' in metric.lower() for metric in declining_metrics):
                    specific_recommendations.append({
                        'activity': 'cycling',
                        'reason': 'Addresses your cholesterol issues',
                        'benefits': 'cardiovascular exercise for cholesterol management and heart health',
                        'frequency': '30 minutes daily',
                        'target_improvement': 'cholesterol balance'
                    })
                
                if any('stress' in metric.lower() or 'anxiety' in metric.lower() for metric in declining_metrics):
                    specific_recommendations.append({
                        'activity': 'meditation',
                        'reason': 'Reduces your stress and anxiety levels',
                        'benefits': 'directly reduces stress hormones and calms the nervous system',
                        'frequency': '10-15 minutes daily',
                        'target_improvement': 'stress reduction'
                    })
                
                if any('weight' in metric.lower() or 'bmi' in metric.lower() for metric in declining_metrics):
                    specific_recommendations.append({
                        'activity': 'walking',
                        'reason': 'Helps with your weight management',
                        'benefits': 'burns calories and is sustainable for long-term weight management',
                        'frequency': '45 minutes daily',
                        'target_improvement': 'calorie burning and weight loss'
                    })
                
                # Add recommendations based on specific declining metrics
                for rec in specific_recommendations:
                    if rec['activity'] not in current_activities:
                        recommendations.append(rec)
            
            # If still no specific recommendations, provide targeted general recommendations
            if not recommendations:
                general_activities = [
                    {'activity': 'walking', 'benefit': 'improves overall health and is accessible to everyone', 'frequency': '30 minutes daily', 'target_improvement': 'general health and fitness'},
                    {'activity': 'swimming', 'benefit': 'full-body workout that\'s gentle on joints and improves cardiovascular health', 'frequency': '3 times weekly', 'target_improvement': 'overall fitness and joint health'},
                    {'activity': 'yoga', 'benefit': 'improves flexibility, strength, and mental health through mindful movement', 'frequency': '20 minutes daily', 'target_improvement': 'flexibility, strength, and stress reduction'},
                    {'activity': 'meditation', 'benefit': 'reduces stress and improves mental clarity and emotional balance', 'frequency': '10 minutes daily', 'target_improvement': 'mental health and stress management'}
                ]
                
                for activity_info in general_activities:
                    activity = activity_info['activity']
                    if activity not in current_activities:
                        recommendations.append({
                            'activity': activity,
                            'reason': 'Addresses multiple health concerns',
                            'benefits': activity_info['benefit'],
                            'frequency': activity_info['frequency'],
                            'target_improvement': activity_info['target_improvement'],
                            'priority': 'medium'
                        })
        
        # Remove duplicates and sort by priority
        unique_recommendations = []
        seen_activities = set()
        
        for rec in recommendations:
            if rec['activity'] not in seen_activities:
                seen_activities.add(rec['activity'])
                unique_recommendations.append(rec)
        
        # Sort by priority (high first)
        unique_recommendations.sort(key=lambda x: 0 if x['priority'] == 'high' else 1)
        
        return unique_recommendations[:5]  # Return top 5 recommendations
    
    @staticmethod
    def _create_natural_response(overall_status: str, positive_trends: List[Dict], 
                               negative_trends: List[Dict], activity_analysis: Dict,
                               recommendations: List[Dict], health_conditions: List[Dict],
                               lab_results: List[Dict]) -> str:
        """Create a natural, conversational response about health improvements"""
        
        response_parts = []
        
        # Overall health status
        if overall_status == "significantly_improving":
            response_parts.append("Great news! Your health is showing significant improvements.")
        elif overall_status == "moderately_improving":
            response_parts.append("Good news! Your health is improving overall.")
        elif overall_status == "stable":
            response_parts.append("Your health appears to be stable at the moment.")
        elif overall_status == "declining":
            response_parts.append("I notice some of your health metrics are declining.")
        else:
            response_parts.append("I need more data to assess your health improvements.")
        
        # Specific improvements in natural language
        if positive_trends:
            if len(positive_trends) == 1:
                trend = positive_trends[0]
                test_name = trend.get('test_name', 'health metric')
                # Clean up test name to be more natural
                test_name = ActivityEffectivenessAnalyzer._clean_test_name(test_name)
                response_parts.append(f"Your {test_name} has improved by {abs(trend['change_percentage'])}%.")
            elif len(positive_trends) <= 3:
                improvements = []
                for trend in positive_trends:
                    test_name = ActivityEffectivenessAnalyzer._clean_test_name(trend.get('test_name', 'health metric'))
                    improvements.append(f"{test_name} ({abs(trend['change_percentage'])}% improvement)")
                response_parts.append(f"Improvements seen in: {', '.join(improvements)}.")
            else:
                response_parts.append(f"You're seeing improvements in {len(positive_trends)} health metrics.")
        
        # Areas of concern in natural language with explanations
        if negative_trends:
            if len(negative_trends) == 1:
                trend = negative_trends[0]
                test_name = ActivityEffectivenessAnalyzer._clean_test_name(trend.get('test_name', 'health metric'))
                response_parts.append(f"Your {test_name} has increased by {trend['change_percentage']}% and needs attention.")
            else:
                response_parts.append(f"There are {len(negative_trends)} health metrics that need attention.")
        
        # Activity effectiveness analysis with explanations
        effective_activities = [activity for activity, analysis in activity_analysis.items() 
                              if analysis['effectiveness'] in ['very_effective', 'moderately_effective']]
        ineffective_activities = [activity for activity, analysis in activity_analysis.items() 
                                if analysis['effectiveness'] == 'not_effective']
        
        if effective_activities:
            if len(effective_activities) == 1:
                response_parts.append(f"Your {effective_activities[0]} activity is working well for your health.")
            else:
                activities_str = ', '.join(effective_activities)
                response_parts.append(f"Your {activities_str} activities are showing positive effects.")
        
        if ineffective_activities:
            if len(ineffective_activities) == 1:
                response_parts.append(f"Your {ineffective_activities[0]} activity doesn't seem to be improving your health metrics.")
            else:
                activities_str = ', '.join(ineffective_activities)
                response_parts.append(f"Your {activities_str} activities aren't showing the expected health improvements.")
        
        # Explain WHY changes are needed
        if negative_trends or ineffective_activities:
            response_parts.append(ActivityEffectivenessAnalyzer._explain_why_changes_needed(negative_trends, ineffective_activities, health_conditions, lab_results))
        
        # Enhanced recommendations with specific explanations
        if recommendations:
            response_parts.append("Here are specific activities that could help improve your health:")
            for i, rec in enumerate(recommendations[:3], 1):
                response_parts.append(f"{i}. {rec['activity'].title()}: {rec['reason']}")
                response_parts.append(f"   • {rec['benefits']}")
                if rec.get('target_improvement'):
                    response_parts.append(f"   • Targets: {rec['target_improvement']}")
                if rec.get('frequency'):
                    response_parts.append(f"   • Frequency: {rec['frequency']}")
                
                # Add personalized explanation for why this activity is recommended
                personalized_reason = ActivityEffectivenessAnalyzer._explain_activity_for_user(
                    rec['activity'], health_conditions, lab_results, negative_trends
                )
                if personalized_reason:
                    response_parts.append(f"   • Why recommended: {personalized_reason}")
                
                response_parts.append("")  # Add spacing between recommendations
        
        # Final encouragement and next steps with specific guidance
        if overall_status in ["significantly_improving", "moderately_improving"]:
            response_parts.append("Keep up the good work! Your activities are making a positive difference.")
        elif recommendations:
            response_parts.append("Consider trying these recommended activities to see better health improvements. Start with one activity and gradually build up your routine. Also, consult with your doctor before starting any new activity.")
        elif negative_trends:
            response_parts.append("It might be worth discussing your health trends with a healthcare provider and considering different activities.")
        else:
            response_parts.append("Continue monitoring your health and activities to track improvements over time.")
        
        return " ".join(response_parts)
    
    @staticmethod
    def _explain_why_changes_needed(negative_trends: List[Dict], ineffective_activities: List[str], 
                                   health_conditions: List[Dict], lab_results: List[Dict]) -> str:
        """Explain why changes are needed based on health trends, ineffective activities, and personal health data"""
        
        explanations = []
        
        # Explain based on health trends and specific lab results
        if negative_trends:
            if len(negative_trends) == 1:
                trend = negative_trends[0]
                test_name = ActivityEffectivenessAnalyzer._clean_test_name(trend.get('test_name', 'health metric'))
                explanations.append(f"Your {test_name} is getting worse (changed by {trend['change_percentage']}%), which suggests your current activities aren't addressing this specific health concern.")
                
                # Add specific health condition context if available
                related_conditions = ActivityEffectivenessAnalyzer._find_conditions_for_metric(test_name, health_conditions)
                if related_conditions:
                    condition_names = [cond.get('condition', '') for cond in related_conditions]
                    explanations.append(f"This metric is particularly important for managing {', '.join(condition_names)}.")
            else:
                explanations.append(f"With {len(negative_trends)} health metrics declining, your current activities may not be targeting the right health areas or may need to be adjusted in intensity or frequency.")
                
                # Add context about the most concerning trends
                most_concerning = sorted(negative_trends, key=lambda x: abs(x.get('change_percentage', 0)), reverse=True)[:3]
                if most_concerning:
                    concerning_metrics = [ActivityEffectivenessAnalyzer._clean_test_name(trend.get('test_name', '')) for trend in most_concerning]
                    explanations.append(f"The most concerning declines are in: {', '.join(concerning_metrics)}.")
        
        # Explain based on ineffective activities with health condition context
        if ineffective_activities:
            if len(ineffective_activities) == 1:
                activity = ineffective_activities[0]
                explanations.append(f"Your {activity} activity isn't showing measurable health improvements, which could mean it's not intense enough, not frequent enough, or not the right type of activity for your specific health needs.")
                
                # Add specific health condition context
                relevant_conditions = ActivityEffectivenessAnalyzer._find_conditions_for_activity(activity, health_conditions)
                if relevant_conditions:
                    condition_names = [cond.get('condition', '') for cond in relevant_conditions]
                    explanations.append(f"{activity.title()} can be beneficial for {', '.join(condition_names)}, but may need to be adjusted for your specific situation.")
            else:
                explanations.append(f"Multiple activities ({', '.join(ineffective_activities)}) aren't showing improvements, which suggests you might need different types of activities, higher intensity, more consistency, or activities specifically targeted to your health conditions.")
        
        # Add personalized health context
        if health_conditions:
            condition_names = [cond.get('condition', '') for cond in health_conditions]
            if len(condition_names) == 1:
                explanations.append(f"Given your {condition_names[0]}, it's especially important to find activities that specifically address this condition's requirements.")
            else:
                explanations.append(f"With multiple health conditions ({', '.join(condition_names)}), you need activities that can address multiple health concerns simultaneously.")
        
        # Add lab results context
        if lab_results:
            abnormal_results = [result for result in lab_results if result.get('status') in ['high', 'low', 'abnormal']]
            if abnormal_results:
                abnormal_metrics = [ActivityEffectivenessAnalyzer._clean_test_name(result.get('test_name', '')) for result in abnormal_results[:3]]
                explanations.append(f"Your lab results show concerns with {', '.join(abnormal_metrics)}, which require specific types of activities to address.")
        
        # Add general guidance
        if explanations:
            explanations.append("Different activities work better for different people and health conditions. The key is finding activities that you enjoy and that specifically address your health concerns.")
        
        return " ".join(explanations)
    
    @staticmethod
    def _find_conditions_for_metric(metric_name: str, health_conditions: List[Dict]) -> List[Dict]:
        """Find health conditions that are related to a specific metric"""
        related_conditions = []
        metric_lower = metric_name.lower()
        
        # Map metrics to conditions
        metric_condition_mapping = {
            'blood sugar': ['diabetes', 'prediabetes', 'insulin resistance'],
            'glucose': ['diabetes', 'prediabetes', 'insulin resistance'],
            'blood pressure': ['hypertension', 'high blood pressure', 'heart disease'],
            'cholesterol': ['high cholesterol', 'hyperlipidemia', 'heart disease'],
            'hdl': ['high cholesterol', 'heart disease'],
            'ldl': ['high cholesterol', 'heart disease'],
            'triglycerides': ['high cholesterol', 'metabolic syndrome'],
            'weight': ['obesity', 'overweight', 'metabolic syndrome'],
            'bmi': ['obesity', 'overweight', 'metabolic syndrome'],
            'hemoglobin': ['anemia', 'iron deficiency'],
            'iron': ['anemia', 'iron deficiency'],
            'creatinine': ['kidney disease', 'kidney problems'],
            'alt': ['liver disease', 'liver problems'],
            'ast': ['liver disease', 'liver problems']
        }
        
        for condition in health_conditions:
            condition_name = condition.get('condition', '').lower()
            
            # Check direct metric mapping
            for metric_key, related_conditions_list in metric_condition_mapping.items():
                if metric_key in metric_lower:
                    for related_condition in related_conditions_list:
                        if related_condition in condition_name:
                            related_conditions.append(condition)
                            break
            
            # Check if condition name contains metric name
            if metric_lower in condition_name:
                related_conditions.append(condition)
        
        return related_conditions
    
    @staticmethod
    def _find_conditions_for_activity(activity_name: str, health_conditions: List[Dict]) -> List[Dict]:
        """Find health conditions that can benefit from a specific activity"""
        related_conditions = []
        activity_lower = activity_name.lower()
        
        # Map activities to conditions they help
        activity_condition_mapping = {
            'walking': ['diabetes', 'hypertension', 'heart disease', 'obesity', 'high cholesterol', 'stress', 'anxiety'],
            'swimming': ['diabetes', 'hypertension', 'heart disease', 'obesity', 'back pain', 'joint problems', 'stress'],
            'cycling': ['diabetes', 'hypertension', 'heart disease', 'obesity', 'high cholesterol', 'joint problems'],
            'yoga': ['diabetes', 'hypertension', 'stress', 'anxiety', 'back pain', 'joint problems', 'sleep issues'],
            'meditation': ['hypertension', 'stress', 'anxiety', 'sleep issues'],
            'running': ['diabetes', 'obesity', 'high cholesterol'],
            'weightlifting': ['obesity', 'back pain', 'weak bones'],
            'pilates': ['back pain', 'joint problems', 'poor posture']
        }
        
        for condition in health_conditions:
            condition_name = condition.get('condition', '').lower()
            
            # Check activity mapping
            if activity_lower in activity_condition_mapping:
                for related_condition in activity_condition_mapping[activity_lower]:
                    if related_condition in condition_name:
                        related_conditions.append(condition)
                        break
        
        return related_conditions
    
    @staticmethod
    def _clean_test_name(test_name: str) -> str:
        """Clean up test names to be more natural and readable"""
        # Remove numeric IDs and clean up test names
        import re
        
        # Remove numeric IDs at the beginning
        test_name = re.sub(r'^\d+:\s*', '', test_name)
        
        # Clean up common test names
        test_name_mapping = {
            'blood pressure': 'blood pressure',
            'glucose': 'blood sugar',
            'weight': 'weight',
            'cholesterol': 'cholesterol',
            'triglycerides': 'triglycerides',
            'hemoglobin': 'hemoglobin',
            'iron': 'iron levels',
            'vitamin d': 'vitamin D',
            'thyroid': 'thyroid function',
            'creatinine': 'kidney function',
            'alt': 'liver function',
            'ast': 'liver enzymes',
            'hdl': 'good cholesterol',
            'ldl': 'bad cholesterol',
            'bmi': 'body mass index',
            'heart rate': 'heart rate',
            'blood sugar': 'blood sugar',
            'bun': 'kidney function',
            'urea': 'kidney function',
            'sodium': 'sodium levels',
            'potassium': 'potassium levels',
            'calcium': 'calcium levels',
            'magnesium': 'magnesium levels',
            'phosphate': 'phosphate levels',
            'albumin': 'protein levels',
            'bilirubin': 'liver function',
            'alkaline phosphatase': 'liver function',
            'ggt': 'liver function',
            'uric acid': 'uric acid levels',
            'c-reactive protein': 'inflammation marker',
            'esr': 'inflammation marker',
            'wbc': 'white blood cell count',
            'rbc': 'red blood cell count',
            'platelets': 'platelet count',
            'neutrophils': 'white blood cell count',
            'lymphocytes': 'white blood cell count',
            'monocytes': 'white blood cell count',
            'eosinophils': 'white blood cell count',
            'basophils': 'white blood cell count'
        }
        
        test_lower = test_name.lower().strip()
        for key, value in test_name_mapping.items():
            if key in test_lower:
                return value
        
        # If no mapping found, return the original name but cleaned up
        return test_name.strip()
    
    @staticmethod
    def _explain_activity_for_user(activity_name: str, health_conditions: List[Dict], 
                                  lab_results: List[Dict], negative_trends: List[Dict]) -> str:
        """Explain why a specific activity is recommended for this user based on their health data"""
        
        explanations = []
        activity_lower = activity_name.lower()
        
        # Check if activity addresses specific health conditions
        relevant_conditions = ActivityEffectivenessAnalyzer._find_conditions_for_activity(activity_name, health_conditions)
        if relevant_conditions:
            condition_names = [cond.get('condition', '') for cond in relevant_conditions]
            explanations.append(f"directly addresses your {', '.join(condition_names)}")
        
        # Check if activity helps with declining health metrics (most specific)
        relevant_trends = []
        for trend in negative_trends:
            if ActivityEffectivenessAnalyzer._activity_improves_metric(activity_name, trend.get('test_name', '')):
                test_name = ActivityEffectivenessAnalyzer._clean_test_name(trend.get('test_name', ''))
                change_percentage = trend.get('change_percentage', 0)
                relevant_trends.append(f"{test_name} (declined by {abs(change_percentage)}%)")
        
        if relevant_trends:
            if len(relevant_trends) == 1:
                explanations.append(f"targets your declining {relevant_trends[0]}")
            else:
                explanations.append(f"addresses your declining metrics: {', '.join(relevant_trends[:2])}")
        
        # Check if activity addresses abnormal lab results
        relevant_lab_results = []
        for result in lab_results:
            if result.get('status') in ['high', 'low', 'abnormal']:
                if ActivityEffectivenessAnalyzer._activity_improves_metric(activity_name, result.get('test_name', '')):
                    test_name = ActivityEffectivenessAnalyzer._clean_test_name(result.get('test_name', ''))
                    status = result.get('status', '')
                    relevant_lab_results.append(f"{test_name} ({status})")
        
        if relevant_lab_results:
            if len(relevant_lab_results) == 1:
                explanations.append(f"improves your {relevant_lab_results[0]} levels")
            else:
                explanations.append(f"helps normalize your {', '.join(relevant_lab_results[:2])} levels")
        
        # Add specific benefits based on activity type and user's data
        if activity_lower == 'walking':
            if any('blood pressure' in trend.get('test_name', '').lower() for trend in negative_trends):
                explanations.append("gradually reduces blood pressure through consistent movement")
            if any('weight' in trend.get('test_name', '').lower() or 'bmi' in trend.get('test_name', '').lower() for trend in negative_trends):
                explanations.append("burns calories sustainably for weight management")
        elif activity_lower == 'swimming':
            if any('joint' in condition.get('condition', '').lower() for condition in health_conditions):
                explanations.append("provides full-body exercise without joint stress")
            if any('blood sugar' in trend.get('test_name', '').lower() or 'glucose' in trend.get('test_name', '').lower() for trend in negative_trends):
                explanations.append("improves insulin sensitivity for blood sugar control")
        elif activity_lower == 'meditation':
            if any('stress' in trend.get('test_name', '').lower() or 'anxiety' in trend.get('test_name', '').lower() for trend in negative_trends):
                explanations.append("directly reduces stress hormones and calms your nervous system")
            if any('blood pressure' in trend.get('test_name', '').lower() for trend in negative_trends):
                explanations.append("lowers blood pressure through stress reduction")
        elif activity_lower == 'yoga':
            if any('stress' in trend.get('test_name', '').lower() or 'anxiety' in trend.get('test_name', '').lower() for trend in negative_trends):
                explanations.append("combines movement with mindfulness for stress relief")
            if any('flexibility' in condition.get('condition', '').lower() or 'back' in condition.get('condition', '').lower() for condition in health_conditions):
                explanations.append("improves flexibility and posture")
        
        # Combine explanations
        if explanations:
            if len(explanations) == 1:
                return explanations[0]
            elif len(explanations) == 2:
                return f"{explanations[0]} and {explanations[1]}"
            else:
                return f"{', '.join(explanations[:-1])}, and {explanations[-1]}"
        
        return ""
    
    @staticmethod
    def _activity_improves_metric(activity_name: str, metric_name: str) -> bool:
        """Check if an activity is known to improve a specific health metric"""
        activity_metric_mapping = {
            'walking': ['glucose', 'blood pressure', 'weight', 'cholesterol', 'stress'],
            'running': ['glucose', 'blood pressure', 'weight', 'cholesterol', 'cardiovascular'],
            'cycling': ['glucose', 'blood pressure', 'weight', 'cholesterol', 'joints'],
            'swimming': ['blood pressure', 'weight', 'joints', 'cardiovascular', 'stress'],
            'yoga': ['blood pressure', 'stress', 'flexibility', 'balance', 'anxiety'],
            'weightlifting': ['weight', 'bone density', 'metabolism', 'glucose', 'strength'],
            'tennis': ['glucose', 'blood pressure', 'weight', 'coordination'],
            'soccer': ['glucose', 'blood pressure', 'weight', 'endurance'],
            'hiking': ['blood pressure', 'weight', 'stress', 'cardiovascular'],
            'meditation': ['stress', 'blood pressure', 'sleep', 'anxiety', 'focus'],
            'dancing': ['glucose', 'blood pressure', 'weight', 'mood', 'coordination'],
            'pilates': ['back problems', 'posture', 'core strength'],
            'boxing': ['blood pressure', 'stress', 'weight'],
            'basketball': ['glucose', 'blood pressure', 'weight'],
            'volleyball': ['glucose', 'blood pressure', 'weight'],
            'golf': ['blood pressure', 'stress', 'weight'],
            'rowing': ['blood pressure', 'weight', 'back problems'],
            'elliptical': ['blood pressure', 'weight', 'joints'],
            'stair_climbing': ['blood pressure', 'weight', 'leg strength'],
            'jump_rope': ['glucose', 'blood pressure', 'weight'],
            'strength_training': ['weight', 'bone density', 'metabolism'],
            'cardio': ['glucose', 'blood pressure', 'weight', 'cholesterol'],
            'exercise': ['glucose', 'blood pressure', 'weight'],
            'workout': ['glucose', 'blood pressure', 'weight'],
            'training': ['glucose', 'blood pressure', 'weight']
        }
        
        relevant_metrics = activity_metric_mapping.get(activity_name.lower(), [])
        metric_lower = metric_name.lower()
        
        # Check if the metric is in the relevant list
        for relevant_metric in relevant_metrics:
            if relevant_metric in metric_lower or metric_lower in relevant_metric:
                return True
        
        return False