from flask import Blueprint, jsonify, request
import logging
from firebase_admin import firestore
import json
from openai import OpenAI
import os

# Initialize logger
logger = logging.getLogger(__name__)

# Initialize Firestore client
db = firestore.client()

client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))

questions_blueprint = Blueprint('questions', __name__)

@questions_blueprint.route('/generate-questions/<user_id>', methods=['GET'])
def generate_questions(user_id):
    """
    Generate personalized questions based on the user's medical documents and lab results.
    """
    try:
        authorization = request.headers.get('Authorization')
        if not authorization:
            return jsonify({
                'status': 'error',
                'message': 'Authorization header is required'
            }), 401

        # Verify user authentication (you should implement this based on your auth system)
        # verify_firebase_token(authorization)

        # Fetch user's documents from Firestore
        documents = []
        docs_ref = db.collection('users').document(user_id).collection('documents').stream()
        
        # Convert the stream to a list to check if it's empty
        docs_list = list(docs_ref)
        
        if not docs_list:
            return jsonify({
                'status': 'info',
                'message': 'No medical documents found',
                'details': 'Please upload your medical documents first to generate personalized questions.'
            }), 200

        # Process documents if they exist
        for doc in docs_list:
            doc_data = doc.to_dict()
            if 'extractedText' in doc_data:
                documents.append(doc_data['extractedText'])

        # Get lab results
        # commented this because the raw text also includes lab results
        # labs_ref = db.collection('users').document(user_id).collection('labResults').stream()
        # for lab in labs_ref:
        #     lab_data = lab.to_dict()
        #     lab_results.append(lab_data)

        # if not documents and not lab_results:
        if not documents:
            return {
                "status": "success",
                "message": "No medical documents found",
                "questions": [
                    "What is your main reason for visiting the healthcare provider?",
                    "Have you had any recent changes in your health?",
                    "Are you currently taking any medications?",
                    "Do you have any allergies?",
                    "What are your main health concerns?"
                ]
            }

        # Combine all text for analysis
        combined_text = "\n\n".join(documents)
        print("combined_text", combined_text)
        # Add lab results information if available
        # if lab_results:
        #     lab_text = []
        #     for lab in lab_results:
        #         if 'testResults' in lab:
        #             for test in lab['testResults']:
        #                 lab_text.append(f"Test: {test.get('name', 'Unknown Test')}")
        #                 lab_text.append(f"Value: {test.get('value', 'N/A')}")
        #                 lab_text.append(f"Range: {test.get('range', 'N/A')}")
        #                 lab_text.append("")
        #     combined_text += "\n\nLab Results:\n" + "\n".join(lab_text)

        # Create prompt for GPT
        system_prompt = """You are an expert medical assistant analyzing patient records to generate crucial questions 
        for their upcoming healthcare visit. Your goal is to identify significant health concerns and generate specific, 
        relevant questions based ONLY on the information present in their medical documents.

        Important Guidelines:
        1. Only generate questions about issues, symptoms, or conditions explicitly mentioned in their records
        2. Prioritize questions about lab results, concerning symptoms, or ongoing health conditions
        3. Include follow-up questions about previously documented treatments or medications
        4. Focus on changes or trends in their health status
        5. Do not generate generic questions that aren't directly related to their documented medical history
        6. For each question, provide specific context from their records to justify its relevance

        Format the response as a JSON object with:
        {
            "questions": [
                {
                    "question": "Specific, detailed question based on their records",
                    "category": "Lab Results/Symptoms/Medications/Treatment Follow-up",
                    "context": "Specific reference to their medical records that prompted this question",
                    "priority": "High/Medium/Low based on medical significance"
                }
            ]
        }"""

        user_prompt = f"Generate personalized questions based on these medical records to ask the doctor on behalf of the patient:\n\n{combined_text}"

        # Get response from GPT
        response = client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt}
            ],
            response_format={"type": "json_object"},
            temperature=0.7
        )

        # Parse the response
        result = json.loads(response.choices[0].message.content)

        return {
            "status": "success",
            "questions": result["questions"]
        }

    except Exception as e:
        logger.error(f"Error generating questions: {str(e)}")
        return jsonify({
            'status': 'error',
            'message': 'Error generating questions',
            'details': str(e)
        }), 500