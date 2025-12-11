"""
Health Recommendations API Routes
Handles recommendation generation, retrieval, and rating
"""
from flask import Blueprint, request, jsonify
from firebase_admin import auth, firestore
import logging
from app.services.health_recommendation_service import HealthRecommendationService

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

db = firestore.client()

recommendations_blueprint = Blueprint('recommendations', __name__)

@recommendations_blueprint.route('/generate/<user_id>', methods=['POST'])
def generate_recommendations(user_id):
    """Generate personalized health recommendations for a user"""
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

        # Get request data
        data = request.get_json() or {}
        analysis_period = data.get('analysis_period', 90)

        # Generate recommendations
        result = HealthRecommendationService.generate_personalized_recommendations(user_id, analysis_period)

        if result['status'] == 'success':
            return jsonify(result), 200
        else:
            return jsonify(result), 400

    except Exception as e:
        logger.error(f"Error generating recommendations: {str(e)}")
        return jsonify({'error': f'Failed to generate recommendations: {str(e)}'}), 500

@recommendations_blueprint.route('/user/<user_id>', methods=['GET'])
def get_user_recommendations(user_id):
    """Get all recommendations for a user"""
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

        # Get recommendations
        result = HealthRecommendationService.get_user_recommendations(user_id)

        if result['status'] == 'success':
            return jsonify(result), 200
        else:
            return jsonify(result), 400

    except Exception as e:
        logger.error(f"Error getting user recommendations: {str(e)}")
        return jsonify({'error': f'Failed to get recommendations: {str(e)}'}), 500

@recommendations_blueprint.route('/rate/<recommendation_id>', methods=['POST'])
def rate_recommendation(recommendation_id):
    """Rate a specific recommendation (handles both regular and chat recommendations)"""
    try:
        # Verify authorization
        authorization = request.headers.get('Authorization')
        if not authorization or not authorization.startswith('Bearer '):
            return jsonify({'error': 'No valid authorization header'}), 401

        token = authorization.split(' ')[1]
        try:
            decoded_token = auth.verify_id_token(token)
            user_id = decoded_token['uid']
        except Exception as e:
            return jsonify({'error': f'Invalid token: {str(e)}'}), 401

        # Get request data
        data = request.get_json()
        if not data or 'rating' not in data:
            return jsonify({'error': 'Rating is required'}), 400

        rating = data.get('rating')
        comment = data.get('comment', '')

        # Check if it's a chat recommendation ID (starts with 'assistant-' or 'bot-')
        if recommendation_id.startswith('assistant-') or recommendation_id.startswith('bot-'):
            # Handle chat recommendation rating
            # Convert frontend rating format to database format
            if isinstance(rating, str):
                if rating.lower() in ['positive', 'good', 'helpful']:
                    db_rating = 5
                elif rating.lower() in ['negative', 'bad', 'unhelpful']:
                    db_rating = 1
                else:
                    db_rating = 3  # neutral
            else:
                db_rating = rating if isinstance(rating, int) and 1 <= rating <= 5 else 3
            
            # Store chat rating in a separate collection
            chat_rating = {
                'user_id': user_id,
                'recommendation_id': recommendation_id,
                'rating': db_rating,
                'comment': comment,
                'timestamp': firestore.SERVER_TIMESTAMP,
                'type': 'chat_recommendation',
                'original_rating': rating  # Keep original rating format
            }
            
            # Add to chat_ratings collection
            db.collection('chat_ratings').add(chat_rating)
            
            logger.info(f"Chat recommendation rated: {recommendation_id} by user {user_id} with rating {db_rating}")
            
            return jsonify({
                'status': 'success',
                'message': 'Chat recommendation rated successfully',
                'recommendation_id': recommendation_id,
                'rating': db_rating
            }), 200
        
        else:
            # Handle regular recommendation rating (existing logic)
            # Validate rating for regular recommendations
            if not isinstance(rating, int) or rating < 1 or rating > 5:
                return jsonify({'error': 'Rating must be an integer between 1 and 5'}), 400

            # Submit rating using existing service
            result = HealthRecommendationService.rate_recommendation(recommendation_id, user_id, rating, comment)

            if result['status'] == 'success':
                return jsonify(result), 200
            else:
                return jsonify(result), 400

    except Exception as e:
        logger.error(f"Error rating recommendation: {str(e)}")
        return jsonify({'error': f'Failed to submit rating: {str(e)}'}), 500

@recommendations_blueprint.route('/insights/<user_id>', methods=['GET'])
def get_recommendation_insights(user_id):
    """Get insights and statistics about user's recommendations"""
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

        # Get insights
        result = HealthRecommendationService.get_recommendation_insights(user_id)

        if result['status'] == 'success':
            return jsonify(result), 200
        else:
            return jsonify(result), 400

    except Exception as e:
        logger.error(f"Error getting recommendation insights: {str(e)}")
        return jsonify({'error': f'Failed to get insights: {str(e)}'}), 500

@recommendations_blueprint.route('/delete/<recommendation_id>', methods=['DELETE'])
def delete_recommendation(recommendation_id):
    """Delete a specific recommendation"""
    try:
        # Verify authorization
        authorization = request.headers.get('Authorization')
        if not authorization or not authorization.startswith('Bearer '):
            return jsonify({'error': 'No valid authorization header'}), 401

        token = authorization.split(' ')[1]
        try:
            decoded_token = auth.verify_id_token(token)
            user_id = decoded_token['uid']
        except Exception as e:
            return jsonify({'error': f'Invalid token: {str(e)}'}), 401

        # Delete recommendation
        doc_ref = db.collection('users').document(user_id).collection('recommendations').document(recommendation_id)
        doc = doc_ref.get()

        if not doc.exists:
            return jsonify({'error': 'Recommendation not found'}), 404

        doc_ref.delete()

        return jsonify({'message': 'Recommendation deleted successfully'}), 200

    except Exception as e:
        logger.error(f"Error deleting recommendation: {str(e)}")
        return jsonify({'error': f'Failed to delete recommendation: {str(e)}'}), 500 