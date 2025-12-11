"""
Health Recommendation Service
Generates personalized health recommendations based on user activities and health data
"""
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple
from firebase_admin import firestore
from openai import OpenAI
import os
import json

client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))
db = firestore.client()

# Define suggestion keywords
suggestion_keywords = [
     'suggest activities', 'activity suggestions', 'what activities should i do',
            'need activity ideas', 'looking for activities', 'what activities to try', 'activity ideas',
            'new activities to try', 'try new activities', 'activity recommendations',
            'what exercise should i do', 'what workout should i do', 'exercise suggestions',
            'workout suggestions', 'fitness suggestions', 'physical activity suggestions'
]

class HealthRecommendationService:
    """Service for generating personalized health recommendations"""
    
    @staticmethod
    def generate_personalized_recommendations(user_id: str, analysis_period_days: int = 90) -> Dict:
        """
        Generate personalized health recommendations based on user data
        
        Args:
            user_id: User identifier
            analysis_period_days: Number of days to analyze (default 90)
            
        Returns:
            Dictionary containing recommendations and analysis
        """
        try:
            # Get user data
            health_actions = HealthRecommendationService._get_user_health_actions(user_id, analysis_period_days)
            lab_results = HealthRecommendationService._get_user_lab_results(user_id)
            activity_sessions = HealthRecommendationService._get_user_activity_sessions(user_id, analysis_period_days)
            
            if not health_actions and not activity_sessions:
                return {
                    'status': 'no_data',
                    'message': 'No health activities or exercise sessions found. Start tracking your activities to get personalized recommendations.'
                }
            
            # Analyze patterns and generate recommendations
            recommendations = HealthRecommendationService._analyze_and_generate_recommendations(
                health_actions, lab_results, activity_sessions
            )
            
            # Store recommendations in database
            HealthRecommendationService._store_recommendations(user_id, recommendations)
            
            return {
                'status': 'success',
                'recommendations': recommendations,
                'total_generated': len(recommendations),
                'analysis_period_days': analysis_period_days
            }
            
        except Exception as e:
            return {
                'status': 'error',
                'message': f'Failed to generate recommendations: {str(e)}'
            }
    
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
            return []
    
    @staticmethod
    def _get_user_lab_results(user_id: str) -> List[Dict]:
        """Get user's lab results"""
        try:
            lab_docs = db.collection('users').document(user_id).collection('labResults').stream()
            lab_results = []
            
            for doc in lab_docs:
                lab_data = doc.to_dict()
                if lab_data.get('testResults'):
                    lab_results.extend(lab_data['testResults'])
            
            return lab_results
        except Exception as e:
            return []
    
    @staticmethod
    def _get_user_activity_sessions(user_id: str, days: int) -> List[Dict]:
        """Get user's activity sessions from the last N days"""
        try:
            # First try to get activities with date filter
            start_date = datetime.now() - timedelta(days=days)
            
            try:
                sessions = db.collection('activity_sessions')\
                    .where('user_id', '==', user_id)\
                    .where('last_updated_at', '>=', start_date)\
                    .order_by('last_updated_at', direction=firestore.Query.DESCENDING)\
                    .stream()
                
                sessions_data = [session.to_dict() for session in sessions]
                
                # If we found sessions with date filter, return them
                if sessions_data:
                    return sessions_data
                    
            except Exception as date_filter_error:
                pass
            
            # If date filter failed or no results, get all activities for the user
            sessions = db.collection('activity_sessions')\
                .where('user_id', '==', user_id)\
                .stream()
            
            sessions_data = [session.to_dict() for session in sessions]
            
            return sessions_data
            
        except Exception as e:
            return []
    
    @staticmethod
    def _analyze_and_generate_recommendations(health_actions: List[Dict], lab_results: List[Dict], activity_sessions: List[Dict]) -> List[Dict]:
        """Analyze user data and generate personalized recommendations"""
        try:
            # Prepare data for AI analysis
            analysis_data = {
                'health_actions': health_actions,
                'lab_results': lab_results,
                'activity_sessions': activity_sessions,
                'analysis_summary': HealthRecommendationService._create_analysis_summary(health_actions, lab_results, activity_sessions)
            }
            
            # Generate recommendations using OpenAI
            prompt = HealthRecommendationService._create_recommendation_prompt(analysis_data)
            
            response = client.chat.completions.create(
                model="gpt-4",
                messages=[
                    {"role": "system", "content": "You are a health recommendation expert. Generate personalized, actionable health recommendations based on user data."},
                    {"role": "user", "content": prompt}
                ],
                temperature=0.7,
                max_tokens=2000
            )
            
            recommendations_text = response.choices[0].message.content
            
            # Parse and structure recommendations
            recommendations = HealthRecommendationService._parse_recommendations(recommendations_text, analysis_data)
            
            return recommendations
            
        except Exception as e:
            # Return fallback recommendations
            return HealthRecommendationService._generate_fallback_recommendations(health_actions, activity_sessions)
    
    @staticmethod
    def _create_analysis_summary(health_actions: List[Dict], lab_results: List[Dict], activity_sessions: List[Dict]) -> Dict:
        """Create a summary of user's health data for analysis"""
        summary = {
            'total_actions': len(health_actions),
            'total_lab_tests': len(lab_results),
            'total_activity_sessions': len(activity_sessions),
            'activity_patterns': {},
            'health_metrics': {},
            'lifestyle_factors': {}
        }
        
        # Analyze activity patterns
        activity_types = {}
        for action in health_actions:
            action_type = action.get('type', 'Unknown')
            if action_type not in activity_types:
                activity_types[action_type] = 0
            activity_types[action_type] += 1
        
        summary['activity_patterns'] = activity_types
        
        # Analyze exercise sessions
        exercise_sessions = [s for s in activity_sessions if s.get('activity_type') in ['exercise', 'workout', 'training']]
        if exercise_sessions:
            summary['exercise_frequency'] = len(exercise_sessions)
            summary['avg_session_duration'] = sum(s.get('duration', 0) for s in exercise_sessions) / len(exercise_sessions)
        
        # Analyze lab results
        for result in lab_results:
            test_name = result.get('name', 'Unknown')
            value = result.get('value', '')
            range_str = result.get('range', '')
            
            if test_name and value:
                summary['health_metrics'][test_name] = {
                    'value': value,
                    'range': range_str
                }
        
        return summary
    
    @staticmethod
    def _create_recommendation_prompt(analysis_data: Dict) -> str:
        """Create a prompt for generating recommendations"""
        summary = analysis_data['analysis_summary']
        
        prompt = f"""
        Based on the following user health data, generate 5-8 personalized health recommendations:

        USER DATA SUMMARY:
        - Total health actions tracked: {summary['total_actions']}
        - Lab tests available: {summary['total_lab_tests']}
        - Activity sessions: {summary['total_activity_sessions']}
        
        ACTIVITY PATTERNS:
        {json.dumps(summary['activity_patterns'], indent=2)}
        
        HEALTH METRICS:
        {json.dumps(summary['health_metrics'], indent=2)}
        
        EXERCISE DATA:
        - Exercise frequency: {summary.get('exercise_frequency', 0)} sessions
        - Average session duration: {summary.get('avg_session_duration', 0):.0f} minutes
        
        REQUIREMENTS:
        1. Generate 5-8 specific, actionable recommendations
        2. Each recommendation should include:
           - Title (clear and specific)
           - Category (Exercise, Nutrition, Sleep, Stress Management, Lifestyle, Medical)
           - Priority (High, Medium, Low)
           - Description (detailed explanation with specific actions)
           - Target health metrics (if applicable)
           - Reasoning (explain WHY this recommendation is important based on their specific health data)
        3. Base recommendations on the actual data provided
        4. Make recommendations specific and measurable
        5. Consider current activity patterns and health metrics
        6. Include reasoning that references their specific health conditions, lab results, or activity patterns
        
        FORMAT EACH RECOMMENDATION AS:
        TITLE: [Recommendation Title]
        CATEGORY: [Category]
        PRIORITY: [Priority Level]
        DESCRIPTION: [Detailed description with specific actions]
        TARGET_METRICS: [Health metrics this targets, if any]
        DATA_BASED: [true/false - whether this is based on actual user data]
        REASONING: [Explain why this recommendation is important based on their specific health data, lab results, or activity patterns]
        
        Separate each recommendation with "---"
        
        IMPORTANT: The REASONING field should explain how this recommendation specifically addresses their health data. For example:
        - "This could help improve your cholesterol levels based on your current lipid profile"
        - "This addresses your blood sugar concerns shown in your lab results"
        - "This builds on your current swimming and yoga activities for better cardiovascular health"
        """
        
        return prompt
    
    @staticmethod
    def _parse_recommendations(recommendations_text: str, analysis_data: Dict) -> List[Dict]:
        """Parse AI-generated recommendations into structured format"""
        try:
            recommendations = []
            sections = recommendations_text.split('---')
            
            for section in sections:
                if not section.strip():
                    continue
                
                lines = section.strip().split('\n')
                recommendation = {
                    'id': f"rec_{len(recommendations) + 1}",
                    'title': '',
                    'category': '',
                    'priority': 'medium',
                    'description': '',
                    'target_metrics': [],
                    'data_based': False,
                    'reasoning': '',
                    'created_at': datetime.now().isoformat(),
                    'rating': None,
                    'rating_comment': None
                }
                
                for line in lines:
                    line = line.strip()
                    if line.startswith('TITLE:'):
                        recommendation['title'] = line.replace('TITLE:', '').strip()
                    elif line.startswith('CATEGORY:'):
                        recommendation['category'] = line.replace('CATEGORY:', '').strip().lower()
                    elif line.startswith('PRIORITY:'):
                        recommendation['priority'] = line.replace('PRIORITY:', '').strip().lower()
                    elif line.startswith('DESCRIPTION:'):
                        recommendation['description'] = line.replace('DESCRIPTION:', '').strip()
                    elif line.startswith('TARGET_METRICS:'):
                        metrics = line.replace('TARGET_METRICS:', '').strip()
                        if metrics and metrics != 'None':
                            recommendation['target_metrics'] = [m.strip() for m in metrics.split(',')]
                    elif line.startswith('DATA_BASED:'):
                        data_based = line.replace('DATA_BASED:', '').strip().lower()
                        recommendation['data_based'] = data_based == 'true'
                    elif line.startswith('REASONING:'):
                        recommendation['reasoning'] = line.replace('REASONING:', '').strip()
                
                if recommendation['title'] and recommendation['description']:
                    recommendations.append(recommendation)
            
            return recommendations
            
        except Exception as e:
            return HealthRecommendationService._generate_fallback_recommendations(
                analysis_data.get('health_actions', []), 
                analysis_data.get('activity_sessions', [])
            )
    
    @staticmethod
    def _generate_fallback_recommendations(health_actions: List[Dict], activity_sessions: List[Dict]) -> List[Dict]:
        """Generate fallback recommendations when AI analysis fails"""
        recommendations = []
        
        # Analyze available data for reasoning
        has_activities = len(activity_sessions) > 0
        activity_types = [session.get('activity_type', '') for session in activity_sessions]
        
        # Exercise recommendations
        if not any('exercise' in str(action).lower() for action in health_actions):
            reasoning = "This builds on your current fitness routine" if has_activities else "Regular exercise is fundamental for overall health"
            recommendations.append({
                'id': 'rec_1',
                'title': 'Start Regular Exercise Routine',
                'category': 'exercise',
                'priority': 'high',
                'description': 'Begin with 30 minutes of moderate exercise 3-5 times per week. Start with walking, swimming, or cycling.',
                'target_metrics': ['cardiovascular health', 'weight management'],
                'data_based': has_activities,
                'reasoning': reasoning,
                'created_at': datetime.now().isoformat(),
                'rating': None,
                'rating_comment': None
            })
        
        # Sleep recommendations
        if not any('sleep' in str(action).lower() for action in health_actions):
            reasoning = "Quality sleep supports your active lifestyle" if has_activities else "Good sleep is essential for health and recovery"
            recommendations.append({
                'id': 'rec_2',
                'title': 'Improve Sleep Quality',
                'category': 'sleep',
                'priority': 'high',
                'description': 'Aim for 7-9 hours of quality sleep. Establish a consistent bedtime routine and create a sleep-friendly environment.',
                'target_metrics': ['energy levels', 'mood', 'immune function'],
                'data_based': has_activities,
                'reasoning': reasoning,
                'created_at': datetime.now().isoformat(),
                'rating': None,
                'rating_comment': None
            })
        
        # Nutrition recommendations
        if not any('meal' in str(action).lower() or 'diet' in str(action).lower() for action in health_actions):
            reasoning = "Proper nutrition fuels your active lifestyle" if has_activities else "Balanced nutrition supports overall health"
            recommendations.append({
                'id': 'rec_3',
                'title': 'Track Your Nutrition',
                'category': 'nutrition',
                'priority': 'medium',
                'description': 'Start tracking your meals and hydration. Focus on balanced nutrition with plenty of fruits, vegetables, and lean proteins.',
                'target_metrics': ['energy levels', 'weight management'],
                'data_based': has_activities,
                'reasoning': reasoning,
                'created_at': datetime.now().isoformat(),
                'rating': None,
                'rating_comment': None
            })
        
        return recommendations
    
    @staticmethod
    def _store_recommendations(user_id: str, recommendations: List[Dict]):
        """Store recommendations in the database"""
        try:
            for recommendation in recommendations:
                doc_ref = db.collection('users').document(user_id).collection('recommendations').document()
                recommendation['id'] = doc_ref.id
                doc_ref.set(recommendation)
                
        except Exception as e:
            pass
    
    @staticmethod
    def get_user_recommendations(user_id: str) -> Dict:
        """Get all recommendations for a user"""
        try:
            recommendations = db.collection('users').document(user_id).collection('recommendations')\
                .order_by('created_at', direction=firestore.Query.DESCENDING)\
                .stream()
            
            return {
                'status': 'success',
                'recommendations': [rec.to_dict() for rec in recommendations]
            }
            
        except Exception as e:
            return {
                'status': 'error',
                'message': f'Failed to get recommendations: {str(e)}'
            }
    
    @staticmethod
    def rate_recommendation(recommendation_id: str, user_id: str, rating: int, comment: str = None) -> Dict:
        """Rate a recommendation"""
        try:
            doc_ref = db.collection('users').document(user_id).collection('recommendations').document(recommendation_id)
            doc = doc_ref.get()
            
            if not doc.exists:
                return {
                    'status': 'error',
                    'message': 'Recommendation not found'
                }
            
            doc_ref.update({
                'rating': rating,
                'rating_comment': comment,
                'rated_at': datetime.now().isoformat()
            })
            
            return {
                'status': 'success',
                'message': 'Rating submitted successfully'
            }
            
        except Exception as e:
            # logger.error(f"Error rating recommendation: {str(e)}")
            return {
                'status': 'error',
                'message': f'Failed to submit rating: {str(e)}'
            }
    
    @staticmethod
    def get_recommendation_insights(user_id: str) -> Dict:
        """Get insights and statistics about user's recommendations"""
        try:
            recommendations = db.collection('users').document(user_id).collection('recommendations').stream()
            recs = [rec.to_dict() for rec in recommendations]
            
            if not recs:
                return {
                    'status': 'no_data',
                    'message': 'No recommendations found'
                }
            
            # Calculate statistics
            total_recommendations = len(recs)
            rated_recommendations = len([r for r in recs if r.get('rating') is not None])
            active_recommendations = len([r for r in recs if r.get('rating') is None])
            
            # Calculate average rating
            ratings = [r.get('rating') for r in recs if r.get('rating') is not None]
            average_rating = sum(ratings) / len(ratings) if ratings else 0
            
            # Category distribution
            categories = {}
            for rec in recs:
                category = rec.get('category', 'unknown')
                if category not in categories:
                    categories[category] = 0
                categories[category] += 1
            
            # Priority distribution
            priorities = {}
            for rec in recs:
                priority = rec.get('priority', 'medium')
                if priority not in priorities:
                    priorities[priority] = 0
                priorities[priority] += 1
            
            # Generate insights
            insights = []
            if rated_recommendations > 0:
                insights.append(f"You've rated {rated_recommendations} recommendations with an average rating of {average_rating:.1f} stars.")
            
            if active_recommendations > 0:
                insights.append(f"You have {active_recommendations} active recommendations to review.")
            
            most_common_category = max(categories.items(), key=lambda x: x[1])[0] if categories else None
            if most_common_category:
                insights.append(f"Most recommendations focus on {most_common_category.title()} improvements.")
            
            return {
                'status': 'success',
                'insights': {
                    'stats': {
                        'total_recommendations': total_recommendations,
                        'active_recommendations': active_recommendations,
                        'rated_recommendations': rated_recommendations,
                        'average_rating': average_rating
                    },
                    'categories': categories,
                    'priorities': priorities,
                    'insights': insights
                }
            }
            
        except Exception as e:
            # logger.error(f"Error getting recommendation insights: {str(e)}")
            return {
                'status': 'error',
                'message': f'Failed to get insights: {str(e)}'
            } 