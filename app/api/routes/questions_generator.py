from flask import Blueprint, jsonify, request
import logging
from firebase_admin import firestore
from openai import OpenAI
import os

logger = logging.getLogger(__name__)

db = firestore.client()

client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))

questions_blueprint = Blueprint('questions', __name__)

@questions_blueprint.route('/generate-questions/<user_id>', methods=['GET'])
def generate_questions(user_id):
    """
    Fetch all generated questions from the database for the user, organized by date.
    """
    try:
        authorization = request.headers.get('Authorization')
        if not authorization:
            return jsonify({
                'status': 'error',
                'message': 'Authorization header is required'
            }), 401

        questions_ref = db.collection('users').document(user_id)\
            .collection('generatedQuestions')\
            .order_by('generatedAt', direction=firestore.Query.DESCENDING)
        
        questions_docs = list(questions_ref.stream())
        
        if not questions_docs:
            return {
                "status": "success",
                "message": "No medical documents found",
                "questions": [{
                    "date": None,
                    "questions": None,
                    "sourceDocuments": []
                }]
            }

        all_questions = []
        for doc in questions_docs:
            doc_data = doc.to_dict()
            all_questions.append({
                "date": doc_data.get('generatedAt'),
                "questions": doc_data.get('questions', []),
                "sourceDocuments": doc_data.get('sourceDocuments', [])
            })

        return {
            "status": "success",
            "questions": all_questions
        }

    except Exception as e:
        logger.error(f"Error fetching questions: {str(e)}")
        return jsonify({
            'status': 'error',
            'message': 'Error fetching questions',
            'details': str(e)
        }), 500