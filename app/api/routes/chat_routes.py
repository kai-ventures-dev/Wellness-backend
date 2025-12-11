from flask import Blueprint, request, jsonify, Response
import logging
from firebase_admin import firestore, auth
from openai import OpenAI
import os
import json
import re
import requests
from .helper_functions import check_prompt_safety
from .models.chat_models import ChatSession
from datetime import datetime, timezone
from app.utils.activity_detector import ActivityDetector
from app.utils.lifestyle_detector import LifestyleDetector
from app.api.routes.models.activity_models import ActivitySession
from app.api.routes.models.lifestyle_models import LifestyleSession
from app.utils.lab_analyzer.lab_analyzer_m import lab_analyzer

# Import the HealthImpactAnalyzer
try:
    from app.services.health_impact_analyzer import HealthImpactAnalyzer
    HEALTH_ANALYZER_AVAILABLE = True
except ImportError as e:
    HEALTH_ANALYZER_AVAILABLE = False
    print(f"Warning: HealthImpactAnalyzer service not available: {e}")

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Define global keywords
suggestion_keywords = [
    'suggest activities', 'activity suggestions', 'what activities should i do',
    'need activity ideas', 'looking for activities', 'what activities to try', 'activity ideas',
    'new activities to try', 'try new activities', 'activity recommendations',
    'what exercise should i do', 'what workout should i do', 'exercise suggestions',
    'workout suggestions', 'fitness suggestions', 'physical activity suggestions'
]

def handle_health_recommendation_request(user_id, user_message, session_id, medical_context):
    """Handle health recommendation requests - shared between chat endpoints"""
    # Recommendation keywords - defined once
    recommendation_keywords = [
        'health recommendation', 'health recommendations', 'personalized recommendation', 'personalized recommendations',
        'health advice', 'medical recommendation', 'medical recommendations', 
        'what should i do for my health', 'health tips', 'medical advice', 'health guidance',
        'recommendation based on my health', 'recommendations based on my data', 'health optimization',
        'improve my health', 'health improvement', 'health optimization suggestions',
        'how to improve my health', 'ways to improve health', 'health improvement tips',
        'better health', 'healthier lifestyle', 'health optimization', 'health enhancement',
        'health goals', 'health plan', 'health strategy', ' some recommendations based on my health and activities', 'health routine',
        'suggestions based on my activity and health', 'suggestions based on my activities and health',
        'recommendations based on my activity and health', 'recommendations based on my activities and health',
        'some recommendations based on my activity and health', 'some recommendations based on my activities and health',
        'some suggestions based on my activity and health',' some suggestions based on my health and activities',
        'some suggestions based on my activities and health'
    ]
    
    message_clean = user_message.strip().lower()
    is_recommendation_request = any(keyword in message_clean for keyword in recommendation_keywords)
    
    if not is_recommendation_request:
        return None
    
    try:
        # Import the recommendation service
        from app.services.health_recommendation_service import HealthRecommendationService
        
        # Generate personalized recommendations
        result = HealthRecommendationService.generate_personalized_recommendations(user_id, 90)
        
        if result['status'] == 'success':
            recommendations = result.get('recommendations', [])
            
            if recommendations:
                response_text = "Here are your personalized health recommendations based on your health data and activities:\n\n"
                
                for i, rec in enumerate(recommendations, 1):
                    priority_emoji = "🔴" if rec.get('priority') == 'high' else "🟡" if rec.get('priority') == 'medium' else "🟢"
                    data_based_indicator = "" if rec.get('data_based') else ""
                    
                    response_text += f"{i}.  {priority_emoji} {rec.get('title', 'Untitled')}\n"
                    response_text += f"   • Category: {rec.get('category', 'Unknown').title()}\n"
                    response_text += f"   • Priority: {rec.get('priority', 'medium').title()}\n"
                    response_text += f"   • {data_based_indicator}{rec.get('description', 'No description available')}\n"
                    
                    # Add reasoning if available
                    if rec.get('reasoning'):
                        response_text += f"Why this matters: {rec.get('reasoning')}\n"
                    
                    response_text += "\n"
                
                response_text += "You can rate these recommendations to help improve future suggestions."
                
                chat_message = {
                    'timestamp': firestore.SERVER_TIMESTAMP,
                    'userMessage': user_message,
                    'assistantResponse': response_text,
                    'userId': user_id,
                    'hasDocuments': bool(medical_context) if 'medical_context' in locals() else False,
                    'sessionId': session_id,
                    'isRecommendationRequest': True
                }
                ChatSession.add_message(session_id, chat_message)
                return {'content': response_text, 'done': True, 'session_id': session_id}
            
            else:
                # AI returned success but no recommendations - check if user has activity data
                has_activity_sessions = any(db.collection('users').document(user_id).collection('activity_sessions').limit(1).stream())
                
                if has_activity_sessions:
                    # User has activities but AI failed to generate recommendations - provide fallback
                    response_text = "I can see you have activity data! Let me provide you with some general health recommendations based on your activities:\n\n"
                    
                    # Get actual activity data for better fallback recommendations
                    try:
                        from app.api.routes.models.activity_models import ActivitySession
                        activity_sessions_data = ActivitySession.get_user_sessions(user_id)
                    except:
                        activity_sessions_data = []
                    
                    # Generate fallback recommendations using the service with actual data
                    fallback_recs = HealthRecommendationService._generate_fallback_recommendations(
                        [], activity_sessions_data
                    )
                    
                    for i, rec in enumerate(fallback_recs, 1):
                        priority_emoji = "🔴" if rec.get('priority') == 'high' else "🟡" if rec.get('priority') == 'medium' else "🟢"
                        
                        response_text += f"{i}.{priority_emoji} {rec.get('title', 'Untitled')} \n"
                        response_text += f"   • Category: {rec.get('category', 'Unknown').title()}\n"
                        response_text += f"   • Priority: {rec.get('priority', 'medium').title()}\n"
                        response_text += f"   • {rec.get('description', 'No description available')}\n"
                        
                        # Add reasoning if available
                        if rec.get('reasoning'):
                            response_text += f"Why this matters: {rec.get('reasoning')}\n"
                        
                        response_text += "\n"
                    
                    response_text += "These recommendations will become more personalized as you provide more health data!"
                    
                else:
                    # No activity data at all - ask for both activities and documents
                    response_text = "I'd love to provide you with personalized health recommendations! To give you the most relevant advice, I need to understand your current health situation better.\n\n"
                    
                    response_text += "Start Tracking Your Activities:\n"
                    response_text += "• Log your exercise sessions, sleep patterns, and meals\n"
                    response_text += "• Use the Health Tracking page to record daily activities\n"
                    response_text += "• Tell me about your activities in our chat\n\n"
                    
                    response_text += "Upload Your Health Documents:\n"
                    response_text += "• Lab results and blood work\n"
                    response_text += "• Medical reports and health records\n"
                    response_text += "• Any recent health assessments\n\n"
                    
                    response_text += "General Health Tips for Now:\n"
                    response_text += "• Aim for 150 minutes of moderate exercise per week\n"
                    response_text += "• Get 7-9 hours of quality sleep each night\n"
                    response_text += "• Eat a balanced diet with plenty of fruits and vegetables\n"
                    response_text += "• Stay hydrated by drinking water throughout the day\n"
                    response_text += "• Manage stress through relaxation techniques\n\n"
                    
                    response_text += "Once you start tracking activities and upload your health documents, I can provide much more personalized recommendations!"
                
                chat_message = {
                    'timestamp': firestore.SERVER_TIMESTAMP,
                    'userMessage': user_message,
                    'assistantResponse': response_text,
                    'userId': user_id,
                    'hasDocuments': bool(medical_context) if 'medical_context' in locals() else False,
                    'sessionId': session_id,
                    'isRecommendationRequest': True
                }
                ChatSession.add_message(session_id, chat_message)
                return {'content': response_text, 'done': True, 'session_id': session_id}
        
        elif result['status'] == 'no_data':
            # No data available - provide guidance
            response_text = "I'd love to provide you with personalized health recommendations! To give you the most relevant advice, I need to understand your current health situation better.\n\n"
            
            response_text += "Start Tracking Your Activities:\n"
            response_text += "• Log your exercise sessions, sleep patterns, and meals\n"
            response_text += "• Use the Health Tracking page to record daily activities\n"
            response_text += "• Tell me about your activities in our chat\n\n"
            
            response_text += "Upload Your Health Documents:\n"
            response_text += "• Lab results and blood work\n"
            response_text += "• Medical reports and health records\n"
            response_text += "• Any recent health assessments\n\n"
            
            response_text += "General Health Tips for Now:\n"
            response_text += "• Aim for 150 minutes of moderate exercise per week\n"
            response_text += "• Get 7-9 hours of quality sleep each night\n"
            response_text += "• Eat a balanced diet with plenty of fruits and vegetables\n"
            response_text += "• Stay hydrated by drinking water throughout the day\n"
            response_text += "• Manage stress through relaxation techniques\n\n"
            
            response_text += "Once you start tracking activities and upload your health documents, I can provide much more personalized recommendations!"
            
            chat_message = {
                'timestamp': firestore.SERVER_TIMESTAMP,
                'userMessage': user_message,
                'assistantResponse': response_text,
                'userId': user_id,
                'hasDocuments': bool(medical_context) if 'medical_context' in locals() else False,
                'sessionId': session_id,
                'isRecommendationRequest': True
            }
            ChatSession.add_message(session_id, chat_message)
            return {'content': response_text, 'done': True, 'session_id': session_id}
        
        else:
            # Error occurred
            error_response = f"I encountered an error while generating recommendations: {result.get('message', 'Unknown error')}"
            
            chat_message = {
                'timestamp': firestore.SERVER_TIMESTAMP,
                'userMessage': user_message,
                'assistantResponse': error_response,
                'userId': user_id,
                'hasDocuments': bool(medical_context) if 'medical_context' in locals() else False,
                'sessionId': session_id,
                'isRecommendationRequest': True
            }
            ChatSession.add_message(session_id, chat_message)
            return {'content': error_response, 'done': True, 'session_id': session_id}
            
    except Exception as e:
        logger.error(f"Error in health recommendation generation: {str(e)}")
        error_response = "I encountered an error while generating health recommendations. Please try again!"
        
        chat_message = {
            'timestamp': firestore.SERVER_TIMESTAMP,
            'userMessage': user_message,
            'assistantResponse': error_response,
            'userId': user_id,
            'hasDocuments': bool(medical_context) if 'medical_context' in locals() else False,
            'sessionId': session_id,
            'isRecommendationRequest': True
        }
        ChatSession.add_message(session_id, chat_message)
        return {'content': error_response, 'done': True, 'session_id': session_id}

def handle_activity_effectiveness_request(user_id, user_message, session_id, medical_context):
    """Handle activity effectiveness requests - shared between chat endpoints"""
    effectiveness_keywords = [
        'what is the most effective activity for my health','which is the most effective activity for my health',
        'which activities are most effective', 'most effective activities', 'activity effectiveness',
        'what activities work best', 'best activities for my health', 'most beneficial activities',
        'effective activities', 'activities that work', 'which activities help most',
        'what activities are best', 'best activities', 'most helpful activities','rate my activities',
        'activities effectiveness', 'effectiveness of activities', 'activity impact effectiveness',
        'what activities should i do','need activity ideas', 'looking for activities', 'what activities to try'
    ]
    message_clean = user_message.strip().lower()
    is_effectiveness_request = any(keyword in message_clean for keyword in effectiveness_keywords)
    if not is_effectiveness_request:
        return None
    
    try:
        # Import the effectiveness analyzer
        from app.services.activity_effectiveness_analyzer import ActivityEffectivenessAnalyzer
        
        # Generate effectiveness analysis
        result = ActivityEffectivenessAnalyzer.analyze_activity_effectiveness(user_id, 90)
        
        if result['status'] == 'success':
            effectiveness_scores = result.get('effectiveness_scores', {})
            
            if effectiveness_scores:
                response_text = "Here are your most effective activities based on your health data:\n\n"
                
                # Show all activities with their scores
                for i, (activity, data) in enumerate(effectiveness_scores.items(), 1):
                    score = data['score']
                    reasoning = data['reasoning']
                    
                    # Add emoji based on score
                    if score >= 80:
                        emoji = "🟢"
                    elif score >= 60:
                        emoji = "🟡"
                    elif score >= 40:
                        emoji = "🟠"
                    else:
                        emoji = "🔴"
                    
                    response_text += f"{i}. {emoji} {activity.title()}: {score}/100\n"
                    response_text += f"   {reasoning}\n\n"
                
                # Add insights
                if result.get('insights'):
                    response_text += "Key Insights:\n"
                    for insight in result['insights']:
                        response_text += f"• {insight}\n"
                
                chat_message = {
                    'timestamp': firestore.SERVER_TIMESTAMP,
                    'userMessage': user_message,
                    'assistantResponse': response_text,
                    'userId': user_id,
                    'hasDocuments': bool(medical_context) if 'medical_context' in locals() else False,
                    'sessionId': session_id,
                    'isEffectivenessRequest': True
                }
                ChatSession.add_message(session_id, chat_message)
                return {'content': response_text, 'done': True, 'session_id': session_id}
            
            else:
                # No activities found
                response_text = "I couldn't find any activities to analyze for effectiveness. Please start tracking your activities first."
                
                chat_message = {
                    'timestamp': firestore.SERVER_TIMESTAMP,
                    'userMessage': user_message,
                    'assistantResponse': response_text,
                    'userId': user_id,
                    'hasDocuments': bool(medical_context) if 'medical_context' in locals() else False,
                    'sessionId': session_id,
                    'isEffectivenessRequest': True
                }
                ChatSession.add_message(session_id, chat_message)
                return {'content': response_text, 'done': True, 'session_id': session_id}
        
        elif result['status'] == 'no_activities':
            # No activities found
            response_text = "I don't see any activity data yet. To analyze which activities are most effective for your health, please:\n\n"
            response_text += "• Start tracking your activities\n"
            response_text += "• Tell me about your activities in our chat\n"
            response_text += "Once you have activity data, I can analyze which activities work best for your specific health profile!"
            
            chat_message = {
                'timestamp': firestore.SERVER_TIMESTAMP,
                'userMessage': user_message,
                'assistantResponse': response_text,
                'userId': user_id,
                'hasDocuments': bool(medical_context) if 'medical_context' in locals() else False,
                'sessionId': session_id,
                'isEffectivenessRequest': True
            }
            ChatSession.add_message(session_id, chat_message)
            return {'content': response_text, 'done': True, 'session_id': session_id}
        
        elif result['status'] == 'no_health_data':
            # No health data found
            response_text = "I'd love to analyze which activities are most effective for your health! However, I don't see any medical documents uploaded yet.\n\n"
            response_text += "To provide personalized activity effectiveness analysis, please upload your:\n"
            response_text += "• Lab results and blood work\n"
            response_text += "• Medical reports and health records\n"
            response_text += "• Any recent health assessments\n\n"
            response_text += "Once you upload these documents, I can analyze which activities work best for your specific health conditions and metrics!"
            
            chat_message = {
                'timestamp': firestore.SERVER_TIMESTAMP,
                'userMessage': user_message,
                'assistantResponse': response_text,
                'userId': user_id,
                'hasDocuments': bool(medical_context) if 'medical_context' in locals() else False,
                'sessionId': session_id,
                'isEffectivenessRequest': True
            }
            ChatSession.add_message(session_id, chat_message)
            return {'content': response_text, 'done': True, 'session_id': session_id}
        
        else:
            # Error occurred
            error_response = f"I encountered an error while analyzing activity effectiveness"
            
            chat_message = {
                'timestamp': firestore.SERVER_TIMESTAMP,
                'userMessage': user_message,
                'assistantResponse': error_response,
                'userId': user_id,
                'hasDocuments': bool(medical_context) if 'medical_context' in locals() else False,
                'sessionId': session_id,
                'isEffectivenessRequest': True
            }
            ChatSession.add_message(session_id, chat_message)
            return {'content': error_response, 'done': True, 'session_id': session_id}
            
    except Exception as e:
        logger.error(f"Error in activity effectiveness analysis: {str(e)}")
        error_response = "I encountered an error while analyzing activity effectiveness. Please try again!"
        
        chat_message = {
            'timestamp': firestore.SERVER_TIMESTAMP,
            'userMessage': user_message,
            'assistantResponse': error_response,
            'userId': user_id,
            'hasDocuments': bool(medical_context) if 'medical_context' in locals() else False,
            'sessionId': session_id,
            'isEffectivenessRequest': True
        }
        ChatSession.add_message(session_id, chat_message)
        return {'content': error_response, 'done': True, 'session_id': session_id}

def handle_health_improvement_request(user_id, user_message, session_id, medical_context):
    """Handle health improvement tracking requests - shared between chat endpoints"""
    improvement_keywords = [
        'are my activities improving my health', 'health improvements', 'am i getting better',
        'health progress', 'activity progress', 'health trends', 'improvement tracking',
        'health changes', 'activity effectiveness', 'health outcomes', 'progress report',
        'health improvement', 'activity results', 'health benefits', 
        'health tracking', 'activity tracking', 'health monitoring', 'activity monitoring',
        'health analysis', 'activity analysis', 'health assessment', 'activity assessment'
    ]
    message_clean = user_message.strip().lower()
    is_improvement_request = any(keyword in message_clean for keyword in improvement_keywords)
    if not is_improvement_request:
        return None
    
    try:
        # Import the effectiveness analyzer
        from app.services.activity_effectiveness_analyzer import ActivityEffectivenessAnalyzer
        
        # Generate health improvement analysis
        result = ActivityEffectivenessAnalyzer.track_health_improvements(user_id, 90)
        
        if result['status'] == 'success':
            natural_analysis = result.get('natural_analysis', {})
            natural_response = natural_analysis.get('natural_response', '')
            health_trends = result.get('health_trends', {})
            recommendations = natural_analysis.get('recommendations', [])
            
            if natural_response:
                response_text = natural_response
                
                # Note: Removed technical health trends summary to keep response natural and conversational
                
                # Add recommendations if available
                if recommendations:
                    response_text += "\n\n💡 Recommended Activities:"
                    for i, rec in enumerate(recommendations[:3], 1):
                        response_text += f"\n{i}. {rec['activity'].title()}: {rec['reason']}"
                        if rec.get('benefits'):
                            response_text += f"\n   • {rec['benefits']}"
                        if rec.get('target_improvement'):
                            response_text += f"\n   • Targets: {rec['target_improvement']}"
                        if rec.get('frequency'):
                            response_text += f"\n   • Frequency: {rec['frequency']}"
                        response_text += "\n"
                
                chat_message = {
                    'timestamp': firestore.SERVER_TIMESTAMP,
                    'userMessage': user_message,
                    'assistantResponse': response_text,
                    'userId': user_id,
                    'hasDocuments': bool(medical_context) if 'medical_context' in locals() else False,
                    'sessionId': session_id,
                    'isImprovementRequest': True
                }
                ChatSession.add_message(session_id, chat_message)
                return {'content': response_text, 'done': True, 'session_id': session_id}
            
            else:
                # No analysis available
                response_text = "I couldn't analyze your health improvements at this time. Please ensure you have uploaded medical documents and tracked some activities."
                
                chat_message = {
                    'timestamp': firestore.SERVER_TIMESTAMP,
                    'userMessage': user_message,
                    'assistantResponse': response_text,
                    'userId': user_id,
                    'hasDocuments': bool(medical_context) if 'medical_context' in locals() else False,
                    'sessionId': session_id,
                    'isImprovementRequest': True
                }
                ChatSession.add_message(session_id, chat_message)
                return {'content': response_text, 'done': True, 'session_id': session_id}
        
        elif result['status'] == 'no_activities':
            # No activities found
            response_text = "I don't see any activity data yet. To analyze whether your activities are improving your health, please:\n\n"
            response_text += "• Start tracking your activities\n"
            response_text += "• Tell me about your activities in our chat\n"
            response_text += "• Upload your medical documents for comparison\n"
            response_text += "Once you have activity data and health documents, I can analyze the correlation between your activities and health improvements!"
            
            chat_message = {
                'timestamp': firestore.SERVER_TIMESTAMP,
                'userMessage': user_message,
                'assistantResponse': response_text,
                'userId': user_id,
                'hasDocuments': bool(medical_context) if 'medical_context' in locals() else False,
                'sessionId': session_id,
                'isImprovementRequest': True
            }
            ChatSession.add_message(session_id, chat_message)
            return {'content': response_text, 'done': True, 'session_id': session_id}
        
        elif result['status'] == 'no_health_data':
            # No health data found
            response_text = "I'd love to analyze whether your activities are improving your health! However, I don't see any medical documents uploaded yet.\n\n"
            response_text += "To provide health improvement analysis, please upload your:\n"
            response_text += "• Lab results and blood work\n"
            response_text += "• Medical reports and health records\n"
            response_text += "• Any recent health assessments\n\n"
            response_text += "Once you upload these documents, I can track how your activities correlate with changes in your health metrics!"
            
            chat_message = {
                'timestamp': firestore.SERVER_TIMESTAMP,
                'userMessage': user_message,
                'assistantResponse': response_text,
                'userId': user_id,
                'hasDocuments': bool(medical_context) if 'medical_context' in locals() else False,
                'sessionId': session_id,
                'isImprovementRequest': True
            }
            ChatSession.add_message(session_id, chat_message)
            return {'content': response_text, 'done': True, 'session_id': session_id}
        
        else:
            # Error occurred
            error_response = f"I encountered an error while analyzing health improvements"
            
            chat_message = {
                'timestamp': firestore.SERVER_TIMESTAMP,
                'userMessage': user_message,
                'assistantResponse': error_response,
                'userId': user_id,
                'hasDocuments': bool(medical_context) if 'medical_context' in locals() else False,
                'sessionId': session_id,
                'isImprovementRequest': True
            }
            ChatSession.add_message(session_id, chat_message)
            return {'content': error_response, 'done': True, 'session_id': session_id}
            
    except Exception as e:
        logger.error(f"Error in health improvement analysis: {str(e)}")
        error_response = "I encountered an error while analyzing health improvements. Please try again!"
        
        chat_message = {
            'timestamp': firestore.SERVER_TIMESTAMP,
            'userMessage': user_message,
            'assistantResponse': error_response,
            'userId': user_id,
            'hasDocuments': bool(medical_context) if 'medical_context' in locals() else False,
            'sessionId': session_id,
            'isImprovementRequest': True
        }
        ChatSession.add_message(session_id, chat_message)
        return {'content': error_response, 'done': True, 'session_id': session_id}

client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))

db = firestore.client()

chat_blueprint = Blueprint('chat', __name__)

@chat_blueprint.route('/chat/<user_id>', methods=['POST'])
def chat_with_assistant(user_id):
    logger.info(f"[ENDPOINT DEBUG] /chat/{user_id} endpoint called")
    print(f"DEBUG: Chat endpoint called for user {user_id}")
    try:

        
        # Get request data
        data = request.get_json()
        if not data:
            return jsonify({'error': 'No JSON data provided'}), 400
        
        user_message = data.get('message', '')
        session_id = data.get('session_id', '')
        print(f"DEBUG: User message: {user_message}")
        

        
        # Verify authorization
        authorization = request.headers.get('Authorization')
        if not authorization or not authorization.startswith('Bearer '):
            logger.error("No valid authorization header")
            return jsonify({'error': 'No valid authorization header'}), 401

        token = authorization.split(' ')[1]
        try:
            decoded_token = auth.verify_id_token(token)
            if decoded_token['uid'] != user_id:
                logger.error("User ID mismatch")
                return jsonify({'error': 'User ID mismatch'}), 403
        except Exception as e:
            logger.error(f"Invalid token: {str(e)}")
            return jsonify({'error': f'Invalid token: {str(e)}'}), 401

        # Get request data
        data = request.json
        logger.info(f"Request data: {data}")
        
        user_message = data.get('message')
        # logger.info(f"[DIAGNOSTIC] User message: {user_message}")
        has_documents = data.get('has_documents', False)
        session_id = data.get('session_id')
        
        if not user_message:
            logger.error("No message provided")
            return jsonify({'error': 'No message provided'}), 400

        # Create new session if not provided
        if not session_id:
            session_id = ChatSession.create_session(user_id)
            logger.info(f"Created new chat session: {session_id}")
        else:
            # Verify session exists and belongs to user
            session = ChatSession.get_session(session_id)
            if not session or session['user_id'] != user_id:
                logger.error("Invalid session ID or unauthorized access")
                return jsonify({'error': 'Invalid session ID'}), 403

        # Check prompt safety
        is_safe, warning_message, sanitized_message = check_prompt_safety(user_message)
        if not is_safe:
            def generate_warning():
                warning_response = {
                    'content': (
                        "I apologize, but I cannot process that request. As a medical AI assistant, "
                        "I must adhere to strict ethical guidelines and safety protocols.\n\n"
                        f"{warning_message}\n\n"
                        "If you have a legitimate medical question, please feel free to rephrase it "
                        "and I'll be happy to help within my ethical guidelines."
                    )
                }
                yield f"data: {json.dumps(warning_response)}\n\n"
                
                # Save the warning interaction to chat session
                chat_message = {
                    'timestamp': firestore.SERVER_TIMESTAMP,
                    'userMessage': user_message,
                    'assistantResponse': warning_response['content'],
                    'userId': user_id,
                    'hasDocuments': bool(medical_context) if 'medical_context' in locals() else False,
                    'isWarning': True
                }
                
                ChatSession.add_message(session_id, chat_message)
                yield f"data: {json.dumps({'done': True})}\n\n"
            #yield is like return but for generator it sends values one at a time 
            #generator is a function which uses yield
            #this dumps function is used to convert the python dictionary to a json string
            return Response(generate_warning(), mimetype='text/event-stream')

        # Continue with the rest of the function using sanitized_message
        user_message = sanitized_message

        # Check if user is requesting a graph/chart visualization
        graph_keywords = ['graph', 'chart', 'visualization', 'visual', 'plot']
        is_graph_request = any(keyword in user_message.lower() for keyword in graph_keywords)
        
        # print(f"DEBUG: User message: '{user_message}'")
        # print(f"DEBUG: Graph keywords: {graph_keywords}")
        # print(f"DEBUG: Is graph request: {is_graph_request}")
        
        if is_graph_request:
            # print(f"DEBUG: Graph request detected for user {user_id}")
            try:
                # Get the most recent documents with lab data instead of using lab-results endpoint
                docs_ref = db.collection('users').document(user_id).collection('documents')\
                    .order_by('uploadDate', direction=firestore.Query.DESCENDING).limit(2)
                
                docs = docs_ref.get()
                test_results = []
                
                for doc in docs:
                    doc_data = doc.to_dict()
                    if doc_data.get('extractedText'):
                        # Parse lab results from the extracted text
                        # You can use the same lab analyzer to extract test results
                        analysis_result = lab_analyzer.analyze_text(doc_data['extractedText'])
                        if analysis_result.get("status") == "success":
                            new_lab_data = analysis_result.get("analysis", {})
                            test_results.extend(new_lab_data.get('test_results', []))
                
                if test_results:
                    if test_results:
                        # Process test data for chart
                        chart_data = {
                            'labels': [],
                            'values': [],
                            'references': [],
                            'inRange': [],
                            'originalValues': []
                        }
                        
                        for test in test_results:
                            try:
                                value_str = str(test.get('value', '0')).split()[0]
                                if value_str.replace('.', '').replace('-', '').isdigit():
                                    value = float(value_str)
                                    range_str = test.get('range', '')  # Changed from 'referenceRange' to 'range'
                                    
                                    # Process range string
                                    range_match = re.search(r'(\d+\.?\d*)\s*-\s*(\d+\.?\d*)', range_str)
                                    if range_match:
                                        min_val = float(range_match.group(1))
                                        max_val = float(range_match.group(2))
                                        # Determine if value is in range
                                        in_range = min_val <= value <= max_val
                                    else:
                                        in_range = True  # Default to True if range parsing fails
                                    
                                    # Add to chart data
                                    chart_data['labels'].append(test.get('name', ''))  # Changed from 'testName' to 'name'
                                    chart_data['values'].append(value)
                                    chart_data['references'].append(range_str)
                                    chart_data['inRange'].append(in_range)
                                    chart_data['originalValues'].append(value)
                            except (ValueError, AttributeError) as e:
                                print(f"DEBUG: Error processing test data: {str(e)}")
                                continue
                        
                        # Limit the number of tests to show in the chart (e.g., top 7 most important tests)
                        if len(chart_data['labels']) > 7:
                            # print(f"DEBUG: Limiting chart to top 7 tests from {len(chart_data['labels'])} total tests")
                            # Keep only the first 7 tests
                            chart_data['labels'] = chart_data['labels'][:7]
                            chart_data['values'] = chart_data['values'][:7]
                            chart_data['references'] = chart_data['references'][:7]
                            chart_data['inRange'] = chart_data['inRange'][:7]
                            chart_data['originalValues'] = chart_data['originalValues'][:7]
                        
                        # Save to chat history
                        chat_message = {
                            'timestamp': firestore.SERVER_TIMESTAMP,
                            'userMessage': user_message,
                            'assistantResponse': "Here's a visualization of your lab results.",
                            'userId': user_id,
                            'hasDocuments': True,
                            'chartData': chart_data
                        }
                        ChatSession.add_message(session_id, chat_message)
                        
                        # Return in the format frontend expects
                        response_data = {
                            'content': "Here's a visualization of your lab results.",
                            'chartData': chart_data,
                            'done': True
                        }
                        print(f"DEBUG: Sending response: {response_data}")
                        print(f"DEBUG: Response content: {response_data['content']}")
                        print(f"DEBUG: Chart data keys: {list(chart_data.keys())}")
                        print(f"DEBUG: Number of labels: {len(chart_data['labels'])}")
                        print(f"DEBUG: First few labels: {chart_data['labels'][:5]}")
                        return jsonify(response_data), 200
                    else:
                        print("DEBUG: No test results found in lab data")
                        message = "Please upload your medical documents or lab results to create the visualization."
                        chat_message = {
                            'timestamp': firestore.SERVER_TIMESTAMP,
                            'userMessage': user_message,
                            'assistantResponse': message,
                            'userId': user_id,
                            'hasDocuments': False
                        }
                        ChatSession.add_message(session_id, chat_message)
                        return jsonify({
                            'status': 'success',
                            'data': {
                                'content': message,
                                'showUploadPrompt': True
                            }
                        }), 200
                else:
                    print(f"DEBUG: Error fetching lab data: {response.text}")
                    message = "Please upload your medical documents or lab results to create the visualization."
                    chat_message = {
                        'timestamp': firestore.SERVER_TIMESTAMP,
                        'userMessage': user_message,
                        'assistantResponse': message,
                        'userId': user_id,
                        'hasDocuments': False
                    }
                    ChatSession.add_message(session_id, chat_message)
                    return jsonify({
                        'status': 'success',
                        'data': {
                            'content': message,
                            'showUploadPrompt': True
                        }
                    }), 200
            except Exception as e:
                print(f"DEBUG: Error handling graph request: {str(e)}")
                message = "Please upload your medical documents or lab results to create the visualization."
                chat_message = {
                    'timestamp': firestore.SERVER_TIMESTAMP,
                    'userMessage': user_message,
                    'assistantResponse': message,
                    'userId': user_id,
                    'hasDocuments': False
                }
                ChatSession.add_message(session_id, chat_message)
                return jsonify({
                    'status': 'success',
                    'data': {
                        'content': message,
                        'showUploadPrompt': True
                    }
                }), 200

        # Get all documents for the user
        docs = db.collection('users').document(user_id).collection('documents')\
            .order_by('uploadDate', direction=firestore.Query.DESCENDING)\
            .stream()
        
        # Get document content
        medical_context = []
        for doc in docs:
            doc_data = doc.to_dict()
            if doc_data.get('extractedText'):
                medical_context.append({
                    'filename': doc_data.get('filename', 'Unnamed'),
                    'content': doc_data['extractedText'],
                    'uploadDate': doc_data.get('uploadDate')
                })

        # Log document retrieval for debugging
        # logger.info(f"Found {len(medical_context)} documents with content"
        for doc in medical_context:
            logger.info(f"Document: {doc['filename']}, Content length: {len(doc['content'])}")

        # Build system message - now always accepting uploads
        doc_content = "\n\n".join([
            f"=== Document: {doc['filename']} ===\n{doc['content']}"
            for doc in medical_context
        ]) if medical_context else ""
        
        if medical_context:
            doc_names = ', '.join(doc['filename'] for doc in medical_context)
            doc_section = f"Currently analyzing the following documents:\n{doc_names}\n\nDocument Contents:\n{doc_content}\n"
        else:
            doc_section = "No medical documents are currently uploaded. I can still assist with general health questions and will analyze any documents you upload in the future."

        # Retrieve last detected activity from session (if any)
        session_data = ChatSession.get_session(session_id) if session_id else None
        last_activity = None
        if session_data and 'last_activity' in session_data:
            last_activity = session_data['last_activity']

        # Detect activity in current message
        detected_activities = ActivityDetector.detect_activities(user_message)
        print(f"DEBUG: Detected activities: {detected_activities}")
        activity_for_context = None
        
        # Check if this is a planning message (user is planning to do an activity)
        is_planning_message = ActivityDetector.is_planning_activity(user_message)
        
        # Check if this is a completed activity message (user has done an activity)
        is_completed_activity = ActivityDetector.is_completed_activity(user_message)
        
        # print(f"DEBUG: is_planning_message: {is_planning_message}, is_completed_activity: {is_completed_activity}")
        
        # Detect lifestyle factors in current message
        detected_lifestyle_factors = LifestyleDetector.detect_lifestyle_factors(user_message)
        lifestyle_for_context = None
        
        # Check if this is a planning lifestyle change
        is_planning_lifestyle = LifestyleDetector.is_planning_lifestyle_change(user_message)
        
        # Check if this is a completed lifestyle action
        is_completed_lifestyle = LifestyleDetector.is_completed_lifestyle_action(user_message)
        
        # Check for health recommendation requests FIRST (before health impact analysis)
        recommendation_result = handle_health_recommendation_request(user_id, user_message, session_id, medical_context)
        if recommendation_result:
            # Check for health report improvements if documents are available
            if medical_context:
                try:
                    from app.services.health_recommendation_service import HealthRecommendationService
                    health_improvement_result = HealthRecommendationService.check_health_report_improvements(user_id)
                    
                    if health_improvement_result['status'] == 'success':
                        # Add celebration to the recommendation response
                        celebration_message = health_improvement_result['celebration_message']
                        if isinstance(recommendation_result, dict) and 'content' in recommendation_result:
                            recommendation_result['content'] = celebration_message + "\n\n" + recommendation_result['content']
                except Exception as e:
                    logger.error(f"Error checking health improvements: {str(e)}")
            
            return jsonify(recommendation_result)
        
        # Check for activity effectiveness requests
        effectiveness_result = handle_activity_effectiveness_request(user_id, user_message, session_id, medical_context)
        if effectiveness_result:
            return jsonify(effectiveness_result)
        
        # Check for health improvement tracking requests
        health_improvement_result = handle_health_improvement_request(user_id, user_message, session_id, medical_context)
        if health_improvement_result:
            return jsonify(health_improvement_result)
        
        # Check if we're awaiting completed lifestyle details from a previous message FIRST
        session_data = ChatSession.get_session(session_id)
        if session_data and session_data.get('awaiting_completed_lifestyle_details'):
            # User is providing details for a completed lifestyle action
            completed_lifestyle = session_data.get('completed_lifestyle')
            if completed_lifestyle:
                # Generate personalized response based on the details provided
                personalized_response = LifestyleDetector.generate_completed_lifestyle_response(
                    completed_lifestyle, user_message, session_data
                )
                # Extract structured details
                details = LifestyleDetector.extract_lifestyle_details(user_message)
                # Find the user's lifestyle session for this factor
                lifestyle_sessions = db.collection('lifestyle_sessions')\
                    .where('user_id', '==', user_id)\
                    .where('lifestyle_type', '==', completed_lifestyle)\
                    .order_by('last_updated_at', direction=firestore.Query.DESCENDING)\
                    .limit(1).stream()
                lifestyle_session_id = None
                for session in lifestyle_sessions:
                    lifestyle_session_id = session.id
                    break
                if lifestyle_session_id:
                    db.collection('lifestyle_sessions').document(lifestyle_session_id).update({
                        **details,
                        'last_updated_at': firestore.SERVER_TIMESTAMP
                    })
                # Clear the awaiting flag
                db.collection('chat_sessions').document(session_id).update({
                    'awaiting_completed_lifestyle_details': False,
                    'completed_lifestyle': None
                })
                # Save the personalized response
                chat_message = {
                    'timestamp': firestore.SERVER_TIMESTAMP,
                    'userMessage': user_message,
                    'assistantResponse': personalized_response,
                    'userId': user_id,
                    'hasDocuments': bool(medical_context) if 'medical_context' in locals() else False,
                    'sessionId': session_id
                }
                ChatSession.add_message(session_id, chat_message)

                return jsonify({'content': personalized_response, 'done': True})

        # Handle lifestyle factors (diet, sleep, stress) - CHECK BEFORE HEALTH IMPACT ANALYSIS
        if detected_lifestyle_factors and is_completed_lifestyle:
            # User has completed a lifestyle action - ask follow-up questions
            lifestyle_type = list(detected_lifestyle_factors.keys())[0]
            follow_up_response = LifestyleDetector.generate_lifestyle_follow_up(lifestyle_type, user_message)
            
            # Store the lifestyle context in session for the next response
            db.collection('chat_sessions').document(session_id).update({
                'last_lifestyle': lifestyle_type,
                'last_message_at': firestore.SERVER_TIMESTAMP,
                'awaiting_completed_lifestyle_details': True,
                'completed_lifestyle': lifestyle_type
            })
            
            # Create a new lifestyle session immediately for the completed action
            lifestyle_session_id = LifestyleSession.create_session(
                user_id=user_id,
                lifestyle_type=lifestyle_type,
                title=f"{lifestyle_type.title()} Session"
            )
            
            # Extract and update lifestyle details from the initial message
            details = LifestyleDetector.extract_lifestyle_details(user_message)
            update_fields = {k: v for k, v in details.items() if v is not None}
            if update_fields:
                update_fields['last_updated_at'] = firestore.SERVER_TIMESTAMP
                db.collection('lifestyle_sessions').document(lifestyle_session_id).update(update_fields)
            
            # Save the chat message to the lifestyle session
            LifestyleSession.add_message(lifestyle_session_id, {
                'timestamp': datetime.now(timezone.utc).isoformat(),
                'userMessage': user_message,
                'userId': user_id,
                'sessionId': session_id
            })
            
            # Save the follow-up question to chat session
            chat_message = {
                'timestamp': firestore.SERVER_TIMESTAMP,
                'userMessage': user_message,
                'assistantResponse': follow_up_response,
                'userId': user_id,
                'hasDocuments': bool(medical_context) if 'medical_context' in locals() else False,
                'sessionId': session_id,
                'isFollowUpQuestion': True
            }
            ChatSession.add_message(session_id, chat_message)

            return jsonify({'content': follow_up_response, 'done': True})
        
        elif detected_lifestyle_factors and is_planning_lifestyle:
            # User is planning a lifestyle change - ask follow-up questions
            lifestyle_type = list(detected_lifestyle_factors.keys())[0]
            follow_up_response = LifestyleDetector.generate_lifestyle_follow_up(lifestyle_type, user_message)
            
            # Store the lifestyle context in session for the next response
            db.collection('chat_sessions').document(session_id).update({
                'last_lifestyle': lifestyle_type,
                'last_message_at': firestore.SERVER_TIMESTAMP,
                'awaiting_lifestyle_details': True,
                'planned_lifestyle': lifestyle_type
            })
            
            # Save the follow-up question to chat session
            chat_message = {
                'timestamp': firestore.SERVER_TIMESTAMP,
                'userMessage': user_message,
                'assistantResponse': follow_up_response,
                'userId': user_id,
                'hasDocuments': bool(medical_context) if 'medical_context' in locals() else False,
                'sessionId': session_id,
                'isFollowUpQuestion': True
            }
            ChatSession.add_message(session_id, chat_message)

            # Extract and update lifestyle details
            details = LifestyleDetector.extract_lifestyle_details(user_message)
            update_fields = {k: v for k, v in details.items() if v is not None}
            if update_fields:
                update_fields['last_updated_at'] = firestore.SERVER_TIMESTAMP
                # Find the user's lifestyle session for this factor
                lifestyle_sessions = db.collection('lifestyle_sessions')\
                    .where('user_id', '==', user_id)\
                    .where('lifestyle_type', '==', lifestyle_type)\
                    .order_by('last_updated_at', direction=firestore.Query.DESCENDING)\
                    .limit(1).stream()
                lifestyle_session_id = None
                for session in lifestyle_sessions:
                    lifestyle_session_id = session.id
                    break
                if lifestyle_session_id:
                    db.collection('lifestyle_sessions').document(lifestyle_session_id).update(update_fields)

            return jsonify({'content': follow_up_response, 'done': True})
            
        elif detected_lifestyle_factors:
            # Regular lifestyle mention - provide immediate benefits
            lifestyle_for_context = detected_lifestyle_factors
            lifestyle_type = list(detected_lifestyle_factors.keys())[0]
            # Store the first detected lifestyle factor in session for context
            db.collection('chat_sessions').document(session_id).update({
                'last_lifestyle': lifestyle_type,
                'last_message_at': firestore.SERVER_TIMESTAMP
            })
            # Create a new lifestyle session for each mention
            lifestyle_session_id = LifestyleSession.create_session(
                user_id=user_id,
                lifestyle_type=lifestyle_type,
                title=f"{lifestyle_type.title()} Session"
            )
            
            # Extract lifestyle details from the message
            details = LifestyleDetector.extract_lifestyle_details(user_message)
            # Update the new session with any extracted details
            update_fields = {k: v for k, v in details.items() if v is not None}
            if update_fields:
                update_fields['last_updated_at'] = firestore.SERVER_TIMESTAMP
                db.collection('lifestyle_sessions').document(lifestyle_session_id).update(update_fields)
            
            # Save the chat message to the lifestyle session
            LifestyleSession.add_message(lifestyle_session_id, {
                'timestamp': datetime.now(timezone.utc).isoformat(),
                'userMessage': user_message,
                'userId': user_id,
                'sessionId': session_id
            })
        else:
            # Check if we're awaiting lifestyle details from a previous planning message
            session_data = ChatSession.get_session(session_id)
            if session_data and session_data.get('awaiting_lifestyle_details'):
                # User is providing details for a planned lifestyle change
                planned_lifestyle = session_data.get('planned_lifestyle')
                if planned_lifestyle:
                    # Generate personalized response based on the details provided
                    personalized_response = LifestyleDetector.generate_completed_lifestyle_response(
                        planned_lifestyle, user_message, session_data
                    )
                    
                    # Clear the awaiting flag
                    db.collection('chat_sessions').document(session_id).update({
                        'awaiting_lifestyle_details': False,
                        'planned_lifestyle': None
                    })
                    
                    # Save the personalized response
                    chat_message = {
                        'timestamp': firestore.SERVER_TIMESTAMP,
                        'userMessage': user_message,
                        'assistantResponse': personalized_response,
                        'userId': user_id,
                        'hasDocuments': bool(medical_context) if 'medical_context' in locals() else False,
                        'sessionId': session_id
                    }
                    ChatSession.add_message(session_id, chat_message)

                    # Extract and update lifestyle details
                    details = LifestyleDetector.extract_lifestyle_details(user_message)
                    update_fields = {k: v for k, v in details.items() if v is not None}
                    if update_fields:
                        update_fields['last_updated_at'] = firestore.SERVER_TIMESTAMP
                        # Find the user's lifestyle session for this factor
                        lifestyle_sessions = db.collection('lifestyle_sessions')\
                            .where('user_id', '==', user_id)\
                            .where('lifestyle_type', '==', lifestyle_type)\
                            .order_by('last_updated_at', direction=firestore.Query.DESCENDING)\
                            .limit(1).stream()
                        lifestyle_session_id = None
                        for session in lifestyle_sessions:
                            lifestyle_session_id = session.id
                            break
                        if lifestyle_session_id:
                            db.collection('lifestyle_sessions').document(lifestyle_session_id).update(update_fields)

                    return jsonify({'content': personalized_response, 'done': True})
            

        
        # Ensure message is stripped and lowercased for health impact analysis
        message_clean = user_message.strip().lower()
        
        health_impact_keywords = [
            'impact', 'affect', 'influence', 'correlation', 'relationship',
            'how does', 'what effect', 'health analysis', 'activity impact',
            'how my activities', 'effect of my', 'impact of my activities',
            'how do my activities', 'what is the impact', 'health impact',
            'activities on health', 'my activities affect', 'health effects',
            'diet impact', 'sleep impact', 'stress impact', 'lifestyle impact',
            'how my diet', 'how my sleep', 'how my stress', 'effect of diet',
            'effect of sleep', 'effect of stress', 'impact of diet', 'impact of sleep',
            'impact of stress', 'diet on health', 'sleep on health', 'stress on health'
        ]
        keyword_match_found = False
        for keyword in health_impact_keywords:
            if keyword in message_clean:
                # logger.info(f"[DIAGNOSTIC] Matched keyword: {keyword}")
                keyword_match_found = True
                break
            else:
                # logger.info(f"[DIAGNOSTIC] No match for keyword: {keyword}")
                pass
        # Define recommendation keywords for catch-all logic
        recommendation_keywords = [
            'health recommendation', 'health recommendations', 'personalized recommendation', 'personalized recommendations',
            'health advice', 'medical recommendation', 'medical recommendations', 
            'what should i do for my health', 'health tips', 'medical advice', 'health guidance',
            'recommendation based on my health', 'recommendations based on my data', 'health optimization',
            'improve my health', 'health improvement', 'health optimization suggestions',
            'how to improve my health', 'ways to improve health', 'health improvement tips',
            'better health', 'healthier lifestyle', 'health optimization', 'health enhancement',
            'health goals', 'health plan', 'health strategy', 'health routine',
            'suggestions based on my activity and health', 'suggestions based on my activities and health',
            'recommendations based on my activity and health', 'recommendations based on my activities and health',
            'some recommendations based on my activity and health', 'some recommendations based on my activities and health',
            'some suggestions based on my activity and health', 'some suggestions based on my activities and health'
        ]
        
        # Catch-all: if message contains both 'impact' and 'activities', trigger analysis
        catch_all = ('impact' in message_clean and 'activit' in message_clean) and not any(keyword in message_clean for keyword in recommendation_keywords)
        if catch_all:
            logger.info("[DIAGNOSTIC] Catch-all triggered: message contains both 'impact' and 'activit'")
        is_health_impact_request = keyword_match_found or catch_all

        # --- DIAGNOSTIC LOGGING FOR HEALTH IMPACT ANALYSIS ---
        # logger.info(f"[DIAGNOSTIC] Checking for health impact analysis: is_health_impact_request={is_health_impact_request}, HEALTH_ANALYZER_AVAILABLE={HEALTH_ANALYZER_AVAILABLE}")
        # --- PRIORITIZED, ISOLATED LOGIC FOR HEALTH IMPACT ANALYSIS ---
        if is_health_impact_request and HEALTH_ANALYZER_AVAILABLE:
            # logger.info(f"[DIAGNOSTIC] Entered health impact analysis block for user {user_id}")
            try:
                logger.info(f"User {user_id} requested health impact analysis")
                # Check if user has uploaded health documents
                if not medical_context:
                    # logger.info(f"[DIAGNOSTIC] Early return: No medical documents found for user {user_id}")
                    no_docs_response = """I'd love to analyze how your activities impact your health! However, I don't see any medical documents uploaded yet. \n\nTo provide you with personalized health impact analysis, please upload your:\n• Lab results\n• Medical reports\n• Health records\n• Any other medical documents\n\nOnce you upload these documents, I can analyze how your activities (exercise, sleep, diet, etc.) are affecting your specific health metrics and provide personalized recommendations."""
                    chat_message = {
                        'timestamp': firestore.SERVER_TIMESTAMP,
                        'userMessage': user_message,
                        'assistantResponse': no_docs_response,
                        'userId': user_id,
                        'hasDocuments': False,
                        'sessionId': session_id,
                        'isHealthImpactAnalysis': True
                    }
                    ChatSession.add_message(session_id, chat_message)
                    return jsonify({'content': no_docs_response, 'done': True})
                # Check if user has activity data
                user_activity_sessions = db.collection('activity_sessions').where('user_id', '==', user_id).limit(1).stream()
                user_lifestyle_sessions = db.collection('lifestyle_sessions').where('user_id', '==', user_id).limit(1).stream()
                has_activity_sessions = any(user_activity_sessions)
                has_lifestyle_sessions = any(user_lifestyle_sessions)
                if not has_activity_sessions and not has_lifestyle_sessions:
                    logger.info(f"[DIAGNOSTIC] Early return: No activity data found for user {user_id}")
                    no_activity_response = f"""I can see you have medical documents uploaded, which is great! However, I don't see any activity tracking data yet.\n\nTo provide a comprehensive health impact analysis, I need to see your:\n• Exercise sessions\n• Sleep patterns\n• Dietary habits\n• Other health activities\n\nYou can track your activities by:\n1. Telling me about your activities in our chat\n2. Uploading activity logs \n\nOnce you start tracking your activities, I can analyze how they're impacting your health metrics from your uploaded medical documents."""
                    chat_message = {
                        'timestamp': firestore.SERVER_TIMESTAMP,
                        'userMessage': user_message,
                        'assistantResponse': no_activity_response,
                        'userId': user_id,
                        'hasDocuments': bool(medical_context),
                        'sessionId': session_id,
                        'isHealthImpactAnalysis': True
                    }
                    ChatSession.add_message(session_id, chat_message)
                    return jsonify({'content': no_activity_response, 'done': True})
                # Perform comprehensive health impact analysis
                # logger.info(f"[DIAGNOSTIC] Performing health impact analysis for user {user_id}")
                analysis_result = HealthImpactAnalyzer.analyze_user_health_impact(user_id, 90)  # Default to 90 days
                if analysis_result['status'] == 'success':
                    # Get user's uploaded documents summary with content
                    doc_summary = []
                    for doc in medical_context:
                        doc_summary.append(f"• {doc['filename']} (uploaded {doc['uploadDate'].strftime('%Y-%m-%d') if hasattr(doc['uploadDate'], 'strftime') else 'recently'})")
                        # Add the actual medical content
                        doc_summary.append(f"  Content: {doc['content'][:500]}...")  # Include first 500 chars of content
                    # Get user's activity summary from activity_sessions
                    activity_summary = []
                    if has_activity_sessions:
                        activity_sessions = list(db.collection('activity_sessions').where('user_id', '==', user_id).stream())
                        activity_sessions_count = len(activity_sessions)
                        activity_summary.append(f"• {activity_sessions_count} activity sessions recorded")
                        # Add details of up to 3 recent activities
                        for session in activity_sessions[:3]:
                            session_data = session.to_dict()
                            activity_type = session_data.get('activity_type', 'Unknown')
                            last_updated = session_data.get('last_updated_at', 'recently')
                            duration = session_data.get('duration', 'N/A')
                            intensity = session_data.get('intensity', 'N/A')
                            activity_summary.append(f"    - {activity_type} | Duration: {duration} | Intensity: {intensity} | Last updated: {last_updated}")
                    else:
                        activity_summary.append('• No activity sessions found')
                    
                    # Get user's lifestyle summary from lifestyle_sessions
                    lifestyle_summary = []
                    if has_lifestyle_sessions:
                        lifestyle_sessions = list(db.collection('lifestyle_sessions').where('user_id', '==', user_id).stream())
                        lifestyle_sessions_count = len(lifestyle_sessions)
                        lifestyle_summary.append(f"• {lifestyle_sessions_count} lifestyle sessions recorded")
                        # Add details of up to 3 recent lifestyle factors
                        for session in lifestyle_sessions[:3]:
                            session_data = session.to_dict()
                            lifestyle_type = session_data.get('lifestyle_type', 'Unknown')
                            last_updated = session_data.get('last_updated_at', 'recently')
                            # Add specific details based on lifestyle type
                            if lifestyle_type == 'diet':
                                meal_type = session_data.get('meal_type', 'N/A')
                                lifestyle_summary.append(f"    - {lifestyle_type} | Meal: {meal_type} | Last updated: {last_updated}")
                            elif lifestyle_type == 'sleep':
                                sleep_hours = session_data.get('sleep_hours', 'N/A')
                                sleep_quality = session_data.get('sleep_quality', 'N/A')
                                lifestyle_summary.append(f"    - {lifestyle_type} | Hours: {sleep_hours} | Quality: {sleep_quality} | Last updated: {last_updated}")
                            elif lifestyle_type == 'stress':
                                stress_level = session_data.get('stress_level', 'N/A')
                                stress_source = session_data.get('stress_source', 'N/A')
                                lifestyle_summary.append(f"    - {lifestyle_type} | Level: {stress_level} | Source: {stress_source} | Last updated: {last_updated}")
                            else:
                                lifestyle_summary.append(f"    - {lifestyle_type} | Last updated: {last_updated}")
                    else:
                        lifestyle_summary.append('• No lifestyle sessions found')
                    # Generate enhanced AI-powered response with context
                    enhanced_context = f"""
                    User has uploaded {len(medical_context)} medical documents:
                    {chr(10).join(doc_summary)}
                    
                    Activity data from activity_sessions:
                    {chr(10).join(activity_summary)}
                    
                    Lifestyle data from lifestyle_sessions:
                    {chr(10).join(lifestyle_summary)}
                    
                    User question: {user_message}
                    
                    Please analyze the user's health impact based on their actual uploaded health reports, activities, and lifestyle factors listed above. Reference specific activities, lifestyle patterns, and health metrics where possible. If data is missing, state what is missing and how the user can provide it.
                    """
                    # Log the enhanced context for debugging
                    # logger.info(f"[AI PROMPT CONTEXT] For user {user_id}:\n{enhanced_context}")
                    # Stronger system prompt for the AI
                    system_prompt = (
                        "You are a health analytics expert. You must reference the user's actual activities and health metrics from the provided data below. "
                        "If you do not see any activities or health metrics, clearly state what is missing and how the user can provide it. "
                        "Do not give generic advice. Only use the data provided."
                    )
                    ai_response = HealthImpactAnalyzer._generate_ai_analysis_response(
                        analysis_result, enhanced_context, system_prompt=system_prompt
                    )
                    chat_message = {
                        'timestamp': firestore.SERVER_TIMESTAMP,
                        'userMessage': user_message,
                        'assistantResponse': ai_response,
                        'userId': user_id,
                        'hasDocuments': bool(medical_context),
                        'sessionId': session_id,
                        'isHealthImpactAnalysis': True,
                        'analysisData': analysis_result
                    }
                    ChatSession.add_message(session_id, chat_message)
                    return jsonify({
                        'content': ai_response,
                        'analysis_data': analysis_result,
                        'done': True
                    })
                else:
                    # Handle case where analysis couldn't be completed
                    if analysis_result['status'] == 'no_actions':
                        error_response = """I can see your medical documents, but I need more activity data to provide a meaningful health impact analysis.\n\nPlease start tracking your activities by:\n1. Using the Health Tracking page to log your daily activities\n2. Telling me about your exercise, sleep, and dietary habits in our chat\n3. Uploading  activity logs\n\nOnce you have some activity data, I can analyze how your behaviors are affecting your health metrics."""
                    elif analysis_result['status'] == 'no_lab_data':
                        error_response = """I can see your activity data, but I need your medical documents to provide a comprehensive health impact analysis.\n\nPlease upload your:\n• Lab results\n• Medical reports\n• Health records\n• Any other medical documents\n\nThis will allow me to analyze how your activities are affecting your specific health metrics."""
                    else:
                        error_response = f"I couldn't complete the health impact analysis: {analysis_result['message']}"
                    chat_message = {
                        'timestamp': firestore.SERVER_TIMESTAMP,
                        'userMessage': user_message,
                        'assistantResponse': error_response,
                        'userId': user_id,
                        'hasDocuments': bool(medical_context),
                        'sessionId': session_id,
                        'isHealthImpactAnalysis': True
                    }
                    ChatSession.add_message(session_id, chat_message)
                    return jsonify({'content': error_response, 'done': True})
            except Exception as e:
                logger.error(f"Error in health impact analysis: {str(e)}")
                # Continue with regular chat processing if analysis fails

        # Check for activity display request
        activity_display_keywords = [
            'show me my activities', 'show my activities', 'view my activities',
            'what activities', 'list my activities', 'activity history',
            'show activities', 'display activities', 'see my activities',
            'activity log', 'my activity log', 'activity summary'
        ]
        
        # Check for activity suggestion requests
        suggestion_keywords = [
            'suggest activities', 'activity suggestions', 'what activities should i do',
            'need activity ideas', 'looking for activities', 'what activities to try', 'activity ideas',
            'new activities to try', 'try new activities', 'activity recommendations',
            'what exercise should i do', 'what workout should i do', 'exercise suggestions',
            'workout suggestions', 'fitness suggestions', 'physical activity suggestions'
        ]
        
        is_activity_display_request = any(keyword in message_clean for keyword in activity_display_keywords)
        
        if is_activity_display_request:
            # Fetch user's activity sessions
            try:
                activity_sessions = ActivitySession.get_user_sessions(user_id)
                
                if not activity_sessions:
                    no_activities_response = "I don't see any recorded activities yet. You can start tracking your activities by:\n\n• Telling me about your exercise, sleep, or dietary habits in our chat\n• Uploading activity logs\n\nOnce you start tracking activities, I'll be able to show you a summary of your health activities!"
                    
                    chat_message = {
                        'timestamp': firestore.SERVER_TIMESTAMP,
                        'userMessage': user_message,
                        'assistantResponse': no_activities_response,
                        'userId': user_id,
                        'hasDocuments': bool(medical_context) if 'medical_context' in locals() else False,
                        'sessionId': session_id,
                        'isActivityDisplay': True
                    }
                    ChatSession.add_message(session_id, chat_message)
                    return jsonify({
                        'status': 'success',
                        'data': {
                            'content': no_activities_response,
                            'activityData': {
                                'totalSessions': 0,
                                'activityTypes': 0,
                                'activities': []
                            }
                        }
                    })
                
                # Format activity sessions for display
                activities_summary = []
                total_sessions = len(activity_sessions)
                
                # Group activities by type and get recent sessions
                activity_types = {}
                for session in activity_sessions:
                    activity_type = session.get('activity_type', 'Unknown')
                    if activity_type not in activity_types:
                        activity_types[activity_type] = []
                    activity_types[activity_type].append(session)
                
                # Create summary for each activity type
                for activity_type, sessions in activity_types.items():
                    sessions_count = len(sessions)
                    latest_session = sessions[0]  # Already sorted by last_updated_at DESC
                    
                    # Get basic details from the latest session
                    duration = latest_session.get('duration', 'N/A')
                    intensity = latest_session.get('intensity', 'N/A')
                    energy_level = latest_session.get('energy_level', 'N/A')
                    mood = latest_session.get('mood', 'N/A')
                    
                    # Format the last updated time
                    last_updated = latest_session.get('last_updated_at')
                    if hasattr(last_updated, 'strftime'):
                        time_str = last_updated.strftime('%Y-%m-%d %H:%M')
                    elif isinstance(last_updated, str):
                        time_str = last_updated[:16]  # Take first 16 chars for YYYY-MM-DD HH:MM
                    else:
                        time_str = 'Recently'
                    
                    # Calculate frequency for recurring activities
                    frequency_str = ""
                    natural_frequency = ""
                    if sessions_count > 1:
                        # Sort sessions by timestamp
                        sorted_sessions = sorted(sessions, key=lambda x: x.get('last_updated_at', ''), reverse=True)
                        # Get first and last session dates
                        first_date = sorted_sessions[-1].get('last_updated_at')
                        last_date = sorted_sessions[0].get('last_updated_at')
                        
                        if first_date and last_date and hasattr(first_date, 'timestamp') and hasattr(last_date, 'timestamp'):
                            days_diff = (last_date - first_date).days
                            if days_diff > 0:
                                frequency = sessions_count / days_diff * 7  # Sessions per week
                                frequency_str = f"• Frequency: ~{frequency:.1f} times per week\n"
                                natural_frequency = f"~{frequency:.1f} times per week"
                            else:
                                frequency_str = "• Frequency: Multiple times today\n"
                                natural_frequency = "multiple times today"
                        else:
                            frequency_str = "• Frequency: Regular activity\n"
                            natural_frequency = "regularly"
                    
                    # Create natural language summary
                    natural_summary = ""
                    if sessions_count > 1:
                        natural_summary = f"You've done {activity_type.lower()} {sessions_count} times, {natural_frequency}. "
                        natural_summary += f"Your latest session was {time_str}.\n\n"
                    else:
                        natural_summary = f"You've tried {activity_type.lower()} once"
                        if duration != 'N/A' and intensity != 'N/A':
                            natural_summary += f" for {duration} at {intensity} intensity"
                        natural_summary += f" on {time_str}.\n\n"
                    
                    # Create detailed bullet point summary
                    activity_summary = f"{activity_type.title()}\n"
                    activity_summary = natural_summary + activity_summary
                    activity_summary += f"• Total sessions: {sessions_count}\n"
                    activity_summary += f"• Last activity: {time_str}\n"
                    if frequency_str:
                        activity_summary += frequency_str
                    
                    # Add details of all sessions
                    activity_summary += "All sessions:\n"
                    for i, session in enumerate(sessions, 1):
                        session_time = session.get('last_updated_at')
                        if hasattr(session_time, 'strftime'):
                            session_time_str = session_time.strftime('%Y-%m-%d %H:%M')
                        elif isinstance(session_time, str):
                            session_time_str = session_time[:16]
                        else:
                            session_time_str = 'Recently'
                            
                        activity_summary += f"  {i}. {session_time_str}\n"
                        if session.get('duration', 'N/A') != 'N/A':
                            activity_summary += f"     Duration: {session.get('duration')}\n"
                        if session.get('intensity', 'N/A') != 'N/A':
                            activity_summary += f"     Intensity: {session.get('intensity')}\n"
                        if session.get('energy_level', 'N/A') != 'N/A':
                            activity_summary += f"     Energy level: {session.get('energy_level')}\n"
                        if session.get('mood', 'N/A') != 'N/A':
                            activity_summary += f"     Mood: {session.get('mood')}\n"
                        activity_summary += "\n"
                    
                    activities_summary.append(activity_summary)
                
                # Create the response
                response_text = f"I've been tracking your health activities, and here's what I've noticed:\n\n"
                if total_sessions == 1:
                    response_text += f"You've logged your first activity! That's a great start to your health journey.\n\n"
                else:
                    response_text += f"You've logged {total_sessions} activities across {len(activity_types)} different types.\n\n"
                
                response_text += "\n".join(activities_summary)
                response_text += "\nYou can continue tracking your activities by telling me about your exercise, sleep, or dietary habits!"
                
                chat_message = {
                    'timestamp': firestore.SERVER_TIMESTAMP,
                    'userMessage': user_message,
                    'assistantResponse': response_text,
                    'userId': user_id,
                    'hasDocuments': bool(medical_context) if 'medical_context' in locals() else False,
                    'sessionId': session_id,
                    'isActivityDisplay': True,
                    'activityData': {
                        'totalSessions': total_sessions,
                        'activityTypes': len(activity_types),
                        'activities': activity_types
                    }
                }
                ChatSession.add_message(session_id, chat_message)
                return jsonify({
                    'content': response_text, 
                    'activity_data': {
                        'total_sessions': total_sessions,
                        'activity_types': len(activity_types),
                        'activities': activity_types,
                    },
                    'done': True,
                    'session_id': session_id
                })
                
            except Exception as e:
                logger.error(f"Error fetching activity sessions: {str(e)}")
                error_response = "I encountered an error while fetching your activities. Please try again or contact support if the issue persists."
                
                chat_message = {
                    'timestamp': firestore.SERVER_TIMESTAMP,
                    'userMessage': user_message,
                    'assistantResponse': error_response,
                    'userId': user_id,
                    'hasDocuments': bool(medical_context) if 'medical_context' in locals() else False,
                    'sessionId': session_id,
                    'isActivityDisplay': True
                }
                ChatSession.add_message(session_id, chat_message)
                return jsonify({
                    'status': 'error',
                    'message': error_response
                })

        # Check for activity suggestion requests
        is_suggestion_request = any(keyword in message_clean for keyword in suggestion_keywords)
        
        if is_suggestion_request:
            try:
                # Get user's activity history for context
                user_activity_sessions = ActivitySession.get_user_sessions(user_id)
                
                # Get simple suggestions
                suggestions = ActivityDetector.get_simple_suggestions(user_activity_sessions)
                
                # Format response
                response_text = "Here are some activity suggestions for you:\n\n"
                
                for i, suggestion in enumerate(suggestions, 1):
                    activity_name = suggestion['activity'].replace('_', ' ').title()
                    activity_info = ActivityDetector.ACTIVITIES.get(suggestion['activity'], {})
                    
                    response_text += f"{i}. {activity_name}\n"
                    response_text += f"   • {suggestion['reason']}\n"
                    
                    if activity_info.get('frequency_recommendation'):
                        response_text += f"   • Recommended: {activity_info['frequency_recommendation']}\n"
                    
                    if activity_info.get('benefits'):
                        response_text += f"   • Benefits: {activity_info['benefits'][0]}\n"
                    
                    response_text += "\n"
                
                response_text += "You can ask me about any of these activities for more details!"
                
                chat_message = {
                    'timestamp': firestore.SERVER_TIMESTAMP,
                    'userMessage': user_message,
                    'assistantResponse': response_text,
                    'userId': user_id,
                    'hasDocuments': bool(medical_context) if 'medical_context' in locals() else False,
                    'sessionId': session_id,
                    'isSuggestionRequest': True
                }
                ChatSession.add_message(session_id, chat_message)
                
                return jsonify({
                    'content': response_text,
                    'suggestions': suggestions,
                    'done': True
                })
                
            except Exception as e:
                logger.error(f"Error generating suggestions: {str(e)}")
                error_response = "I encountered an error while generating activity suggestions. Please try again!"
                
                chat_message = {
                    'timestamp': firestore.SERVER_TIMESTAMP,
                    'userMessage': user_message,
                    'assistantResponse': error_response,
                    'userId': user_id,
                    'hasDocuments': bool(medical_context) if 'medical_context' in locals() else False,
                    'sessionId': session_id,
                    'isSuggestionRequest': True
                }
                ChatSession.add_message(session_id, chat_message)
                return jsonify({'content': error_response, 'done': True})

        if detected_activities and is_completed_activity:
            # User has completed an activity - ask follow-up questions
            activity_type = list(detected_activities.keys())[0]
            follow_up_response = ActivityDetector.generate_completed_activity_follow_up(activity_type, user_message)
            
            # Store the activity context in session for the next response
            db.collection('chat_sessions').document(session_id).update({
                'last_activity': activity_type,
                'last_message_at': firestore.SERVER_TIMESTAMP,
                'awaiting_completed_activity_details': True,
                'completed_activity': activity_type
            })
            
            # Save the follow-up question to chat session
            chat_message = {
                'timestamp': firestore.SERVER_TIMESTAMP,
                'userMessage': user_message,
                'assistantResponse': follow_up_response,
                'userId': user_id,
                'hasDocuments': bool(medical_context) if 'medical_context' in locals() else False,
                'sessionId': session_id,
                'isFollowUpQuestion': True
            }
            ChatSession.add_message(session_id, chat_message)

            # After saving the chat_message to the activity session, always try to extract and update activity details
            details = ActivityDetector.extract_completed_activity_details(user_message)
            update_fields = {k: v for k, v in details.items() if v is not None}
            if update_fields:
                update_fields['last_updated_at'] = firestore.SERVER_TIMESTAMP
                # Find the user's activity session for this activity
                activity_sessions = db.collection('activity_sessions')\
                    .where('user_id', '==', user_id)\
                    .where('activity_type', '==', activity_type)\
                    .order_by('last_updated_at', direction=firestore.Query.DESCENDING)\
                    .limit(1).stream()
                activity_session_id = None
                for session in activity_sessions:
                    activity_session_id = session.id
                    break
                if activity_session_id:
                    db.collection('activity_sessions').document(activity_session_id).update(update_fields)

            return jsonify({'content': follow_up_response, 'done': True})
        
        elif detected_activities and is_planning_message:
            # User is planning an activity - ask follow-up questions
            activity_type = list(detected_activities.keys())[0]
            follow_up_response = ActivityDetector.generate_planning_follow_up(activity_type, user_message)
            
            # Store the activity context in session for the next response
            db.collection('chat_sessions').document(session_id).update({
                'last_activity': activity_type,
                'last_message_at': firestore.SERVER_TIMESTAMP,
                'awaiting_activity_details': True,
                'planned_activity': activity_type
            })
            
            # Save the follow-up question to chat session
            chat_message = {
                'timestamp': firestore.SERVER_TIMESTAMP,
                'userMessage': user_message,
                'assistantResponse': follow_up_response,
                'userId': user_id,
                'hasDocuments': bool(medical_context) if 'medical_context' in locals() else False,
                'sessionId': session_id,
                'isFollowUpQuestion': True
            }
            ChatSession.add_message(session_id, chat_message)

            # After saving the chat_message to the activity session, always try to extract and update activity details
            details = ActivityDetector.extract_completed_activity_details(user_message)
            update_fields = {k: v for k, v in details.items() if v is not None}
            if update_fields:
                update_fields['last_updated_at'] = firestore.SERVER_TIMESTAMP
                # Find the user's activity session for this activity
                activity_sessions = db.collection('activity_sessions')\
                    .where('user_id', '==', user_id)\
                    .where('activity_type', '==', activity_type)\
                    .order_by('last_updated_at', direction=firestore.Query.DESCENDING)\
                    .limit(1).stream()
                activity_session_id = None
                for session in activity_sessions:
                    activity_session_id = session.id
                    break
                if activity_session_id:
                    db.collection('activity_sessions').document(activity_session_id).update(update_fields)

            return jsonify({'content': follow_up_response, 'done': True})
            
        elif detected_activities:
            # Regular activity mention - provide immediate benefits
            activity_for_context = detected_activities
            activity_type = list(detected_activities.keys())[0]
            # Store the first detected activity in session for context (direct Firestore update)
            db.collection('chat_sessions').document(session_id).update({
                'last_activity': activity_type,
                'last_message_at': firestore.SERVER_TIMESTAMP
            })
            # Create a new activity session for each mention
            activity_session_id = ActivitySession.create_session(
                user_id=user_id,
                activity_type=activity_type,
                title=f"{activity_type.title()} Session"
            )
            
            # Extract activity details from the message
            details = ActivityDetector.extract_completed_activity_details(user_message)
            
            # Extract activity details from the message
            details = ActivityDetector.extract_completed_activity_details(user_message)
            
            # Check for activity improvements and generate celebration
            # print(f"DEBUG: About to check improvement for {activity_type} with details: {details}")
            celebration_message = ActivityDetector.check_activity_improvement(
                user_id, activity_type, details
            )
            
            # Debug logging
            # print(f"DEBUG: Celebration message returned: {celebration_message}")
            # logger.info(f"Celebration message generated: {celebration_message}")
            
            # Update the new session with any extracted details
            update_fields = {k: v for k, v in details.items() if v is not None}
            if update_fields:
                update_fields['last_updated_at'] = firestore.SERVER_TIMESTAMP
                db.collection('activity_sessions').document(activity_session_id).update(update_fields)
            
            # Save the chat message to the activity session
            ActivitySession.add_message(activity_session_id, {
                'timestamp': datetime.now(timezone.utc).isoformat(),
                'userMessage': user_message,
                'userId': user_id,
                'sessionId': session_id
            })
            
            # Generate personalized response based on the details
            personalized_response = ActivityDetector.generate_completed_activity_personalized_response(
                activity_type, user_message, {
                    'userId': user_id,
                    'activity_type': activity_type,
                    'details': details
                }
            )
            
            # Add celebration message if available
            if celebration_message:
                personalized_response = celebration_message + "\n\n" + personalized_response
            
            # Save the response
            chat_message = {
                'timestamp': firestore.SERVER_TIMESTAMP,
                'userMessage': user_message,
                'assistantResponse': personalized_response,
                'userId': user_id,
                'hasDocuments': bool(medical_context) if 'medical_context' in locals() else False,
                'sessionId': session_id
            }
            ChatSession.add_message(session_id, chat_message)
            return jsonify({'content': personalized_response, 'done': True})
        else:
            # Check if we're awaiting activity details from a previous planning message
            session_data = ChatSession.get_session(session_id)
            if session_data and session_data.get('awaiting_activity_details'):
                # User is providing details for a planned activity
                planned_activity = session_data.get('planned_activity')
                if planned_activity:
                    # Generate personalized response based on the details provided
                    personalized_response = ActivityDetector.generate_personalized_activity_response(
                        planned_activity, user_message, session_data
                    )
                    
                    # Clear the awaiting flag
                    db.collection('chat_sessions').document(session_id).update({
                        'awaiting_activity_details': False,
                        'planned_activity': None
                    })
                    
                    # Save the personalized response
                    chat_message = {
                        'timestamp': firestore.SERVER_TIMESTAMP,
                        'userMessage': user_message,
                        'assistantResponse': personalized_response,
                        'userId': user_id,
                        'hasDocuments': bool(medical_context) if 'medical_context' in locals() else False,
                        'sessionId': session_id
                    }
                    ChatSession.add_message(session_id, chat_message)

                    # After saving the chat_message to the activity session, always try to extract and update activity details
                    details = ActivityDetector.extract_completed_activity_details(user_message)
                    update_fields = {k: v for k, v in details.items() if v is not None}
                    if update_fields:
                        update_fields['last_updated_at'] = firestore.SERVER_TIMESTAMP
                        # Find the user's activity session for this activity
                        activity_sessions = db.collection('activity_sessions')\
                            .where('user_id', '==', user_id)\
                            .where('activity_type', '==', activity_type)\
                            .order_by('last_updated_at', direction=firestore.Query.DESCENDING)\
                            .limit(1).stream()
                        activity_session_id = None
                        for session in activity_sessions:
                            activity_session_id = session.id
                            break
                        if activity_session_id:
                            db.collection('activity_sessions').document(activity_session_id).update(update_fields)

                    return jsonify({'content': personalized_response, 'done': True})
            
            # Check if we're awaiting completed activity details from a previous message
            if session_data and session_data.get('awaiting_completed_activity_details'):
                # User is providing details for a completed activity
                completed_activity = session_data.get('completed_activity')
                if completed_activity:
                    # Extract structured details
                    details = ActivityDetector.extract_completed_activity_details(user_message)
                    
                    # Check for activity improvements and generate celebration
                    celebration_message = ActivityDetector.check_activity_improvement(
                        user_id, completed_activity, details
                    )
                    
                    # Check for activity improvements and generate celebration
                    celebration_message = ActivityDetector.check_activity_improvement(
                        user_id, completed_activity, details
                    )
                    
                    # Generate personalized response based on the details provided
                    personalized_response = ActivityDetector.generate_completed_activity_personalized_response(
                        completed_activity, user_message, session_data
                    )
                    
                    # Check for activity improvements and generate celebration
                    celebration_message = ActivityDetector.check_activity_improvement(
                        user_id, completed_activity, details
                    )
                    
                    # Add celebration to response if improvement detected
                    if celebration_message:
                        personalized_response = celebration_message + "\n\n" + personalized_response
                    # Find the user's activity session for this activity
                    activity_sessions = db.collection('activity_sessions')\
                        .where('user_id', '==', user_id)\
                        .where('activity_type', '==', completed_activity)\
                        .order_by('last_updated_at', direction=firestore.Query.DESCENDING)\
                        .limit(1).stream()
                    activity_session_id = None
                    for session in activity_sessions:
                        activity_session_id = session.id
                        break
                    if activity_session_id:
                        db.collection('activity_sessions').document(activity_session_id).update({
                            'duration': details['duration'],
                            'intensity': details['intensity'],
                            'energy_level': details['energy_level'],
                            'mood': details['mood'],
                            'pain_level': details['pain_level'],
                            'last_updated_at': firestore.SERVER_TIMESTAMP
                        })
                    # Clear the awaiting flag
                    db.collection('chat_sessions').document(session_id).update({
                        'awaiting_completed_activity_details': False,
                        'completed_activity': None
                    })
                    # Save the personalized response
                    chat_message = {
                        'timestamp': firestore.SERVER_TIMESTAMP,
                        'userMessage': user_message,
                        'assistantResponse': personalized_response,
                        'userId': user_id,
                        'hasDocuments': bool(medical_context) if 'medical_context' in locals() else False,
                        'sessionId': session_id
                    }
                    ChatSession.add_message(session_id, chat_message)

                    # After saving the chat_message to the activity session, always try to extract and update activity details
                    details = ActivityDetector.extract_completed_activity_details(user_message)
                    update_fields = {k: v for k, v in details.items() if v is not None}
                    if update_fields:
                        update_fields['last_updated_at'] = firestore.SERVER_TIMESTAMP
                        # Find the user's activity session for this activity
                        activity_sessions = db.collection('activity_sessions')\
                            .where('user_id', '==', user_id)\
                            .where('activity_type', '==', completed_activity)\
                            .order_by('last_updated_at', direction=firestore.Query.DESCENDING)\
                            .limit(1).stream()
                        activity_session_id = None
                        for session in activity_sessions:
                            activity_session_id = session.id
                            break
                        if activity_session_id:
                            db.collection('activity_sessions').document(activity_session_id).update(update_fields)

                    return jsonify({'content': personalized_response, 'done': True})
            
            # If no activity in current message, check for vague follow-up
            vague_followup_terms = ['it', 'this', 'that', 'more', 'suggestion', 'tips', 'advice']
            if last_activity and any(term in user_message.lower() for term in vague_followup_terms):
                # Use last activity as context
                activity_for_context = {last_activity: ActivityDetector.ACTIVITIES[last_activity]}

        if activity_for_context:
            # Generate personalized response based on the details
            personalized_response = ActivityDetector.generate_completed_activity_personalized_response(
                activity_type, user_message, {
                    'userId': user_id,
                    'activity_type': activity_type,
                    'details': details
                }
            )
            
            # Add celebration message if available
            if celebration_message:
                personalized_response = celebration_message + "\n\n" + personalized_response
                # print(f"DEBUG: Added celebration message to response: {celebration_message}")
            else:
                print("DEBUG: No celebration message to add")
                
                # Gather recent chat history for context
                session_messages = ChatSession.get_session_messages(session_id)
                recent_history = session_messages[-4:] if session_messages and len(session_messages) > 4 else session_messages
                history_text = ''
                if recent_history:
                    for msg in recent_history:
                        if msg.get('userMessage'):
                            history_text += f"User: {msg['userMessage']}\n"
                        if msg.get('assistantResponse'):
                            history_text += f"Assistant: {msg['assistantResponse']}\n"
                # Build a special system prompt for the LLM
                system_message = (
                    f"You are an AI health assistant. Here is the recent conversation history:\n{history_text}\n"
                    f"The user just asked: '{user_message}'. "
                    f"Here is some medical information about {', '.join([a.title() for a in activity_for_context.keys()])}:\n"
                    f"{activity_info}\n"
                    "Please answer the user's question in a friendly, conversational paragraph, using the information above as needed. Do not use bullet points, lists, or emojis."
                )
                messages = [
                    {"role": "system", "content": system_message},
                    {"role": "user", "content": user_message}
                ]
                try:
                    response = client.chat.completions.create(
                        model="gpt-4o-mini",
                        messages=messages,
                        temperature=0.7
                    )
                    llm_response = response.choices[0].message.content
                    
                    # Add celebration message if available
                    if celebration_message:
                        llm_response = celebration_message + "\n\n" + llm_response
                        # Clear the celebration message after using it
                        db.collection('chat_sessions').document(session_id).update({
                            'celebration_message': None
                        })
                    
                    chat_message = {
                        'timestamp': firestore.SERVER_TIMESTAMP,
                        'userMessage': user_message,
                        'assistantResponse': llm_response,
                        'userId': user_id,
                        'hasDocuments': bool(medical_context) if 'medical_context' in locals() else False,
                        'sessionId': session_id
                    }
                    ChatSession.add_message(session_id, chat_message)
                    return jsonify({'content': llm_response, 'done': True})
                except Exception as e:
                    logger.error(f"Error in LLM activity response: {str(e)}")
                    # Fallback to the static paragraph if LLM fails
                    fallback_response = activity_info
                    
                    # Add celebration message if available
                    if celebration_message:
                        fallback_response = celebration_message + "\n\n" + fallback_response
                        # Clear the celebration message after using it
                        db.collection('chat_sessions').document(session_id).update({
                            'celebration_message': None
                        })
                    
                    chat_message = {
                        'timestamp': firestore.SERVER_TIMESTAMP,
                        'userMessage': user_message,
                        'assistantResponse': fallback_response,
                        'userId': user_id,
                        'hasDocuments': bool(medical_context) if 'medical_context' in locals() else False,
                        'sessionId': session_id
                    }
                    ChatSession.add_message(session_id, chat_message)
                    return jsonify({'content': fallback_response, 'done': True})

        system_message = f"""You are an AI health assistant focused on helping patients understand their medical documents and prepare questions for their healthcare providers.

{doc_section}

RESPONSE FORMATS (Choose ONE based on the user's question):

1. If the user asks about lab results or test values, use this format:
⚫ [Test Name]: [Value] [Units] ([Reference Range]) - [Status]

  [Brief explanation of what this means]

2. If the user asks for health suggestions or recommendations, use this format:
⚫ [High Priority Action]
[Add blank line]
⚫ [Medium Priority Action]
[Add blank line]
⚫ [General Wellness Tip]

3. If the user asks for visual representation, graphs, or charts, provide appropriate analysis based on available data.

4. If the user asks what questions to ask their doctor, use this format:
🔴 [First Urgent/Important Question]
[Add blank line]
🔴 [Second Urgent/Important Question]
[Add blank line]
🔴 [Third Urgent/Important Question]
[Add blank line]
🟡 [First Follow-up Question]
[Add blank line]
🟡 [Second Follow-up Question]
[Add blank line]
🟡 [Third Follow-up Question]
[Add blank line]
🟢 [First General Health Question]
[Add blank line]
🟢 [Second General Health Question]
[Add blank line]
🟢 [Third General Health Question]

5. If the user mentions physical activities (yoga, walking, running, swimming, gym, cycling, etc.), use this format:
🏃‍♂️ [Activity Name] - Health Benefits:
⚫ [First benefit]
⚫ [Second benefit]
⚫ [Third benefit]
[Add blank line]
⚕️ Medical Considerations:
⚫ [First consideration]
⚫ [Second consideration]
⚫ [Third consideration]
[Add blank line]
📅 Recommended Frequency: [frequency recommendation]
[Add blank line]
💡 General Advice:
⚫ Always consult with your healthcare provider before starting a new exercise routine
⚫ Start gradually and listen to your body
⚫ Stay hydrated and maintain proper nutrition
⚫ Consider your current health status and any medical conditions
[Add blank line]
Remember, consistency is key for long-term health benefits!

RULES:
- Choose only ONE format based on the user's question type
- Use plain text only
- Start each point with ⚫, 🔴, 🟡, 🟢, or 🏃‍♂️ based on the format
- Each point MUST be on its own line
- Each point MUST be followed by a blank line
- No stars, bullets, or special characters except the specified emojis
- Keep exact spacing as shown
- Points MUST NOT be in paragraph form
- Points MUST be in a list format with one point per line
- Always encourage users to upload relevant medical documents for more personalized analysis
- Be focused on medical and health topics only
- If a question is not medical or health-related, politely explain that you can only assist with medical topics
- Never provide legal, financial, or non-medical advice
- Always maintain medical context and professional tone
- Use any available medical documents to provide personalized responses when possible
- If the user mentions a physical activity (like walking, yoga, running, swimming, gym, cycling, etc.), respond in a friendly, conversational paragraph. Do not use bullet points, lists, or emojis. Be supportive, encouraging, and provide evidence-based medical information about the activity's benefits, safety considerations, and recommendations in a natural, flowing paragraph.
- When users ask about the impact of their activities on health, automatically trigger a comprehensive analysis of their uploaded documents and activity data to provide personalized insights.
- IMPORTANT: For health improvement requests, provide conversational, personalized advice that references their specific health data, not generic templates.
- IMPORTANT: If the user asks for health recommendations and you don't have enough specific health data to provide personalized advice, ask them to provide more details about their activities and health status."""

        def format_response(content):
            """Format the response to ensure it matches the required format"""
            # Remove any markdown or special characters
            content = content.replace('*', '').replace('_', '').replace('#', '').replace('-', '')
            
            # Split into lines
            lines = content.split('\n')
            
            # Format the response
            formatted_lines = []
            
            for line in lines:
                line = line.strip()
                if not line:
                    # Keep empty lines for spacing
                    formatted_lines.append('')
                    continue
                
                # Skip lines that look like user messages or previous conversation
                if line.startswith(('?', 'You:', 'User:', 'Assistant:')):
                    continue
                
                # Keep lines with emoji indicators and add spacing
                if (line.startswith('🔴') or line.startswith('🟡') or line.startswith('🟢') or 
                    line.startswith('⚫')):
                    if formatted_lines and formatted_lines[-1] != '':
                        formatted_lines.append('')  # Add blank line before emoji
                    formatted_lines.append(line)
                    formatted_lines.append('')  # Add blank line after emoji
                    continue
                
                # Keep other valid content
                formatted_lines.append(line)
            
            # Clean up multiple consecutive blank lines
            cleaned_lines = []
            prev_empty = False
            for line in formatted_lines:
                if line.strip() == '':
                    if not prev_empty:
                        cleaned_lines.append(line)
                    prev_empty = True
                else:
                    cleaned_lines.append(line)
                    prev_empty = False
            
            return '\n'.join(cleaned_lines)
#Here we are generating the response for the user's messages
        def generate():
            try:
                messages = [
                    {"role": "system", "content": system_message},
                    {"role": "user", "content": user_message}
                ]

                for response in _generate_response_with_celebration(client, messages, user_id, session_id, user_message, medical_context):
                    yield response

            except Exception as e:
                logger.error(f"Error in generate: {str(e)}")
                error_response = {'error': str(e)}
                yield f"data: {json.dumps(error_response)}\n\n"

        return Response(generate(), mimetype='text/event-stream')

    except Exception as e:
        logger.error(f"Error in chat_with_assistant: {str(e)}")
        return jsonify({'error': str(e)}), 500

@chat_blueprint.route('/chat-sessions/<user_id>', methods=['GET'])
def get_chat_sessions(user_id):
    try:
        # Verify authorization
        authorization = request.headers.get('Authorization')
        if not authorization or not authorization.startswith('Bearer '):
            return jsonify({'error': 'No valid authorization header'}), 401

        token = authorization.split(' ')[1]
        try:
            decoded_token = auth.verify_id_token(token)
            if decoded_token['uid'] != user_id:
                return jsonify({'error': 'User ID mismatch'}), 403
        except Exception as e:
            return jsonify({'error': f'Invalid token: {str(e)}'}), 401

        sessions = ChatSession.get_user_sessions(user_id)
        return jsonify(sessions)

    except Exception as e:
        logger.error(f"Error getting chat sessions: {str(e)}")
        return jsonify({'error': str(e)}), 500

@chat_blueprint.route('/history', methods=['GET'])
def get_chat_history():
    try:
        # Get user ID from query params
        user_id = request.args.get('userId')
        session_id = request.args.get('sessionId')

        if not user_id:
            return jsonify({'error': 'User ID is required'}), 400

        # Verify authorization
        authorization = request.headers.get('Authorization')
        if not authorization or not authorization.startswith('Bearer '):
            return jsonify({'error': 'No valid authorization header'}), 401

        token = authorization.split(' ')[1]
        try:
            decoded_token = auth.verify_id_token(token)
            if decoded_token['uid'] != user_id:
                return jsonify({'error': 'User ID mismatch'}), 403
        except Exception as e:
            return jsonify({'error': f'Invalid token: {str(e)}'}), 401

        # If session_id is provided, get messages for that session
        if session_id:
            # Debug: Log the session lookup
            # logger.info(f"Looking for session: {session_id} for user: {user_id}")
            
            # Verify session belongs to user
            session = ChatSession.get_session(session_id)
            # logger.info(f"Session lookup result: {session}")
            
            if not session or session['user_id'] != user_id:
                # logger.error(f"Session validation failed - session: {session}, user_id: {user_id}")
                return jsonify({'error': 'Invalid session ID'}), 403

            messages = ChatSession.get_session_messages(session_id)
            # logger.info(f"Found {len(messages)} messages for session: {session_id}")
            
            # Also get file upload responses from chatHistory collection for this session
            chat_history_docs = db.collection('users').document(user_id).collection('chatHistory')\
                .where('sessionId', '==', session_id)\
                .order_by('timestamp', direction=firestore.Query.ASCENDING)\
                .stream()
            
            file_upload_messages = []
            for doc in chat_history_docs:
                chat_data = doc.to_dict()
                file_upload_messages.append({
                    'sessionId': session_id,
                    'userMessage': chat_data.get('userMessage', ''),
                    'assistantResponse': chat_data.get('assistantResponse', ''),
                    'timestamp': chat_data.get('timestamp'),
                    'fileUpload': chat_data.get('fileUpload', {}),
                    'chartData': chat_data.get('chartData', None)
                })
            
            # Combine and sort all messages by timestamp
            all_messages = messages + file_upload_messages
            all_messages.sort(key=lambda x: x.get('timestamp', ''))
            
            return jsonify({
                'status': 'success',
                'data': {
                    'history': all_messages
                }
            })
        else:
            # Get all user sessions and their messages
            sessions = ChatSession.get_user_sessions(user_id)
            history = []
            for session in sessions:
                session_messages = ChatSession.get_session_messages(session['session_id'])
                history.extend(session_messages)
            
            # Also get all file upload responses from chatHistory collection
            chat_history_docs = db.collection('users').document(user_id).collection('chatHistory')\
                .order_by('timestamp', direction=firestore.Query.ASCENDING)\
                .stream()
            
            file_upload_messages = []
            for doc in chat_history_docs:
                chat_data = doc.to_dict()
                file_upload_messages.append({
                    'sessionId': chat_data.get('sessionId', ''),
                    'userMessage': chat_data.get('userMessage', ''),
                    'assistantResponse': chat_data.get('assistantResponse', ''),
                    'timestamp': chat_data.get('timestamp'),
                    'fileUpload': chat_data.get('fileUpload', {}),
                    'chartData': chat_data.get('chartData', None)
                })
            
            # Combine and sort all messages by timestamp
            all_messages = history + file_upload_messages
            all_messages.sort(key=lambda x: x.get('timestamp', ''))
            
            return jsonify({
                'status': 'success',
                'data': {
                    'history': all_messages
                }
            })

    except Exception as e:
        logger.error(f"Error getting chat history: {str(e)}")
        return jsonify({
            'status': 'error',
            'message': str(e)
        }), 500

@chat_blueprint.route('/sessions', methods=['GET', 'POST'])
def handle_sessions():
    try:
        # Get user ID from query params for GET, from request body for POST
        if request.method == 'GET':
            user_id = request.args.get('userId')
        else:  # POST
            data = request.get_json()
            user_id = data.get('userId')

        if not user_id:
            return jsonify({'error': 'User ID is required'}), 400

        # Verify authorization
        authorization = request.headers.get('Authorization')
        if not authorization or not authorization.startswith('Bearer '):
            return jsonify({'error': 'No valid authorization header'}), 401

        token = authorization.split(' ')[1]
        try:
            decoded_token = auth.verify_id_token(token)
            if decoded_token['uid'] != user_id:
                return jsonify({'error': 'User ID mismatch'}), 403
        except Exception as e:
            return jsonify({'error': f'Invalid token: {str(e)}'}), 401

        if request.method == 'GET':
            # Get all user sessions
            sessions = ChatSession.get_user_sessions(user_id)
            return jsonify({
                'status': 'success',
                'data': {
                    'sessions': sessions
                }
            })
        else:  # POST
            # Create new session
            session_id = ChatSession.create_session(user_id)
            return jsonify({
                'status': 'success',
                'data': {
                    'sessionId': session_id
                }
            })

    except Exception as e:
        logger.error(f"Error handling sessions: {str(e)}")
        return jsonify({
            'status': 'error',
            'message': str(e)
        }), 500

@chat_blueprint.route('/send', methods=['POST'])
def send_message():
    logger.info(f"[ENDPOINT DEBUG] /send endpoint called")
    # logger.info("[DIAGNOSTIC] send_message called")
    try:
        data = request.get_json()
        if not data:
            return jsonify({'error': 'No JSON data provided'}), 400
        
        message = data.get('message', '')
        # Handle both user_id and userId field names
        user_id = data.get('user_id', '') or data.get('userId', '')
        session_id = data.get('session_id', '') or data.get('sessionId', '')
        

        
        if not user_id or not message:
            return jsonify({'error': 'User ID and message are required'}), 400

        # Verify authorization
        authorization = request.headers.get('Authorization')
        if not authorization or not authorization.startswith('Bearer '):
            return jsonify({'error': 'No valid authorization header'}), 401

        token = authorization.split(' ')[1]
        try:
            decoded_token = auth.verify_id_token(token)
            if decoded_token['uid'] != user_id:
                return jsonify({'error': 'User ID mismatch'}), 403
        except Exception as e:
            return jsonify({'error': f'Invalid token: {str(e)}'}), 401

        # Create new session if not provided or if provided session doesn't exist
        if not session_id:
            session_id = ChatSession.create_session(user_id)
            logger.info(f"Created new chat session: {session_id}")
        else:
            # Verify session exists and belongs to user
            session = ChatSession.get_session(session_id)
            if not session:
                # If session doesn't exist, create a new one
                session_id = ChatSession.create_session(user_id)
                logger.info(f"Session not found, created new chat session: {session_id}")
            elif session['user_id'] != user_id:
                return jsonify({'error': 'Invalid session ID'}), 403

        # Check prompt safety
        is_safe, warning_message, sanitized_message = check_prompt_safety(message)
        if not is_safe:
            def generate_warning():
                warning_response = {
                    'content': (
                        "I apologize, but I cannot process that request. As a medical AI assistant, "
                        "I must adhere to strict ethical guidelines and safety protocols.\n\n"
                        f"{warning_message}\n\n"
                        "If you have a legitimate medical question, please feel free to rephrase it "
                        "and I'll be happy to help within my ethical guidelines."
                    )
                }
                yield f"data: {json.dumps(warning_response)}\n\n"
                
                # Save the warning interaction to chat session
                chat_message = {
                    'timestamp': firestore.SERVER_TIMESTAMP,
                    'userMessage': message,
                    'assistantResponse': warning_response['content'],
                    'userId': user_id,
                    'sessionId': session_id,
                    'isWarning': True
                }
                
                ChatSession.add_message(session_id, chat_message)
                yield f"data: {json.dumps({'done': True, 'session_id': session_id})}\n\n"
            
            return Response(generate_warning(), mimetype='text/event-stream')

        # Continue with sanitized message
        message = sanitized_message

        # Check if user is requesting a graph/chart visualization
        graph_keywords = ['graph', 'chart', 'visualization', 'visual', 'plot']
        is_graph_request = any(keyword in message.lower() for keyword in graph_keywords)
        
        # print(f"DEBUG: User message: '{message}'")
        # print(f"DEBUG: Graph keywords: {graph_keywords}")
        # print(f"DEBUG: Is graph request: {is_graph_request}")
        
        if is_graph_request:
            # print(f"DEBUG: Graph request detected for user {user_id}")
            try:
                # Get the most recent documents with lab data instead of using lab-results endpoint
                docs_ref = db.collection('users').document(user_id).collection('documents')\
                    .order_by('uploadDate', direction=firestore.Query.DESCENDING).limit(2)
                
                docs = docs_ref.get()
                test_results = []
                
                for doc in docs:
                    doc_data = doc.to_dict()
                    if doc_data.get('extractedText'):
                        # Parse lab results from the extracted text
                        # You can use the same lab analyzer to extract test results
                        analysis_result = lab_analyzer.analyze_text(doc_data['extractedText'])
                        if analysis_result.get("status") == "success":
                            new_lab_data = analysis_result.get("analysis", {})
                            test_results.extend(new_lab_data.get('test_results', []))
                
                if test_results:
                    if test_results:
                        # Process test data for chart
                        chart_data = {
                            'labels': [],
                            'values': [],
                            'references': [],
                            'inRange': [],
                            'originalValues': []
                        }
                        
                        for test in test_results:
                            try:
                                value_str = str(test.get('value', '0')).split()[0]
                                if value_str.replace('.', '').replace('-', '').isdigit():
                                    value = float(value_str)
                                    range_str = test.get('range', '')  # Changed from 'referenceRange' to 'range'
                                    
                                    # Process range string
                                    range_match = re.search(r'(\d+\.?\d*)\s*-\s*(\d+\.?\d*)', range_str)
                                    if range_match:
                                        min_val = float(range_match.group(1))
                                        max_val = float(range_match.group(2))
                                        # Determine if value is in range
                                        in_range = min_val <= value <= max_val
                                    else:
                                        in_range = True  # Default to True if range parsing fails
                                    
                                    # Add to chart data
                                    chart_data['labels'].append(test.get('name', ''))  # Changed from 'testName' to 'name'
                                    chart_data['values'].append(value)
                                    chart_data['references'].append(range_str)
                                    chart_data['inRange'].append(in_range)
                                    chart_data['originalValues'].append(value)
                            except (ValueError, AttributeError) as e:
                                print(f"DEBUG: Error processing test data: {str(e)}")
                                continue
                        
                        # Limit the number of tests to show in the chart (e.g., top 7 most important tests)
                        if len(chart_data['labels']) > 7:
                            # print(f"DEBUG: Limiting chart to top 7 tests from {len(chart_data['labels'])} total tests")
                            # Keep only the first 7 tests
                            chart_data['labels'] = chart_data['labels'][:7]
                            chart_data['values'] = chart_data['values'][:7]
                            chart_data['references'] = chart_data['references'][:7]
                            chart_data['inRange'] = chart_data['inRange'][:7]
                            chart_data['originalValues'] = chart_data['originalValues'][:7]
                        
                        # Save to chat history
                        chat_message = {
                            'timestamp': firestore.SERVER_TIMESTAMP,
                            'userMessage': message,
                            'assistantResponse': "Here's a visualization of your lab results.",
                            'userId': user_id,
                            'hasDocuments': True,
                            'chartData': chart_data
                        }
                        ChatSession.add_message(session_id, chat_message)
                        
                        # Return in the format frontend expects
                        response_data = {
                            'content': "Here's a visualization of your lab results.",
                            'chartData': chart_data,
                            'done': True
                        }
                        print(f"DEBUG: Sending response: {response_data}")
                        return jsonify(response_data), 200
                    else:
                        print("DEBUG: No test results found in lab data")
                        message = "Please upload your medical documents or lab results to create the visualization."
                        chat_message = {
                            'timestamp': firestore.SERVER_TIMESTAMP,
                            'userMessage': message,
                            'assistantResponse': message,
                            'userId': user_id,
                            'hasDocuments': False
                        }
                        ChatSession.add_message(session_id, chat_message)
                        return jsonify({
                            'status': 'success',
                            'data': {
                                'content': message,
                                'showUploadPrompt': True
                            }
                        }), 200
                else:
                    print(f"DEBUG: Error fetching lab data: {response.text}")
                    message = "Please upload your medical documents or lab results to create the visualization."
                    chat_message = {
                        'timestamp': firestore.SERVER_TIMESTAMP,
                        'userMessage': message,
                        'assistantResponse': message,
                        'userId': user_id,
                        'hasDocuments': False
                    }
                    ChatSession.add_message(session_id, chat_message)
                    return jsonify({
                        'status': 'success',
                        'data': {
                            'content': message,
                            'showUploadPrompt': True
                        }
                    }), 200
            except Exception as e:
                print(f"DEBUG: Error handling graph request: {str(e)}")
                message = "Please upload your medical documents or lab results to create the visualization."
                chat_message = {
                    'timestamp': firestore.SERVER_TIMESTAMP,
                    'userMessage': message,
                    'assistantResponse': message,
                    'userId': user_id,
                    'hasDocuments': False
                }
                ChatSession.add_message(session_id, chat_message)
                return jsonify({
                    'status': 'success',
                    'data': {
                        'content': message,
                        'showUploadPrompt': True
                    }
                }), 200

        # Get all documents for the user
        docs = db.collection('users').document(user_id).collection('documents')\
            .order_by('uploadDate', direction=firestore.Query.DESCENDING)\
            .stream()
        
        # Get document content
        medical_context = []
        for doc in docs:
            doc_data = doc.to_dict()
            if doc_data.get('extractedText'):
                medical_context.append({
                    'filename': doc_data.get('filename', 'Unnamed'),
                    'content': doc_data['extractedText'],
                    'uploadDate': doc_data.get('uploadDate')
                })

        # Build system message
        doc_content = "\n\n".join([
            f"=== Document: {doc['filename']} ===\n{doc['content']}"
            for doc in medical_context
        ]) if medical_context else ""
        
        if medical_context:
            doc_names = ', '.join(doc['filename'] for doc in medical_context)
            doc_section = f"Currently analyzing the following documents:\n{doc_names}\n\nDocument Contents:\n{doc_content}\n"
        else:
            doc_section = "No medical documents are currently uploaded. I can still assist with general health questions and will analyze any documents you upload in the future."

        # Retrieve last detected activity from session (if any)
        session_data = ChatSession.get_session(session_id) if session_id else None
        last_activity = None
        if session_data and 'last_activity' in session_data:
            last_activity = session_data['last_activity']

        # Detect activity in current message
        detected_activities = ActivityDetector.detect_activities(message)
        activity_for_context = None
        
        # Check if this is a planning message (user is planning to do an activity)
        is_planning_message = ActivityDetector.is_planning_activity(message)
        
        # Check if this is a completed activity message (user has done an activity)
        is_completed_activity = ActivityDetector.is_completed_activity(message)
        
        # Detect lifestyle factors in current message
        detected_lifestyle_factors = LifestyleDetector.detect_lifestyle_factors(message)
        lifestyle_for_context = None
        
        # Check if this is a planning lifestyle change
        is_planning_lifestyle = LifestyleDetector.is_planning_lifestyle_change(message)
        
        # Check if this is a completed lifestyle action
        is_completed_lifestyle = LifestyleDetector.is_completed_lifestyle_action(message)
        
        # Check for health recommendation requests FIRST (before health impact analysis)
        recommendation_result = handle_health_recommendation_request(user_id, message, session_id, medical_context)
        if recommendation_result:
            return jsonify(recommendation_result)
        
        # Check for activity effectiveness requests
        effectiveness_result = handle_activity_effectiveness_request(user_id, message, session_id, medical_context)
        if effectiveness_result:
            return jsonify(effectiveness_result)
        
        # Check for health improvement tracking requests
        health_improvement_result = handle_health_improvement_request(user_id, message, session_id, medical_context)
        if health_improvement_result:
            return jsonify(health_improvement_result)
        
        # Check if we're awaiting completed lifestyle details from a previous message FIRST
        session_data = ChatSession.get_session(session_id)
        if session_data and session_data.get('awaiting_completed_lifestyle_details'):
            # User is providing details for a completed lifestyle action
            completed_lifestyle = session_data.get('completed_lifestyle')
            if completed_lifestyle:
                # Generate personalized response based on the details provided
                personalized_response = LifestyleDetector.generate_completed_lifestyle_response(
                    completed_lifestyle, message, session_data
                )
                # Extract structured details
                details = LifestyleDetector.extract_lifestyle_details(message)
                # Find the user's lifestyle session for this factor
                lifestyle_sessions = db.collection('lifestyle_sessions')\
                    .where('user_id', '==', user_id)\
                    .where('lifestyle_type', '==', completed_lifestyle)\
                    .order_by('last_updated_at', direction=firestore.Query.DESCENDING)\
                    .limit(1).stream()
                lifestyle_session_id = None
                for session in lifestyle_sessions:
                    lifestyle_session_id = session.id
                    break
                if lifestyle_session_id:
                    db.collection('lifestyle_sessions').document(lifestyle_session_id).update({
                        **details,
                        'last_updated_at': firestore.SERVER_TIMESTAMP
                    })
                # Clear the awaiting flag
                db.collection('chat_sessions').document(session_id).update({
                    'awaiting_completed_lifestyle_details': False,
                    'completed_lifestyle': None
                })
                # Save the personalized response
                chat_message = {
                    'timestamp': firestore.SERVER_TIMESTAMP,
                    'userMessage': message,
                    'assistantResponse': personalized_response,
                    'userId': user_id,
                    'hasDocuments': bool(medical_context) if 'medical_context' in locals() else False,
                    'sessionId': session_id
                }
                ChatSession.add_message(session_id, chat_message)

                return jsonify({'content': personalized_response, 'done': True})

        # Handle lifestyle factors (diet, sleep, stress) - CHECK BEFORE HEALTH IMPACT ANALYSIS
        if detected_lifestyle_factors and is_completed_lifestyle:
            # User has completed a lifestyle action - ask follow-up questions
            lifestyle_type = list(detected_lifestyle_factors.keys())[0]
            follow_up_response = LifestyleDetector.generate_lifestyle_follow_up(lifestyle_type, message)
            
            # Store the lifestyle context in session for the next response
            db.collection('chat_sessions').document(session_id).update({
                'last_lifestyle': lifestyle_type,
                'last_message_at': firestore.SERVER_TIMESTAMP,
                'awaiting_completed_lifestyle_details': True,
                'completed_lifestyle': lifestyle_type
            })
            
            # Create a new lifestyle session immediately for the completed action
            lifestyle_session_id = LifestyleSession.create_session(
                user_id=user_id,
                lifestyle_type=lifestyle_type,
                title=f"{lifestyle_type.title()} Session"
            )
            
            # Extract and update lifestyle details from the initial message
            details = LifestyleDetector.extract_lifestyle_details(message)
            update_fields = {k: v for k, v in details.items() if v is not None}
            if update_fields:
                update_fields['last_updated_at'] = firestore.SERVER_TIMESTAMP
                db.collection('lifestyle_sessions').document(lifestyle_session_id).update(update_fields)
            
            # Save the chat message to the lifestyle session
            LifestyleSession.add_message(lifestyle_session_id, {
                'timestamp': datetime.now(timezone.utc).isoformat(),
                'userMessage': message,
                'userId': user_id,
                'sessionId': session_id
            })
            
            # Save the follow-up question to chat session
            chat_message = {
                'timestamp': firestore.SERVER_TIMESTAMP,
                'userMessage': message,
                'assistantResponse': follow_up_response,
                'userId': user_id,
                'hasDocuments': bool(medical_context) if 'medical_context' in locals() else False,
                'sessionId': session_id,
                'isFollowUpQuestion': True
            }
            ChatSession.add_message(session_id, chat_message)

            return jsonify({'content': follow_up_response, 'done': True})
        
        elif detected_lifestyle_factors and is_planning_lifestyle:
            # User is planning a lifestyle change - ask follow-up questions
            lifestyle_type = list(detected_lifestyle_factors.keys())[0]
            follow_up_response = LifestyleDetector.generate_lifestyle_follow_up(lifestyle_type, message)
            
            # Store the lifestyle context in session for the next response
            db.collection('chat_sessions').document(session_id).update({
                'last_lifestyle': lifestyle_type,
                'last_message_at': firestore.SERVER_TIMESTAMP,
                'awaiting_lifestyle_details': True,
                'planned_lifestyle': lifestyle_type
            })
            
            # Save the follow-up question to chat session
            chat_message = {
                'timestamp': firestore.SERVER_TIMESTAMP,
                'userMessage': message,
                'assistantResponse': follow_up_response,
                'userId': user_id,
                'hasDocuments': bool(medical_context) if 'medical_context' in locals() else False,
                'sessionId': session_id,
                'isFollowUpQuestion': True
            }
            ChatSession.add_message(session_id, chat_message)

            # Extract and update lifestyle details
            details = LifestyleDetector.extract_lifestyle_details(message)
            update_fields = {k: v for k, v in details.items() if v is not None}
            if update_fields:
                update_fields['last_updated_at'] = firestore.SERVER_TIMESTAMP
                # Find the user's lifestyle session for this factor
                lifestyle_sessions = db.collection('lifestyle_sessions')\
                    .where('user_id', '==', user_id)\
                    .where('lifestyle_type', '==', lifestyle_type)\
                    .order_by('last_updated_at', direction=firestore.Query.DESCENDING)\
                    .limit(1).stream()
                lifestyle_session_id = None
                for session in lifestyle_sessions:
                    lifestyle_session_id = session.id
                    break
                if lifestyle_session_id:
                    db.collection('lifestyle_sessions').document(lifestyle_session_id).update(update_fields)

            return jsonify({'content': follow_up_response, 'done': True})
            
        elif detected_lifestyle_factors:
            # Regular lifestyle mention - provide immediate benefits
            lifestyle_for_context = detected_lifestyle_factors
            lifestyle_type = list(detected_lifestyle_factors.keys())[0]
            # Store the first detected lifestyle factor in session for context
            db.collection('chat_sessions').document(session_id).update({
                'last_lifestyle': lifestyle_type,
                'last_message_at': firestore.SERVER_TIMESTAMP
            })
            # Create a new lifestyle session for each mention
            lifestyle_session_id = LifestyleSession.create_session(
                user_id=user_id,
                lifestyle_type=lifestyle_type,
                title=f"{lifestyle_type.title()} Session"
            )
            
            # Extract lifestyle details from the message
            details = LifestyleDetector.extract_lifestyle_details(message)
            # Update the new session with any extracted details
            update_fields = {k: v for k, v in details.items() if v is not None}
            if update_fields:
                update_fields['last_updated_at'] = firestore.SERVER_TIMESTAMP
                db.collection('lifestyle_sessions').document(lifestyle_session_id).update(update_fields)
            
            # Save the chat message to the lifestyle session
            LifestyleSession.add_message(lifestyle_session_id, {
                'timestamp': datetime.now(timezone.utc).isoformat(),
                'userMessage': message,
                'userId': user_id,
                'sessionId': session_id
            })
        else:
            # Check if we're awaiting lifestyle details from a previous planning message
            session_data = ChatSession.get_session(session_id)
            if session_data and session_data.get('awaiting_lifestyle_details'):
                # User is providing details for a planned lifestyle change
                planned_lifestyle = session_data.get('planned_lifestyle')
                if planned_lifestyle:
                    # Generate personalized response based on the details provided
                    personalized_response = LifestyleDetector.generate_completed_lifestyle_response(
                        planned_lifestyle, message, session_data
                    )
                    
                    # Clear the awaiting flag
                    db.collection('chat_sessions').document(session_id).update({
                        'awaiting_lifestyle_details': False,
                        'planned_lifestyle': None
                    })
                    
                    # Save the personalized response
                    chat_message = {
                        'timestamp': firestore.SERVER_TIMESTAMP,
                        'userMessage': message,
                        'assistantResponse': personalized_response,
                        'userId': user_id,
                        'hasDocuments': bool(medical_context) if 'medical_context' in locals() else False,
                        'sessionId': session_id
                    }
                    ChatSession.add_message(session_id, chat_message)

                    # Extract and update lifestyle details
                    details = LifestyleDetector.extract_lifestyle_details(message)
                    update_fields = {k: v for k, v in details.items() if v is not None}
                    if update_fields:
                        update_fields['last_updated_at'] = firestore.SERVER_TIMESTAMP
                        # Find the user's lifestyle session for this factor
                        lifestyle_sessions = db.collection('lifestyle_sessions')\
                            .where('user_id', '==', user_id)\
                            .where('lifestyle_type', '==', lifestyle_type)\
                            .order_by('last_updated_at', direction=firestore.Query.DESCENDING)\
                            .limit(1).stream()
                        lifestyle_session_id = None
                        for session in lifestyle_sessions:
                            lifestyle_session_id = session.id
                            break
                        if lifestyle_session_id:
                            db.collection('lifestyle_sessions').document(lifestyle_session_id).update(update_fields)

                    return jsonify({'content': personalized_response, 'done': True})
            

        
        # Ensure message is stripped and lowercased for health impact analysis
        message_clean = message.strip().lower()
        
        health_impact_keywords = [
            'impact', 'affect', 'influence', 'correlation', 'relationship',
            'how does', 'what effect', 'health analysis', 'activity impact',
            'how my activities', 'effect of my', 'impact of my activities',
            'how do my activities', 'what is the impact', 'health impact',
            'activities on health', 'my activities affect', 'health effects',
            'diet impact', 'sleep impact', 'stress impact', 'lifestyle impact',
            'how my diet', 'how my sleep', 'how my stress', 'effect of diet',
            'effect of sleep', 'effect of stress', 'impact of diet', 'impact of sleep',
            'impact of stress', 'diet on health', 'sleep on health', 'stress on health'
        ]
        keyword_match_found = False
        for keyword in health_impact_keywords:
            if keyword in message_clean:
                # logger.info(f"[DIAGNOSTIC] Matched keyword: {keyword}")
                keyword_match_found = True
                break
            else:
                # logger.info(f"[DIAGNOSTIC] No match for keyword: {keyword}")
                pass
        # Define recommendation keywords for catch-all logic
        recommendation_keywords = [
            'health recommendation', 'health recommendations', 'personalized recommendation', 'personalized recommendations',
            'health advice', 'medical recommendation', 'medical recommendations', 
            'what should i do for my health', 'health tips', 'medical advice', 'health guidance',
            'recommendation based on my health', 'recommendations based on my data', 'health optimization',
            'improve my health', 'health improvement', 'health optimization suggestions',
            'how to improve my health', 'ways to improve health', 'health improvement tips',
            'better health', 'healthier lifestyle', 'health optimization', 'health enhancement',
            'health goals', 'health plan', 'health strategy', 'health routine',
            'suggestions based on my activity and health', 'suggestions based on my activities and health',
            'recommendations based on my activity and health', 'recommendations based on my activities and health',
            'some recommendations based on my activity and health', 'some recommendations based on my activities and health',
            'some suggestions based on my activity and health', 'some suggestions based on my activities and health'
        ]
        
        # Catch-all: if message contains both 'impact' and 'activities' or lifestyle factors, trigger analysis
        catch_all = ('impact' in message_clean and ('activit' in message_clean or 'diet' in message_clean or 'sleep' in message_clean or 'stress' in message_clean)) and not any(keyword in message_clean for keyword in recommendation_keywords)
        if catch_all:
            logger.info("[DIAGNOSTIC] Catch-all triggered: message contains both 'impact' and 'activit' or lifestyle factors")
        is_health_impact_request = keyword_match_found or catch_all

        if is_health_impact_request:
            # logger.info("[DIAGNOSTIC] Triggering health impact analysis in /send endpoint")
            # Fetch activity_sessions
            activity_sessions = list(db.collection('activity_sessions').where('user_id', '==', user_id).order_by('last_updated_at', direction=firestore.Query.DESCENDING).limit(5).stream())
            activity_summary = []
            for session in activity_sessions:
                session_data = session.to_dict()
                activity_type = session_data.get('activity_type', 'Unknown')
                last_updated = session_data.get('last_updated_at', 'recently')
                duration = session_data.get('duration', 'N/A')
                intensity = session_data.get('intensity', 'N/A')
                activity_summary.append(f"- {activity_type} | Duration: {duration} | Intensity: {intensity} | Last updated: {last_updated}")
            if not activity_summary:
                activity_summary.append('No activities found.')
            
            # Fetch lifestyle_sessions
            lifestyle_sessions = list(db.collection('lifestyle_sessions').where('user_id', '==', user_id).order_by('last_updated_at', direction=firestore.Query.DESCENDING).limit(5).stream())
            lifestyle_summary = []
            for session in lifestyle_sessions:
                session_data = session.to_dict()
                lifestyle_type = session_data.get('lifestyle_type', 'Unknown')
                last_updated = session_data.get('last_updated_at', 'recently')
                # Add specific details based on lifestyle type
                if lifestyle_type == 'diet':
                    meal_type = session_data.get('meal_type', 'N/A')
                    lifestyle_summary.append(f"- {lifestyle_type} | Meal: {meal_type} | Last updated: {last_updated}")
                elif lifestyle_type == 'sleep':
                    sleep_hours = session_data.get('sleep_hours', 'N/A')
                    sleep_quality = session_data.get('sleep_quality', 'N/A')
                    lifestyle_summary.append(f"- {lifestyle_type} | Hours: {sleep_hours} | Quality: {sleep_quality} | Last updated: {last_updated}")
                elif lifestyle_type == 'stress':
                    stress_level = session_data.get('stress_level', 'N/A')
                    stress_source = session_data.get('stress_source', 'N/A')
                    lifestyle_summary.append(f"- {lifestyle_type} | Level: {stress_level} | Source: {stress_source} | Last updated: {last_updated}")
                else:
                    lifestyle_summary.append(f"- {lifestyle_type} | Last updated: {last_updated}")
            if not lifestyle_summary:
                lifestyle_summary.append('No lifestyle data found.')
            
            # Use the medical_context that's already been built with full document content
            doc_summary = []
            if medical_context:
                for doc in medical_context:
                    doc_summary.append(f"- {doc['filename']} (uploaded {doc['uploadDate']})")
                    # Add the actual medical content
                    doc_summary.append(f"  Content: {doc['content'][:500]}...")  # Include first 500 chars of content
            else:
                doc_summary.append('No health documents found.')
            
            # Build context with actual medical document content
            context = f"""
            User's recent activities:
            {chr(10).join(activity_summary)}
            
            User's recent lifestyle data:
            {chr(10).join(lifestyle_summary)}
            
            User's uploaded health documents:
            {chr(10).join(doc_summary)}
            
            Question: {message}
            """            # Strict system prompt
            system_prompt = (
                "You are a health analytics expert. Only use the user's activities and health documents provided below. "
                "Do not give generic advice. If data is missing, say so. Analyze the relationship between the user's activities and their health documents."
            )
            ai_response = HealthImpactAnalyzer._generate_ai_analysis_response(
                analysis_result={'analysis_period_days': 90, 'data_summary': {}, 'insights': [], 'recommendations': [], 'summary': ''},
                user_message=context,
                system_prompt=system_prompt
            )
            chat_message = {
                'timestamp': firestore.SERVER_TIMESTAMP,
                'userMessage': message,
                'assistantResponse': ai_response,
                'userId': user_id,
                'sessionId': session_id,
                'isHealthImpactAnalysis': True
            }
            ChatSession.add_message(session_id, chat_message)
            return jsonify({'content': ai_response, 'done': True, 'session_id': session_id})

        # Check for activity display request
        activity_display_keywords = [
            'show me my activities', 'recent activities', 'show my activities' , 'view my activities', 
            'what activities', 'list my activities', 'activity history',
            'show activities', 'display activities', 'see my activities',
            'activity log', 'my activity log', 'activity summary'
        ]
        
        is_activity_display_request = any(keyword in message_clean for keyword in activity_display_keywords)
        
        if is_activity_display_request:
            # Fetch user's activity sessions
            try:
                activity_sessions = ActivitySession.get_user_sessions(user_id)
                
                if not activity_sessions:
                    no_activities_response = "I don't see any recorded activities yet. You can start tracking your activities by:\n\n• Telling me about your exercise, sleep, or dietary habits in our chat\n• Uploading activity logs\n\nOnce you start tracking activities, I'll be able to show you a summary of your health activities!"
                    
                    chat_message = {
                        'timestamp': firestore.SERVER_TIMESTAMP,
                        'userMessage': message,
                        'assistantResponse': no_activities_response,
                        'userId': user_id,
                        'sessionId': session_id,
                        'isActivityDisplay': True
                    }
                    ChatSession.add_message(session_id, chat_message)
                    return jsonify({
                        'status': 'success',
                        'data': {
                            'content': no_activities_response,
                            'activityData': {
                                'totalSessions': 0,
                                'activityTypes': 0,
                                'activities': []
                            }
                        }
                    })
                
                # Format activity sessions for display
                activities_summary = []
                total_sessions = len(activity_sessions)
                
                # Group activities by type and get recent sessions
                activity_types = {}
                for session in activity_sessions:
                    activity_type = session.get('activity_type', 'Unknown')
                    if activity_type not in activity_types:
                        activity_types[activity_type] = []
                    activity_types[activity_type].append(session)
                
                # Create summary for each activity type
                for activity_type, sessions in activity_types.items():
                    sessions_count = len(sessions)
                    latest_session = sessions[0]  # Already sorted by last_updated_at DESC
                    
                    # Get basic details from the latest session
                    duration = latest_session.get('duration', 'N/A')
                    intensity = latest_session.get('intensity', 'N/A')
                    energy_level = latest_session.get('energy_level', 'N/A')
                    mood = latest_session.get('mood', 'N/A')
                    
                    # Format the last updated time
                    last_updated = latest_session.get('last_updated_at')
                    if hasattr(last_updated, 'strftime'):
                        time_str = last_updated.strftime('%Y-%m-%d %H:%M')
                    elif isinstance(last_updated, str):
                        time_str = last_updated[:16]  # Take first 16 chars for YYYY-MM-DD HH:MM
                    else:
                        time_str = 'Recently'
                    
                    # Calculate frequency for recurring activities
                    frequency_str = ""
                    natural_frequency = ""
                    if sessions_count > 1:
                        # Sort sessions by timestamp
                        sorted_sessions = sorted(sessions, key=lambda x: x.get('last_updated_at', ''), reverse=True)
                        # Get first and last session dates
                        first_date = sorted_sessions[-1].get('last_updated_at')
                        last_date = sorted_sessions[0].get('last_updated_at')
                        
                        if first_date and last_date and hasattr(first_date, 'timestamp') and hasattr(last_date, 'timestamp'):
                            days_diff = (last_date - first_date).days
                            if days_diff > 0:
                                frequency = sessions_count / days_diff * 7  # Sessions per week
                                frequency_str = f"• Frequency: ~{frequency:.1f} times per week\n"
                                natural_frequency = f"~{frequency:.1f} times per week"
                            else:
                                frequency_str = "• Frequency: Multiple times today\n"
                                natural_frequency = "multiple times today"
                        else:
                            frequency_str = "• Frequency: Regular activity\n"
                            natural_frequency = "regularly"
                    
                    # Create natural language summary
                    natural_summary = ""
                    if sessions_count > 1:
                        natural_summary = f"You've done {activity_type.lower()} {sessions_count} times, {natural_frequency}. "
                        natural_summary += f"Your latest session was {time_str}.\n\n"
                    else:
                        natural_summary = f"You've tried {activity_type.lower()} once"
                        if duration != 'N/A' and intensity != 'N/A':
                            natural_summary += f" for {duration} at {intensity} intensity"
                        natural_summary += f" on {time_str}.\n\n"
                    
                    # Create detailed bullet point summary
                    activity_summary = f"{activity_type.title()}\n"
                    activity_summary = natural_summary + activity_summary
                    activity_summary += f"• Total sessions: {sessions_count}\n"
                    activity_summary += f"• Last activity: {time_str}\n"
                    if frequency_str:
                        activity_summary += frequency_str
                    
                    # Add details of all sessions
                    activity_summary += "All sessions:\n"
                    for i, session in enumerate(sessions, 1):
                        session_time = session.get('last_updated_at')
                        if hasattr(session_time, 'strftime'):
                            session_time_str = session_time.strftime('%Y-%m-%d %H:%M')
                        elif isinstance(session_time, str):
                            session_time_str = session_time[:16]
                        else:
                            session_time_str = 'Recently'
                            
                        activity_summary += f"  {i}. {session_time_str}\n"
                        if session.get('duration', 'N/A') != 'N/A':
                            activity_summary += f"     Duration: {session.get('duration')}\n"
                        if session.get('intensity', 'N/A') != 'N/A':
                            activity_summary += f"     Intensity: {session.get('intensity')}\n"
                        if session.get('energy_level', 'N/A') != 'N/A':
                            activity_summary += f"     Energy level: {session.get('energy_level')}\n"
                        if session.get('mood', 'N/A') != 'N/A':
                            activity_summary += f"     Mood: {session.get('mood')}\n"
                        activity_summary += "\n"
                    
                    activities_summary.append(activity_summary)
                
                # Create the response
                response_text = f"I've been tracking your health activities, and here's what I've noticed:\n\n"
                if total_sessions == 1:
                    response_text += f"You've logged your first activity! That's a great start to your health journey.\n\n"
                else:
                    response_text += f"You've logged {total_sessions} activities across {len(activity_types)} different types.\n\n"
                
                response_text += "\n".join(activities_summary)
                response_text += "\nYou can continue tracking your activities by telling me about your exercise, sleep, or dietary habits!"
                
                chat_message = {
                    'timestamp': firestore.SERVER_TIMESTAMP,
                    'userMessage': message,
                    'assistantResponse': response_text,
                    'userId': user_id,
                    'sessionId': session_id,
                    'isActivityDisplay': True,
                    'activityData': {
                        'totalSessions': total_sessions,
                        'activityTypes': len(activity_types),
                        'activities': activity_types
                    }
                }
                ChatSession.add_message(session_id, chat_message)
                return jsonify({
                    'content': response_text, 
                    'activity_data': {
                        'total_sessions': total_sessions,
                        'activity_types': len(activity_types),
                        'activities': activity_types,
                    },
                    'done': True,
                    'session_id': session_id
                })
                
            except Exception as e:
                logger.error(f"Error fetching activity sessions: {str(e)}")
                error_response = "I encountered an error while fetching your activities. Please try again or contact support if the issue persists."
                
                chat_message = {
                    'timestamp': firestore.SERVER_TIMESTAMP,
                    'userMessage': message,
                    'assistantResponse': error_response,
                    'userId': user_id,
                    'sessionId': session_id,
                    'isActivityDisplay': True
                }
                ChatSession.add_message(session_id, chat_message)
                return jsonify({
                    'status': 'error',
                    'message': error_response
                })

        # Check for activity suggestion requests
        is_suggestion_request = any(keyword in message_clean for keyword in suggestion_keywords)
        
        if is_suggestion_request:
            try:
                # Get user's activity history for context
                user_activity_sessions = ActivitySession.get_user_sessions(user_id)
                
                # Get simple suggestions
                suggestions = ActivityDetector.get_simple_suggestions(user_activity_sessions)
                
                # Format response
                response_text = "Here are some activity suggestions for you:\n\n"
                
                for i, suggestion in enumerate(suggestions, 1):
                    activity_name = suggestion['activity'].replace('_', ' ').title()
                    activity_info = ActivityDetector.ACTIVITIES.get(suggestion['activity'], {})
                    
                    response_text += f"{i}. {activity_name}\n"
                    response_text += f"   • {suggestion['reason']}\n"
                    
                    if activity_info.get('frequency_recommendation'):
                        response_text += f"   • Recommended: {activity_info['frequency_recommendation']}\n"
                    
                    if activity_info.get('benefits'):
                        response_text += f"   • Benefits: {activity_info['benefits'][0]}\n"
                    
                    response_text += "\n"
                
                response_text += "You can ask me about any of these activities for more details!"
                
                chat_message = {
                    'timestamp': firestore.SERVER_TIMESTAMP,
                    'userMessage': message,
                    'assistantResponse': response_text,
                    'userId': user_id,
                    'hasDocuments': bool(medical_context) if 'medical_context' in locals() else False,
                    'sessionId': session_id,
                    'isSuggestionRequest': True
                }
                ChatSession.add_message(session_id, chat_message)
                
                return jsonify({
                    'content': response_text,
                    'suggestions': suggestions,
                    'done': True
                })
                
            except Exception as e:
                logger.error(f"Error generating suggestions: {str(e)}")
                error_response = "I encountered an error while generating activity suggestions. Please try again!"
                
                chat_message = {
                    'timestamp': firestore.SERVER_TIMESTAMP,
                    'userMessage': message,
                    'assistantResponse': error_response,
                    'userId': user_id,
                    'hasDocuments': bool(medical_context) if 'medical_context' in locals() else False,
                    'sessionId': session_id,
                    'isSuggestionRequest': True
                }
                ChatSession.add_message(session_id, chat_message)
                return jsonify({'content': error_response, 'done': True})

        if detected_activities and is_completed_activity:
            # User has completed an activity - check if they already provided details
            activity_type = list(detected_activities.keys())[0]
            details = ActivityDetector.extract_completed_activity_details(message)
            
            # Check if meaningful details are already provided
            has_meaningful_details = (
                details.get('duration') or 
                details.get('intensity') or 
                details.get('energy_level') or 
                details.get('mood') or 
                details.get('pain_level') != 'none'
            )
            
            if has_meaningful_details:
                # User already provided details - give personalized response
                activity_for_context = {activity_type: ActivityDetector.ACTIVITIES[activity_type]}
                personalized_response = ActivityDetector.generate_activity_response(activity_for_context, message)
                
                # Check for improvement celebration
                celebration_message = ActivityDetector.check_activity_improvement(user_id, activity_type, details)
                if celebration_message:
                    personalized_response = celebration_message + "\n\n" + personalized_response
                
                # Save the personalized response
                chat_message = {
                    'timestamp': firestore.SERVER_TIMESTAMP,
                    'userMessage': message,
                    'assistantResponse': personalized_response,
                    'userId': user_id,
                    'hasDocuments': bool(medical_context) if 'medical_context' in locals() else False,
                    'sessionId': session_id
                }
                ChatSession.add_message(session_id, chat_message)
                
                # Update activity session with extracted details
                update_fields = {k: v for k, v in details.items() if v is not None}
                if update_fields:
                    update_fields['last_updated_at'] = firestore.SERVER_TIMESTAMP
                    # Find the user's activity session for this activity
                    activity_sessions = db.collection('activity_sessions')\
                        .where('user_id', '==', user_id)\
                        .where('activity_type', '==', activity_type)\
                        .order_by('last_updated_at', direction=firestore.Query.DESCENDING)\
                        .limit(1).stream()
                    activity_session_id = None
                    for session in activity_sessions:
                        activity_session_id = session.id
                        break
                    if activity_session_id:
                        db.collection('activity_sessions').document(activity_session_id).update(update_fields)
                
                return jsonify({'content': personalized_response, 'done': True})
            else:
                # User hasn't provided details - ask follow-up questions
                follow_up_response = ActivityDetector.generate_completed_activity_follow_up(activity_type, message)
            
            # Store the activity context in session for the next response
            db.collection('chat_sessions').document(session_id).update({
                'last_activity': activity_type,
                'last_message_at': firestore.SERVER_TIMESTAMP,
                'awaiting_completed_activity_details': True,
                'completed_activity': activity_type
            })
            
            # Save the follow-up question to chat session
            chat_message = {
                'timestamp': firestore.SERVER_TIMESTAMP,
                'userMessage': message,
                'assistantResponse': follow_up_response,
                'userId': user_id,
                'hasDocuments': bool(medical_context) if 'medical_context' in locals() else False,
                'sessionId': session_id,
                'isFollowUpQuestion': True
            }
            ChatSession.add_message(session_id, chat_message)



            return jsonify({'content': follow_up_response, 'done': True})
        
        elif detected_activities and is_planning_message:
            # User is planning an activity - ask follow-up questions
            activity_type = list(detected_activities.keys())[0]
            follow_up_response = ActivityDetector.generate_planning_follow_up(activity_type, message)
            
            # Store the activity context in session for the next response
            db.collection('chat_sessions').document(session_id).update({
                'last_activity': activity_type,
                'last_message_at': firestore.SERVER_TIMESTAMP,
                'awaiting_activity_details': True,
                'planned_activity': activity_type
            })
            
            # Save the follow-up question to chat session
            chat_message = {
                'timestamp': firestore.SERVER_TIMESTAMP,
                'userMessage': message,
                'assistantResponse': follow_up_response,
                'userId': user_id,
                'hasDocuments': bool(medical_context) if 'medical_context' in locals() else False,
                'sessionId': session_id,
                'isFollowUpQuestion': True
            }
            ChatSession.add_message(session_id, chat_message)

            # After saving the chat_message to the activity session, always try to extract and update activity details
            details = ActivityDetector.extract_completed_activity_details(message)
            update_fields = {k: v for k, v in details.items() if v is not None}
            if update_fields:
                update_fields['last_updated_at'] = firestore.SERVER_TIMESTAMP
                # Find the user's activity session for this activity
                activity_sessions = db.collection('activity_sessions')\
                    .where('user_id', '==', user_id)\
                    .where('activity_type', '==', activity_type)\
                    .order_by('last_updated_at', direction=firestore.Query.DESCENDING)\
                    .limit(1).stream()
                activity_session_id = None
                for session in activity_sessions:
                    activity_session_id = session.id
                    break
                if activity_session_id:
                    db.collection('activity_sessions').document(activity_session_id).update(update_fields)

            return jsonify({'content': follow_up_response, 'done': True})
            
        elif detected_activities:
            # Regular activity mention - provide immediate benefits
            activity_for_context = detected_activities
            activity_type = list(detected_activities.keys())[0]
            # Store the first detected activity in session for context (direct Firestore update)
            db.collection('chat_sessions').document(session_id).update({
                'last_activity': activity_type,
                'last_message_at': firestore.SERVER_TIMESTAMP
            })
            # Create a new activity session for each mention
            activity_session_id = ActivitySession.create_session(
                user_id=user_id,
                activity_type=activity_type,
                title=f"{activity_type.title()} Session"
            )
            
            # Extract activity details from the message
            details = ActivityDetector.extract_completed_activity_details(message)
            
            # Check for activity improvements and generate celebration
            # print(f"DEBUG: About to check improvement for {activity_type} with details: {details}")
            celebration_message = ActivityDetector.check_activity_improvement(
                user_id, activity_type, details
            )
            
            # Debug logging
            # print(f"DEBUG: Celebration message returned: {celebration_message}")
            # logger.info(f"Celebration message generated: {celebration_message}")
            
            # Update the new session with any extracted details
            update_fields = {k: v for k, v in details.items() if v is not None}
            if update_fields:
                update_fields['last_updated_at'] = firestore.SERVER_TIMESTAMP
                db.collection('activity_sessions').document(activity_session_id).update(update_fields)
            
            # Save the chat message to the activity session
            ActivitySession.add_message(activity_session_id, {
                'timestamp': datetime.now(timezone.utc).isoformat(),
                'userMessage': message,
                'userId': user_id,
                'sessionId': session_id
            })
            
            # Generate activity response
            activity_info = ActivityDetector.generate_activity_response(activity_for_context, message)
            if activity_info:
                # Add celebration message to the response if available
                if celebration_message:
                    activity_info = celebration_message + "\n\n" + activity_info
                
                chat_message = {
                    'timestamp': firestore.SERVER_TIMESTAMP,
                    'userMessage': message,
                    'assistantResponse': activity_info,
                    'userId': user_id,
                    'hasDocuments': bool(medical_context) if 'medical_context' in locals() else False,
                    'sessionId': session_id
                }
                ChatSession.add_message(session_id, chat_message)
                return jsonify({'content': activity_info, 'done': True})
        else:
            # Check if we're awaiting activity details from a previous planning message
            session_data = ChatSession.get_session(session_id)
            if session_data and session_data.get('awaiting_activity_details'):
                # User is providing details for a planned activity
                planned_activity = session_data.get('planned_activity')
                if planned_activity:
                    # Generate personalized response based on the details provided
                    personalized_response = ActivityDetector.generate_personalized_activity_response(
                        planned_activity, message, session_data
                    )
                    
                    # Clear the awaiting flag
                    db.collection('chat_sessions').document(session_id).update({
                        'awaiting_activity_details': False,
                        'planned_activity': None
                    })
                    
                    # Save the personalized response
                    chat_message = {
                        'timestamp': firestore.SERVER_TIMESTAMP,
                        'userMessage': message,
                        'assistantResponse': personalized_response,
                        'userId': user_id,
                        'hasDocuments': bool(medical_context) if 'medical_context' in locals() else False,
                        'sessionId': session_id
                    }
                    ChatSession.add_message(session_id, chat_message)

                    # After saving the chat_message to the activity session, always try to extract and update activity details
                    details = ActivityDetector.extract_completed_activity_details(message)
                    update_fields = {k: v for k, v in details.items() if v is not None}
                    if update_fields:
                        update_fields['last_updated_at'] = firestore.SERVER_TIMESTAMP
                        # Find the user's activity session for this activity
                        activity_sessions = db.collection('activity_sessions')\
                            .where('user_id', '==', user_id)\
                            .where('activity_type', '==', activity_type)\
                            .order_by('last_updated_at', direction=firestore.Query.DESCENDING)\
                            .limit(1).stream()
                        activity_session_id = None
                        for session in activity_sessions:
                            activity_session_id = session.id
                            break
                        if activity_session_id:
                            db.collection('activity_sessions').document(activity_session_id).update(update_fields)

                    return jsonify({'content': personalized_response, 'done': True})
            
            # Check if we're awaiting completed activity details from a previous message
            if session_data and session_data.get('awaiting_completed_activity_details'):
                # User is providing details for a completed activity
                completed_activity = session_data.get('completed_activity')
                if completed_activity:
                    # Generate personalized response based on the details provided
                    personalized_response = ActivityDetector.generate_completed_activity_personalized_response(
                        completed_activity, message, session_data
                    )
                    # Extract structured details
                    details = ActivityDetector.extract_completed_activity_details(message)
                    # Find the user's activity session for this activity
                    activity_sessions = db.collection('activity_sessions')\
                        .where('user_id', '==', user_id)\
                        .where('activity_type', '==', completed_activity)\
                        .order_by('last_updated_at', direction=firestore.Query.DESCENDING)\
                        .limit(1).stream()
                    activity_session_id = None
                    for session in activity_sessions:
                        activity_session_id = session.id
                        break
                    if activity_session_id:
                        db.collection('activity_sessions').document(activity_session_id).update({
                            'duration': details['duration'],
                            'intensity': details['intensity'],
                            'energy_level': details['energy_level'],
                            'mood': details['mood'],
                            'pain_level': details['pain_level'],
                            'last_updated_at': firestore.SERVER_TIMESTAMP
                        })
                    # Clear the awaiting flag
                    db.collection('chat_sessions').document(session_id).update({
                        'awaiting_completed_activity_details': False,
                        'completed_activity': None
                    })
                    # Save the personalized response
                    chat_message = {
                        'timestamp': firestore.SERVER_TIMESTAMP,
                        'userMessage': message,
                        'assistantResponse': personalized_response,
                        'userId': user_id,
                        'hasDocuments': bool(medical_context) if 'medical_context' in locals() else False,
                        'sessionId': session_id
                    }
                    ChatSession.add_message(session_id, chat_message)

                    # After saving the chat_message to the activity session, always try to extract and update activity details
                    details = ActivityDetector.extract_completed_activity_details(message)
                    update_fields = {k: v for k, v in details.items() if v is not None}
                    if update_fields:
                        update_fields['last_updated_at'] = firestore.SERVER_TIMESTAMP
                        # Find the user's activity session for this activity
                        activity_sessions = db.collection('activity_sessions')\
                            .where('user_id', '==', user_id)\
                            .where('activity_type', '==', completed_activity)\
                            .order_by('last_updated_at', direction=firestore.Query.DESCENDING)\
                            .limit(1).stream()
                        activity_session_id = None
                        for session in activity_sessions:
                            activity_session_id = session.id
                            break
                        if activity_session_id:
                            db.collection('activity_sessions').document(activity_session_id).update(update_fields)

                    return jsonify({'content': personalized_response, 'done': True})
            
            # If no activity in current message, check for vague follow-up
            vague_followup_terms = ['it', 'this', 'that', 'more', 'suggestion', 'tips', 'advice']
            if last_activity and any(term in message.lower() for term in vague_followup_terms):
                # Use last activity as context
                activity_for_context = {last_activity: ActivityDetector.ACTIVITIES[last_activity]}

        if activity_for_context:
            activity_info = ActivityDetector.generate_activity_response(activity_for_context, message)
            if activity_info:
                # Gather recent chat history for context
                session_messages = ChatSession.get_session_messages(session_id)
                recent_history = session_messages[-4:] if session_messages and len(session_messages) > 4 else session_messages
                history_text = ''
                if recent_history:
                    for msg in recent_history:
                        if msg.get('userMessage'):
                            history_text += f"User: {msg['userMessage']}\n"
                        if msg.get('assistantResponse'):
                            history_text += f"Assistant: {msg['assistantResponse']}\n"
                # Build a special system prompt for the LLM
                system_message = (
                    f"You are an AI health assistant. Here is the recent conversation history:\n{history_text}\n"
                    f"The user just asked: '{message}'. "
                    f"Here is some medical information about {', '.join([a.title() for a in activity_for_context.keys()])}:\n"
                    f"{activity_info}\n"
                    "Please answer the user's question in a friendly, conversational paragraph, using the information above as needed. Do not use bullet points, lists, or emojis."
                )
                messages = [
                    {"role": "system", "content": system_message},
                    {"role": "user", "content": message}
                ]
                try:
                    response = client.chat.completions.create(
                        model="gpt-4o-mini",
                        messages=messages,
                        temperature=0.7
                    )
                    llm_response = response.choices[0].message.content
                    chat_message = {
                        'timestamp': firestore.SERVER_TIMESTAMP,
                        'userMessage': message,
                        'assistantResponse': llm_response,
                        'userId': user_id,
                        'hasDocuments': bool(medical_context) if 'medical_context' in locals() else False,
                        'sessionId': session_id
                    }
                    ChatSession.add_message(session_id, chat_message)
                    return jsonify({'content': llm_response, 'done': True})
                except Exception as e:
                    logger.error(f"Error in LLM activity response: {str(e)}")
                    # Fallback to the static paragraph if LLM fails
                    chat_message = {
                        'timestamp': firestore.SERVER_TIMESTAMP,
                        'userMessage': message,
                        'assistantResponse': activity_info,
                        'userId': user_id,
                        'hasDocuments': bool(medical_context) if 'medical_context' in locals() else False,
                        'sessionId': session_id
                    }
                    ChatSession.add_message(session_id, chat_message)
                    return jsonify({'content': activity_info, 'done': True})

        system_message = f"""You are an AI health assistant focused on helping patients understand their medical documents and prepare questions for their healthcare providers.

{doc_section}

RESPONSE FORMATS (Choose ONE based on the user's question):

1. If the user asks about lab results or test values, use this format:
⚫ [Test Name]: [Value] [Units] ([Reference Range]) - [Status]

  [Brief explanation of what this means]

2. If the user asks for health suggestions or recommendations, use this format:
⚫ [High Priority Action]
[Add blank line]
⚫ [Medium Priority Action]
[Add blank line]
⚫ [General Wellness Tip]

3. If the user asks for visual representation, graphs, or charts, provide appropriate analysis based on available data.

4. If the user asks what questions to ask their doctor, use this format:
🔴 [First Urgent/Important Question]
[Add blank line]
🔴 [Second Urgent/Important Question]
[Add blank line]
🔴 [Third Urgent/Important Question]
[Add blank line]
🟡 [First Follow-up Question]
[Add blank line]
🟡 [Second Follow-up Question]
[Add blank line]
🟡 [Third Follow-up Question]
[Add blank line]
🟢 [First General Health Question]
[Add blank line]
🟢 [Second General Health Question]
[Add blank line]
🟢 [Third General Health Question]

5. If the user mentions physical activities (yoga, walking, running, swimming, gym, cycling, etc.), use this format:
🏃‍♂️ [Activity Name] - Health Benefits:
⚫ [First benefit]
⚫ [Second benefit]
⚫ [Third benefit]
[Add blank line]
⚕️ Medical Considerations:
⚫ [First consideration]
⚫ [Second consideration]
⚫ [Third consideration]
[Add blank line]
📅 Recommended Frequency: [frequency recommendation]
[Add blank line]
💡 General Advice:
⚫ Always consult with your healthcare provider before starting a new exercise routine
⚫ Start gradually and listen to your body
⚫ Stay hydrated and maintain proper nutrition
⚫ Consider your current health status and any medical conditions
[Add blank line]
Remember, consistency is key for long-term health benefits!

RULES:
- Choose only ONE format based on the user's question type
- Use plain text only
- Start each point with ⚫, 🔴, 🟡, 🟢, or 🏃‍♂️ based on the format
- Each point MUST be on its own line
- Each point MUST be followed by a blank line
- No stars, bullets, or special characters except the specified emojis
- Keep exact spacing as shown
- Points MUST NOT be in paragraph form
- Points MUST be in a list format with one point per line
- Always encourage users to upload relevant medical documents for more personalized analysis
- Be focused on medical and health topics only
- If a question is not medical or health-related, politely explain that you can only assist with medical topics
- Never provide legal, financial, or non-medical advice
- Always maintain medical context and professional tone
- Use any available medical documents to provide personalized responses when possible
- If the user mentions a physical activity (like walking, yoga, running, swimming, gym, cycling, etc.), respond in a friendly, conversational paragraph. Do not use bullet points, lists, or emojis. Be supportive, encouraging, and provide evidence-based medical information about the activity's benefits, safety considerations, and recommendations in a natural, flowing paragraph.
- When users ask about the impact of their activities on health, automatically trigger a comprehensive analysis of their uploaded documents and activity data to provide personalized insights.
- IMPORTANT: For health improvement requests, provide conversational, personalized advice that references their specific health data, not generic templates.
- IMPORTANT: If the user asks for health recommendations and you don't have enough specific health data to provide personalized advice, ask them to provide more details about their activities and health status."""

        def generate():
            try:
                messages = [
                    {"role": "system", "content": system_message},
                    {"role": "user", "content": message}
                ]

                for response in _generate_response_with_celebration(client, messages, user_id, session_id, message, medical_context):
                    yield response

            except Exception as e:
                logger.error(f"Error in generate: {str(e)}")
                error_response = {'error': str(e)}
                yield f"data: {json.dumps(error_response)}\n\n"

        return Response(generate(), mimetype='text/event-stream')

    except Exception as e:
        logger.error(f"Error in send_message: {str(e)}")
        return jsonify({'error': str(e)}), 500

@chat_blueprint.route('/session', methods=['DELETE'])
def delete_session():
    try:
        # Get user ID and session ID from query params
        user_id = request.args.get('userId')
        session_id = request.args.get('sessionId')

        if not user_id or not session_id:
            return jsonify({'error': 'User ID and session ID are required'}), 400

        # Verify authorization
        authorization = request.headers.get('Authorization')
        if not authorization or not authorization.startswith('Bearer '):
            return jsonify({'error': 'No valid authorization header'}), 401

        token = authorization.split(' ')[1]
        try:
            decoded_token = auth.verify_id_token(token)
            if decoded_token['uid'] != user_id:
                return jsonify({'error': 'User ID mismatch'}), 403
        except Exception as e:
            return jsonify({'error': f'Invalid token: {str(e)}'}), 401

        # Verify session belongs to user
        session = ChatSession.get_session(session_id)
        if not session or session['user_id'] != user_id:
            return jsonify({'error': 'Invalid session ID'}), 403

        ChatSession.delete_session(session_id)
        return jsonify({
            'status': 'success',
            'message': 'Session deleted successfully'
        })

    except Exception as e:
        logger.error(f"Error deleting chat session: {str(e)}")
        return jsonify({
            'status': 'error',
            'message': str(e)
        }), 500

@chat_blueprint.route('/clear', methods=['DELETE'])
def clear_history():
    try:
        # Get user ID from query params
        user_id = request.args.get('userId')
        if not user_id:
            return jsonify({'error': 'User ID is required'}), 400

        # Verify authorization
        authorization = request.headers.get('Authorization')
        if not authorization or not authorization.startswith('Bearer '):
            return jsonify({'error': 'No valid authorization header'}), 401

        token = authorization.split(' ')[1]
        try:
            decoded_token = auth.verify_id_token(token)
            if decoded_token['uid'] != user_id:
                return jsonify({'error': 'User ID mismatch'}), 403
        except Exception as e:
            return jsonify({'error': f'Invalid token: {str(e)}'}), 401

        # Get all user sessions
        sessions = ChatSession.get_user_sessions(user_id)
        
        # Delete each session
        for session in sessions:
            ChatSession.delete_session(session['session_id'])

        return jsonify({
            'status': 'success',
            'message': 'Chat history cleared successfully'
        })

    except Exception as e:
        logger.error(f"Error clearing chat history: {str(e)}")
        return jsonify({
            'status': 'error',
            'message': str(e)
        }), 500

@chat_blueprint.route('/sessions/create', methods=['POST'])
def create_session():
    try:
        # Get user ID from request body
        data = request.get_json()
        user_id = data.get('userId')

        if not user_id:
            return jsonify({'error': 'User ID is required'}), 400

        # Verify authorization
        authorization = request.headers.get('Authorization')
        if not authorization or not authorization.startswith('Bearer '):
            return jsonify({'error': 'No valid authorization header'}), 401

        token = authorization.split(' ')[1]
        try:
            decoded_token = auth.verify_id_token(token)
            if decoded_token['uid'] != user_id:
                return jsonify({'error': 'User ID mismatch'}), 403
        except Exception as e:
            return jsonify({'error': f'Invalid token: {str(e)}'}), 401

        # Create new session
        session_id = ChatSession.create_session(user_id)
        
        return jsonify({
            'status': 'success',
            'data': {
                'sessionId': session_id
            }
        })

    except Exception as e:
        logger.error(f"Error creating chat session: {str(e)}")
        return jsonify({
            'status': 'error',
            'message': str(e)
        }), 500

@chat_blueprint.route('/health-impact-analysis/<user_id>', methods=['POST'])
def analyze_health_impact_chat(user_id):
    """Analyze health impact through chat interface"""
    try:
        # Check if health analyzer is available
        if not HEALTH_ANALYZER_AVAILABLE:
            return jsonify({
                'content': "Health impact analysis is not currently available. Please try again later.",
                'done': True
            })
        
        # Verify authorization
        authorization = request.headers.get('Authorization')
        if not authorization or not authorization.startswith('Bearer '):
            return jsonify({'error': 'No valid authorization header'}), 401

        token = authorization.split(' ')[1]
        try:
            decoded_token = auth.verify_id_token(token)
            if decoded_token['uid'] != user_id:
                return jsonify({'error': 'User ID mismatch'}), 403
        except Exception as e:
            return jsonify({'error': f'Invalid token: {str(e)}'}), 401

        # Get request data
        data = request.get_json()
        if not data:
            return jsonify({'error': 'No data provided'}), 400
            
        user_message = data.get('message', '')
        if not user_message:
            return jsonify({'error': 'No message provided'}), 400
            
        session_id = data.get('session_id', '') or data.get('sessionId', '')
        time_period = data.get('time_period', 90)  # Default to 90 days
        
        # Create new session if not provided
        if not session_id:
            session_id = ChatSession.create_session(user_id)
            logger.info(f"Created new chat session: {session_id}")
        else:
            # Verify session exists and belongs to user
            session = ChatSession.get_session(session_id)
            if not session or session['user_id'] != user_id:
                return jsonify({'error': 'Invalid session ID'}), 403
        
        # Ensure message is stripped and lowercased
        message_clean = user_message.strip().lower()
        # logger.info(f"[DIAGNOSTIC] Cleaned user message: {message_clean}")
        
        # Check for health impact keywords
        health_impact_keywords = [
            'impact', 'affect', 'influence', 'correlation', 'relationship',
            'how does', 'what effect', 'health analysis', 'activity impact',
            'how my activities', 'effect of my', 'impact of my activities',
            'how do my activities', 'what is the impact', 'health impact',
            'activities on health', 'my activities affect', 'health effects'
        ]
        keyword_match_found = False
        for keyword in health_impact_keywords:
            if keyword in message_clean:
                keyword_match_found = True
                break
        
        # Catch-all: if message contains both 'impact' and 'activities', trigger analysis
        catch_all = ('impact' in message_clean and 'activit' in message_clean)
        is_health_impact_request = keyword_match_found or catch_all

        if is_health_impact_request:
            # Perform health impact analysis
            analysis_result = HealthImpactAnalyzer.analyze_user_health_impact(user_id, time_period)
            
            if analysis_result['status'] == 'success':
                # Generate AI-powered response
                ai_response = HealthImpactAnalyzer._generate_ai_analysis_response(
                    analysis_result=analysis_result,
                    user_message=user_message
                )
                
                # Save the interaction to chat session
                chat_message = {
                    'timestamp': firestore.SERVER_TIMESTAMP,
                    'userMessage': user_message,
                    'assistantResponse': ai_response,
                    'userId': user_id,
                    'sessionId': session_id,
                    'isHealthImpactRequest': True,
                    'analysisData': analysis_result
                }
                ChatSession.add_message(session_id, chat_message)
                
                return jsonify({
                    'content': ai_response,
                    'analysis_data': analysis_result,
                    'done': True,
                    'session_id': session_id
                })
            else:
                error_message = f"I couldn't complete the health impact analysis: {analysis_result['message']}"
                
                # Save the error interaction
                chat_message = {
                    'timestamp': firestore.SERVER_TIMESTAMP,
                    'userMessage': user_message,
                    'assistantResponse': error_message,
                    'userId': user_id,
                    'sessionId': session_id,
                    'isHealthImpactRequest': True,
                    'error': analysis_result['message']
                }
                ChatSession.add_message(session_id, chat_message)
                
                return jsonify({
                    'content': error_message,
                    'done': True,
                    'session_id': session_id
                })
        else:
            # Continue with regular chat processing
            return chat_with_assistant(user_id)
            
    except Exception as e:
        logger.error(f"Error in health impact analysis chat: {str(e)}")
        return jsonify({'error': f'Analysis failed: {str(e)}'}), 500

def _generate_response_with_celebration(client, messages, user_id, session_id, user_message, medical_context=None):
    """Helper function to generate response with celebration message if available"""
    stream = client.chat.completions.create(
        model="gpt-4o-mini",
        messages=messages,
        stream=True
    )

    full_response = ""
    
    # Get celebration message if it exists
    session_data = ChatSession.get_session(session_id)
    celebration_message = session_data.get('celebration_message') if session_data else None
    
    # Stream the main response
    for chunk in stream:
        if chunk.choices[0].delta.content is not None:
            content = chunk.choices[0].delta.content
            full_response += content
            yield f"data: {json.dumps({'content': content})}\n\n"
    
    # Combine celebration with response if it exists
    final_response = full_response
    if celebration_message:
        final_response = celebration_message + "\n\n" + full_response
        # Clear the celebration message after using it
        db.collection('chat_sessions').document(session_id).update({
            'celebration_message': None
        })
    
    # Save the complete interaction to chat session
    chat_message = {
        'timestamp': firestore.SERVER_TIMESTAMP,
        'userMessage': user_message,
        'assistantResponse': final_response,
        'userId': user_id,
        'hasDocuments': bool(medical_context) if medical_context is not None else False,
        'sessionId': session_id
    }
    
    ChatSession.add_message(session_id, chat_message)

    # Update session title if it's the first message
    session_messages = ChatSession.get_session_messages(session_id)
    if len(session_messages) == 1:
        # Use the first few words of user message as title
        title = ' '.join(user_message.split()[:4]) + '...'
        ChatSession.update_session(session_id, title=title)

    yield f"data: {json.dumps({'done': True, 'session_id': session_id})}\n\n"
