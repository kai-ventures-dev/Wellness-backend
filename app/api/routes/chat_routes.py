from flask import Blueprint, request, jsonify, Response
import logging
from firebase_admin import firestore, auth
from openai import OpenAI
import os
import json

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))

db = firestore.client()

chat_blueprint = Blueprint('chat', __name__)

@chat_blueprint.route('/chat/<user_id>', methods=['POST'])
def chat_with_assistant(user_id):
    try:
        # Log incoming request
        logger.info(f"Received chat request for user {user_id}")
        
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
        has_documents = data.get('has_documents', False)
        
        if not user_message:
            logger.error("No message provided")
            return jsonify({'error': 'No message provided'}), 400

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

        system_message = f"""You are an AI health assistant that can analyze medical records, provide general health information, and create visual representations of health data.

{doc_section}

RESPONSE FORMATS (Choose ONE based on the user's question):

1. If the user asks about lab results or test values, use this format:
⚫ [Test Name]: [Value] [Units] ([Reference Range]) - [Status]
[Add blank line]
  [Brief explanation of what this means]

2. If the user asks for health suggestions or recommendations, use this format:
⚫ [High Priority Action]
[Add blank line]
⚫ [Medium Priority Action]
[Add blank line]
⚫ [General Wellness Tip]

3. If the user asks for visual representation, graphs, or charts and no documents are uploaded, use exactly this response:
Please upload your medical documents or lab results to create the visualization.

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

RULES:
- For any graph/chart/visualization request without documents, use exactly format #3
- Never add additional explanations about visualization capabilities
- Never say you cannot create graphs
- Keep all responses focused and concise
- Choose only ONE format based on the user's question type
- When users request graphs or visual representations and no documents are uploaded, always use format #3
- Use plain text only
- Start each point with 🔴, 🟡, or 🟢 based on priority
- Each question MUST be on its own line
- Each question MUST be followed by a blank line
- No stars, bullets, or special characters
- No markdown or formatting
- Keep exact spacing as shown
- Questions MUST NOT be in paragraph form
- Questions MUST be in a list format with one question per line
- Always mention if a response could be more specific with uploaded medical documents
- Always mention that you can analyze any medical documents they share
- Always encourage users to upload relevant medical documents for more personalized analysis
- Never say you cannot accept file uploads or create graphs
- Be focused on medical and health topics only
- If a question is not medical or health-related, politely explain that you can only assist with medical topics
- Never provide legal, financial, or non-medical advice
- Always maintain medical context and professional tone
- Use any available medical documents to provide personalized responses when possible."""

        def format_response(content):
            """Format the response to ensure it matches the required format"""
            # Remove any markdown or special characters
            content = content.replace('*', '').replace('_', '').replace('#', '').replace('-', '')
            
            # Split into lines
            lines = content.split('\n')
            
            # Format the response
            formatted_lines = []
            in_response_section = False
            
            for line in lines:
                line = line.strip()
                if not line:
                    # Keep empty lines for spacing
                    formatted_lines.append('')
                    continue
                
                # Skip lines that look like user messages or previous conversation
                if line.startswith(('?', 'You:', 'User:', 'Assistant:')):
                    continue
                
                # Keep introductory lines that start with "Sure" or similar
                if line.lower().startswith(('sure', 'here', 'these')):
                    formatted_lines.append(line)
                    formatted_lines.append('')  # Add blank line after intro
                    in_response_section = True
                    continue
                
                # Keep lines with emoji indicators and add spacing
                if line.startswith('🔴') or line.startswith('🟡') or line.startswith('🟢'):
                    if formatted_lines and formatted_lines[-1] != '':
                        formatted_lines.append('')  # Add blank line before emoji
                    formatted_lines.append(line)
                    formatted_lines.append('')  # Add blank line after emoji
                    in_response_section = True
                    continue
                
                # Keep closing/summary lines
                if any(phrase in line.lower() for phrase in ['let me know if', 'based on your', 'these results are', 'these suggestions are']):
                    if formatted_lines and formatted_lines[-1] != '':
                        formatted_lines.append('')  # Add blank line before summary
                    formatted_lines.append(line)
                    continue
                
                # If we're in a response section and the line doesn't look like a question
                if in_response_section and not line.endswith('?') and not any(marker in line for marker in ['?', 'You:', 'User:', 'Assistant:']):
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

        def generate():
            try:
                # Get recent chat history
                chat_history = db.collection('users').document(user_id).collection('chatHistory')\
                    .order_by('timestamp', direction=firestore.Query.DESCENDING)\
                    .limit(5)\
                    .stream()
                
                conversation_context = []
                for chat in chat_history:
                    chat_data = chat.to_dict()
                    # Only include messages that are not the current one
                    if chat_data.get('userMessage') and chat_data.get('userMessage') != user_message:
                        conversation_context.insert(0, {"role": "user", "content": chat_data['userMessage']})
                        if chat_data.get('assistantResponse'):
                            conversation_context.insert(1, {"role": "assistant", "content": chat_data['assistantResponse']})

                # Log the context being sent to GPT
                # logger.info(f"System message length: {len(system_message)}")
                # logger.info(f"Conversation context length: {len(conversation_context)}")
                # logger.info(f"User message: {user_message}")

                # Create the chat completion
                response = client.chat.completions.create(
                    model="gpt-4o-mini",
                    messages=[
                        {"role": "system", "content": system_message},
                        *conversation_context,
                        {"role": "user", "content": user_message}
                    ],
                    temperature=0.7,
                    stream=True
                )

                full_response = ""
                for chunk in response:
                    if chunk.choices[0].delta.content:
                        content = chunk.choices[0].delta.content
                        full_response += content
                        # yield f"data: {json.dumps({'content': content})}\n\n"
                        yield f"data: {json.dumps({'content': content.replace(chr(10), '<br>')})}\n\n"


                # Save chat to database
                chat_doc = {
                    'timestamp': firestore.SERVER_TIMESTAMP,
                    'userMessage': user_message,
                    'assistantResponse': full_response,
                    'userId': user_id,
                    'hasDocuments': bool(medical_context),
                    'documentContext': [
                        {
                            'filename': doc['filename'],
                            'uploadDate': doc['uploadDate']
                        }
                        for doc in medical_context
                    ]
                }
                
                db.collection('users').document(user_id).collection('chatHistory').add(chat_doc)
                yield f"data: {json.dumps({'done': True})}\n\n"

            except Exception as e:
                logger.error(f"Error generating response: {str(e)}")
                yield f"data: {json.dumps({'error': str(e)})}\n\n"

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

        # Get user's documents first
        docs = db.collection('users').document(user_id).collection('documents')\
            .order_by('uploadDate', direction=firestore.Query.DESCENDING)\
            .stream()
        
        available_documents = {}
        for doc in docs:
            doc_data = doc.to_dict()
            available_documents[doc.id] = {
                'filename': doc_data.get('filename', ''),
                'uploadDate': doc_data.get('uploadDate'),
                'storageUrl': doc_data.get('storageUrl', '')
            }

        # Get chat history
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
            
            # Enhance file context with document details
            file_context = chat_data.get('fileContext', {})
            if file_context and file_context.get('documentIds'):
                file_context['documentInfo'] = [
                    available_documents.get(doc_id, {'id': doc_id, 'filename': 'Unknown'})
                    for doc_id in file_context['documentIds']
                ]

            history_entry = {
                'id': doc.id,
                'userMessage': chat_data.get('userMessage', ''),
                'assistantResponse': chat_data.get('assistantResponse', ''),
                'timestamp': timestamp,
                'hasDocuments': chat_data.get('hasDocuments', False),
                'fileContext': file_context
            }
            chat_history.append(history_entry)

        return jsonify({
            'status': 'success',
            'data': {
                'history': chat_history,
                'hasDocuments': bool(available_documents),
                'availableDocuments': list(available_documents.values())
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
