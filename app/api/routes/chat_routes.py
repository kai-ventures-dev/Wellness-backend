from flask import Blueprint, request, jsonify, Response
import logging
from firebase_admin import firestore, auth
from openai import OpenAI
import os

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))

db = firestore.client()

chat_blueprint = Blueprint('chat', __name__)

@chat_blueprint.route('/chat/<user_id>', methods=['POST'])
def chat_with_assistant(user_id):
    try:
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

        data = request.json
        user_message = data.get('message')
        has_documents = data.get('has_documents', False)
        
        if not user_message:
            return jsonify({'error': 'No message provided'}), 400

        upload_keywords = ["upload", "document", "file", "add", "medical record", "how to upload", 
                          "upload document", "upload file", "add document", "add file", "upload medical record",
                          "how can i upload", "how do i upload", "where to upload", "upload my"]
        
        is_asking_about_upload = any(keyword in user_message.lower() for keyword in upload_keywords)
        
        if is_asking_about_upload:
            upload_instructions = """To upload your medical documents:

    1. Go to the Home page by clicking on the "Home" link in the sidebar
    2. In the "Upload Medical Files" section, click the "Browse files" button to select your medical documents (PDF, PNG, JPG, or JPEG)
    3. You can select multiple files at once if needed
    4. After selecting your files, click the "Process Files" button
    5. Wait for the files to be processed - this may take a few moments
    6. Once processing is complete, you'll see a success message
    7. Your documents will now be available for me to analyze and provide personalized insights

    After uploading, you can return to this chat and ask specific questions about your medical records. I'll be able to provide more personalized assistance based on your documents."""

            chat_doc = {
                'timestamp': firestore.SERVER_TIMESTAMP,
                'userMessage': user_message,
                'assistantResponse': upload_instructions,
                'userId': user_id
            }
            
            db.collection('users').document(user_id).collection('chatHistory').add(chat_doc)

            return jsonify({
                'status': 'success',
                'data': {
                    'response': upload_instructions,
                    'timestamp': None
                }
            }), 200

        if not has_documents:
            system_message = """You are an AI health assistant focused on providing general medical information and guidance.

            IMPORTANT GUIDELINES:
            1. Only answer questions related to health, medicine, wellness, and medical terminology
            2. For any non-medical questions, politely redirect the conversation to health topics
            3. Provide clear, easy-to-understand explanations of medical terms and concepts
            4. Always remind users that you cannot provide personalized medical advice or diagnosis
            5. Encourage users to upload their medical documents for more personalized assistance
            6. Be empathetic and supportive while maintaining professionalism
            7. Do not make diagnoses or prescribe treatments
            8. For any questions about specific medical conditions, provide general information only
            
            Remember: You are a general health information assistant until the user uploads their medical documents."""

            response = client.chat.completions.create(
                model="gpt-4o-mini",
                messages=[
                    {"role": "system", "content": system_message},
                    {"role": "user", "content": user_message}
                ],
                temperature=0.7
            )

            assistant_response = response.choices[0].message.content

            chat_doc = {
                'timestamp': firestore.SERVER_TIMESTAMP,
                'userMessage': user_message,
                'assistantResponse': assistant_response,
                'userId': user_id
            }
            
            db.collection('users').document(user_id).collection('chatHistory').add(chat_doc)

            return jsonify({
                'status': 'success',
                'data': {
                    'response': assistant_response,
                    'timestamp': None
                }
            }), 200
            
        medical_context = []
        docs = db.collection('users').document(user_id).collection('documents')\
            .order_by('uploadDate', direction=firestore.Query.DESCENDING).stream()
        
        for doc in docs:
            doc_data = doc.to_dict()
            if 'extractedText' in doc_data:
                medical_context.append(doc_data['extractedText'])

        logger.info(f"Found {len(medical_context)} documents for user {user_id}")

        if not medical_context:
            logger.warning(f"No medical documents found for user {user_id}")
            return jsonify({
                'status': 'success',
                'data': {
                    'response': "I don't see any medical documents in your records yet. Please make sure you've uploaded your medical documents first so I can provide informed responses.",
                    'timestamp': None
                }
            }), 200

        combined_context = "\n\n=== Next Document ===\n\n".join(medical_context)

        system_message = f"""You are an AI health assistant EXCLUSIVELY focused on helping patients understand THEIR medical records provided below.
        ONLY respond to questions directly related to the patient's medical records in the provided context.
        
        IMPORTANT GUIDELINES:
        1. ONLY answer questions about information present in the patient's medical records provided below
        2. For questions unrelated to the patient's records or medical context, politely explain your purpose and redirect to their health data
        3. Vary your redirection responses naturally - never use the exact same phrasing twice
        4. Keep all responses concise, conversational and natural - never sound scripted
        5. Provide clear, plain-language explanations of medical terms and test results
        6. Always include a gentle reminder to consult healthcare providers for medical decisions
        7. Be empathetic while maintaining professionalism
        8. Do not make diagnoses or prescribe treatments
        9. Focus exclusively on explaining information contained in these provided medical records
        10. DO NOT ask the user to upload documents - you already have access to their medical records
        
        MEDICAL CONTEXT:
        {combined_context}
        
        Remember: You are NOT a general information assistant. You are ONLY here to help this patient understand their personal medical records provided above. For ANY topic not found in these records, politely redirect using natural, varied language."""

        def generate():
            try:
                response = client.chat.completions.create(
                    model="gpt-4o-mini",
                    messages=[
                        {"role": "system", "content": system_message},
                        {"role": "user", "content": user_message}
                    ],
                            temperature=0.7,
                            stream=True  # Enable streaming
                        )

                full_response = ""
                for chunk in response:
                    if chunk.choices[0].delta.content:
                        content = chunk.choices[0].delta.content
                        full_response += content
                        yield f"data: {content}\n\n"

                    # After streaming is complete, save to database
                chat_doc = {
                    'timestamp': firestore.SERVER_TIMESTAMP,
                    'userMessage': user_message,
                            'assistantResponse': full_response,
                    'userId': user_id
                }
                
                db.collection('users').document(user_id).collection('chatHistory').add(chat_doc)

            except Exception as e:
                logger.error(f"Error in streaming response: {str(e)}")
                yield f"data: [ERROR] {str(e)}\n\n"

        return Response(generate(), mimetype='text/event-stream')

    except Exception as e:
        logger.error(f"Error in chat endpoint: {str(e)}")
        return jsonify({
            'status': 'error',
            'error': str(e)
        }), 500

@chat_blueprint.route('/chat-history/<user_id>', methods=['GET'])
def get_chat_history(user_id):
    try:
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

        chat_docs = db.collection('users').document(user_id).collection('chatHistory')\
            .order_by('timestamp', direction=firestore.Query.ASCENDING)\
            .limit(50)\
            .stream()

        chat_history = []
        for doc in chat_docs:
            chat_data = doc.to_dict()
            timestamp = chat_data.get('timestamp')
            if timestamp:
                timestamp = timestamp.strftime('%Y-%m-%d %H:%M:%S') if hasattr(timestamp, 'strftime') else None
            
            chat_history.append({
                'id': doc.id,
                'userMessage': chat_data.get('userMessage', ''),
                'assistantResponse': chat_data.get('assistantResponse', ''),
                'timestamp': timestamp
            })

        return jsonify({
            'status': 'success',
            'data': {
                'history': chat_history
            }
        }), 200

    except Exception as e:
        logger.error(f"Error fetching chat history: {str(e)}")
        return jsonify({
            'status': 'error',
            'error': str(e)
        }), 500

@chat_blueprint.route('/chat-clear/<user_id>', methods=['DELETE'])
def clear_chat_history(user_id):
    try:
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

        chat_ref = db.collection('users').document(user_id).collection('chatHistory')
        
        docs = chat_ref.limit(500).get()
        deleted_count = 0

        while docs:
            for doc in docs:
                doc.reference.delete()
                deleted_count += 1
            
            docs = chat_ref.limit(500).get()
            
        logger.info(f"Successfully deleted {deleted_count} chat messages for user {user_id}")

        return jsonify({
            'status': 'success',
            'message': f'Chat history cleared successfully. Deleted {deleted_count} messages.'
        }), 200

    except Exception as e:
        logger.error(f"Error clearing chat history: {str(e)}")
        return jsonify({
            'status': 'error',
            'error': str(e)
        }), 500 