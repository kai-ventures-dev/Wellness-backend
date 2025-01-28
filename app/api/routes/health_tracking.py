from flask import Blueprint, request, jsonify
from firebase_admin import auth, firestore
import logging
from datetime import datetime, timedelta
from ..services.gpt_analysis import analyze_health_data
import re

# Initialize logger
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Initialize Firestore client
db = firestore.client()

health_blueprint = Blueprint('health', __name__)

@health_blueprint.route('/track-action/<user_id>', methods=['POST'])
def track_health_action(user_id):
    try:
        # Get authorization header
        authorization = request.headers.get('Authorization')
        if not authorization or not authorization.startswith('Bearer '):
            return jsonify({'error': 'No valid authorization header'}), 401

        # Verify Firebase token
        token = authorization.split(' ')[1]
        try:
            decoded_token = auth.verify_id_token(token)
            if decoded_token['uid'] != user_id:
                return jsonify({'error': 'User ID mismatch'}), 403
        except Exception as e:
            return jsonify({'error': f'Invalid token: {str(e)}'}), 401

        # Get request data
        data = request.get_json()
        
        # Store in Firestore
        doc_ref = db.collection('users').document(user_id).collection('health_actions').document()
        doc_ref.set({
            'timestamp': firestore.SERVER_TIMESTAMP,
            'action_type': data.get('action_type'),
            'value': data.get('value'),
            'unit': data.get('unit'),
            'notes': data.get('notes', '')
        })

        return jsonify({'message': 'Health action tracked successfully', 'id': doc_ref.id}), 200

    except Exception as e:
        return jsonify({'error': f'Error tracking health action: {str(e)}'}), 500

@health_blueprint.route('/actions/<user_id>', methods=['GET'])
def get_health_actions(user_id):
    try:
        # Get authorization header
        authorization = request.headers.get('Authorization')
        if not authorization or not authorization.startswith('Bearer '):
            return jsonify({'error': 'No valid authorization header'}), 401

        # Verify Firebase token
        token = authorization.split(' ')[1]
        try:
            decoded_token = auth.verify_id_token(token)
            if decoded_token['uid'] != user_id:
                return jsonify({'error': 'User ID mismatch'}), 403
        except Exception as e:
            return jsonify({'error': f'Invalid token: {str(e)}'}), 401

        # Get query parameters
        start_date = request.args.get('start_date')
        end_date = request.args.get('end_date')

        # Query Firestore
        query = db.collection('users').document(user_id).collection('health_actions')
        if start_date:
            query = query.where('timestamp', '>=', start_date)
        if end_date:
            query = query.where('timestamp', '<=', end_date)
        
        actions = []
        for doc in query.stream():
            action_data = doc.to_dict()
            action_data['id'] = doc.id
            actions.append(action_data)

        return jsonify({'actions': actions}), 200

    except Exception as e:
        return jsonify({'error': f'Error retrieving health actions: {str(e)}'}), 500

@health_blueprint.route('/impact-analysis/<user_id>', methods=['GET'])
async def get_impact_analysis(user_id):
    try:
        print("Starting impact analysis for user:", user_id)
        # Get authorization header
        auth_header = request.headers.get('Authorization')
        print("Auth header:", auth_header)
        if not auth_header or not auth_header.startswith('Bearer '):
            return jsonify({'error': 'No valid authorization header'}), 401

        # Get token
        token = auth_header.split(' ')[1]
        print("Token extracted")
        
        # Verify Firebase token
        try:
            print("Verifying token...")
            decoded_token = auth.verify_id_token(token)
            token_user_id = decoded_token['uid']
            print("Token verified for user:", token_user_id)
            
            # Verify user has access
            if token_user_id != user_id:
                return jsonify({'error': 'Unauthorized access'}), 403
                
        except Exception as e:
            print("Token verification failed:", str(e))
            logger.error(f"Token verification failed: {str(e)}")
            return jsonify({'error': 'Invalid token'}), 401

        try:
            print("Getting lab results...")
            # Get lab results
            lab_results = []
            test_analysis = {}
            lab_docs = db.collection('users').document(user_id).collection('labResults').stream()
            for doc in lab_docs:
                lab_data = doc.to_dict()
                if lab_data.get('testResults'):
                    for test in lab_data['testResults']:
                        test_name = test.get('name', '')
                        value = test.get('value', '')
                        range_str = test.get('range', '')
                        
                        # Analyze each test
                        try:
                            range_match = re.search(r'(\d+\.?\d*)\s*-\s*(\d+\.?\d*)', range_str)
                            if range_match and value:
                                min_val = float(range_match.group(1))
                                max_val = float(range_match.group(2))
                                current = float(value.split()[0])
                                
                                if current > max_val:
                                    status = 'HIGH'
                                    analysis = f"Value is {current - max_val} units above normal range"
                                elif current < min_val:
                                    status = 'LOW'
                                    analysis = f"Value is {min_val - current} units below normal range"
                                else:
                                    status = 'NORMAL'
                                    analysis = "Value is within normal range"
                                
                                test_analysis[test_name] = {
                                    'status': status,
                                    'analysis': analysis,
                                    'recommendations': get_test_recommendations(test_name, status)
                                }
                        except (ValueError, AttributeError):
                            continue
                    
                    lab_results.extend(lab_data['testResults'])
            print("Found lab results:", len(lab_results))

            if not lab_results:
                print("No lab results found")
                return jsonify({
                    'status': 'no_results',
                    'message': 'No lab results found for analysis.'
                })

            # Return analysis results
            return jsonify({
                'status': 'success',
                'test_analysis': test_analysis,
                'summary': 'Analysis based on your latest lab results.'
            })

        except Exception as e:
            print("Error in impact analysis:", str(e))
            logger.error(f"Error in impact analysis: {str(e)}")
            return jsonify({
                'status': 'analysis_error',
                'message': 'Unable to complete impact analysis.',
                'error': str(e)
            }), 500

    except Exception as e:
        print("Outer exception:", str(e))
        logger.error(f"Impact analysis error: {str(e)}")
        return jsonify({'error': str(e)}), 500

def get_test_recommendations(test_name, status):
    """Get recommendations based on test name and status"""
    recommendations = {
        'Glucose': {
            'HIGH': [
                'Consider post-meal walks to help lower blood sugar',
                'Focus on low glycemic index foods',
                'Monitor portion sizes of carbohydrate-rich foods'
            ],
            'LOW': [
                'Keep quick-acting carbohydrates handy',
                'Consider eating smaller, more frequent meals',
                'Monitor and track your symptoms'
            ]
        },
        'Cholesterol': {
            'HIGH': [
                'Increase physical activity',
                'Reduce saturated fat intake',
                'Add more fiber to your diet'
            ],
            'LOW': [
                'Include healthy fats in your diet',
                'Consult with your healthcare provider',
                'Consider dietary supplements if recommended'
            ]
        }
    }
    
    # Get recommendations for the test if available
    test_key = next((key for key in recommendations.keys() 
                    if key.lower() in test_name.lower()), None)
    
    if test_key and status in recommendations[test_key]:
        return recommendations[test_key][status]
    
    # Default recommendations if specific ones aren't available
    return [
        'Monitor your values regularly',
        'Maintain a healthy lifestyle',
        'Consult with your healthcare provider for personalized advice'
    ] 