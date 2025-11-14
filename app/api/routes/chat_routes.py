from flask import Blueprint, request, jsonify, Response
import logging
from firebase_admin import firestore, auth
from openai import OpenAI
import os
import json
import re
from .helper_functions import check_prompt_safety
import requests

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

        # Check for greetings and gratitude
        greeting_terms = ['hi', 'hello']
        is_greeting = any(term == user_message.lower().strip() for term in greeting_terms)
        
        # Check for expressions of gratitude
        gratitude_terms = ['thanks', 'thank you']
        is_gratitude = any(term in user_message.lower() for term in gratitude_terms)

        # Handle greetings and gratitude
        if is_greeting:
            greeting_response = "Hello! I'm your AI health assistant. I can help you understand medical documents, analyze lab results, and suggest questions for your doctor. Feel free to ask any health-related questions or upload medical documents for analysis."
            
            # Save to chat history
            chat_doc = {
                'timestamp': firestore.SERVER_TIMESTAMP,
                'userMessage': user_message,
                'assistantResponse': greeting_response,
                'userId': user_id,
                'hasDocuments': False
            }
            db.collection('users').document(user_id).collection('chatHistory').add(chat_doc)
            
            return jsonify({
                'status': 'success',
                'data': {
                    'response': greeting_response
                }
            }), 200
            
        elif is_gratitude:
            gratitude_response = "You're welcome! If you have any more questions or need further assistance, feel free to ask."
            
            # Save to chat history
            chat_doc = {
                'timestamp': firestore.SERVER_TIMESTAMP,
                'userMessage': user_message,
                'assistantResponse': gratitude_response,
                'userId': user_id,
                'hasDocuments': False
            }
            db.collection('users').document(user_id).collection('chatHistory').add(chat_doc)
            
            return jsonify({
                'status': 'success',
                'data': {
                    'response': gratitude_response
                }
            }), 200

        # Check if user is requesting a graph/chart visualization
        graph_keywords = ['graph', 'chart', 'visualization', 'visual', 'plot']
        is_graph_request = any(keyword in user_message.lower() for keyword in graph_keywords)

        if is_graph_request:
            try:
                # Optimized: Get lab data directly from database instead of internal HTTP call
                logger.info("Processing chart request - getting lab data directly")
                
                # Get latest lab results directly from Firestore (faster than API call)
                lab_results_ref = db.collection('users').document(user_id).collection('labResults')\
                    .order_by('uploadDate', direction=firestore.Query.DESCENDING).limit(2)
                
                lab_docs = lab_results_ref.get()
                
                if lab_docs and len(list(lab_docs)) > 0:
                    latest_doc = list(lab_docs)[0]
                    lab_data = latest_doc.to_dict()
                    test_results = lab_data.get('testResults', [])
                    
                    if test_results:
                        # Process test data for chart with limits to prevent timeout
                        chart_data = {
                            'labels': [],
                            'values': [],
                            'references': [],
                            'inRange': [],
                            'originalValues': []
                        }

                        # Limit to first 7 tests to prevent server overload
                        for i, test in enumerate(test_results[:7]):
                            try:
                                value_str = str(test.get('value', '0')).split()[0]
                                if value_str.replace('.', '').replace('-', '').isdigit():
                                    value = float(value_str)
                                    range_str = test.get('range', 'Not specified')
                                    
                                    # Simplified range processing - use existing status
                                    in_range = test.get('status', '').lower() == 'normal'
                                    
                                    # Add to chart data
                                    chart_data['labels'].append(test.get('name', f'Test {i+1}'))
                                    chart_data['values'].append(value)
                                    chart_data['references'].append(range_str)
                                    chart_data['inRange'].append(in_range)
                                    chart_data['originalValues'].append(value)
                            except (ValueError, AttributeError) as e:
                                logger.warning(f"Error processing test data: {str(e)}")
                                continue

                        if chart_data['labels']:
                            # Save to chat history
                            chat_doc = {
                            'timestamp': firestore.SERVER_TIMESTAMP,
                            'userMessage': user_message,
                            'assistantResponse': "Here's a visualization of your lab results.",
                            'userId': user_id,
                            'hasDocuments': True,
                            'chartData': chart_data
                        }
                        db.collection('users').document(user_id).collection('chatHistory').add(chat_doc)
                        
                        logger.info(f"Chart generated successfully with {len(chart_data['labels'])} data points")
                        # Return in the format frontend expects
                        return jsonify({
                            'status': 'success',
                            'data': {
                                'response': "Here's a visualization of your lab results.",
                                'chartData': chart_data
                            }
                        }), 200
                
                # No lab data found - provide helpful message
                        message = "Please upload your medical documents or lab results to create the visualization."
                        chat_doc = {
                            'timestamp': firestore.SERVER_TIMESTAMP,
                            'userMessage': user_message,
                            'assistantResponse': message,
                            'userId': user_id,
                            'hasDocuments': False
                        }
                        db.collection('users').document(user_id).collection('chatHistory').add(chat_doc)
                        
                        return jsonify({
                            'status': 'success',
                            'data': {
                                'response': message,
                                'showUploadPrompt': True
                            }
                    }), 200

            except Exception as e:
                logger.error(f"Error handling chart request: {str(e)}")
                message = "Unable to generate chart at this time. Please try again later."
                chat_doc = {
                    'timestamp': firestore.SERVER_TIMESTAMP,
                    'userMessage': user_message,
                    'assistantResponse': message,
                    'userId': user_id,
                    'hasDocuments': False
                }
                db.collection('users').document(user_id).collection('chatHistory').add(chat_doc)
                
                return jsonify({
                    'status': 'error',
                    'data': {
                        'response': message
                    }
                }), 500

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
                
                # Save the warning interaction to chat history
                chat_doc = {
                    'timestamp': firestore.SERVER_TIMESTAMP,
                    'userMessage': user_message,
                    'assistantResponse': warning_response['content'],
                    'userId': user_id,
                    'hasDocuments': bool(medical_context) if 'medical_context' in locals() else False,
                    'isWarning': True
                }
                
                db.collection('users').document(user_id).collection('chatHistory').add(chat_doc)
                yield f"data: {json.dumps({'done': True})}\n\n"
            
            return Response(generate_warning(), mimetype='text/event-stream')

        # Continue with the rest of the function using sanitized_message
        user_message = sanitized_message

        # Get all documents for the user
        docs = db.collection('users').document(user_id).collection('documents')\
            .order_by('uploadDate', direction=firestore.Query.DESCENDING)\
            .stream()
        
        # Get document content with size limits to prevent timeouts
        medical_context = []
        total_content_length = 0
        max_total_content = 50000  # Limit total content to prevent memory issues
        
        for doc in docs:
            doc_data = doc.to_dict()
            if doc_data.get('extractedText'):
                content = doc_data['extractedText']
                # Limit individual document size
                if len(content) > 10000:
                    content = content[:10000] + "... [content truncated for performance]"
                
                if total_content_length + len(content) > max_total_content:
                    logger.warning("Document content truncated to prevent server timeout")
                    break
                    
                medical_context.append({
                    'filename': doc_data.get('filename', 'Unnamed'),
                    'content': content,
                    'uploadDate': doc_data.get('uploadDate')
                })
                total_content_length += len(content)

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

IMPORTANT: Always respond in the same language that the user uses to ask their question. Translate ALL medical test names to the user's language. For example:
- If user asks in French: "Sodium" → "Sodium", "Potassium" → "Potassium", "Chloride" → "Chlorure", "Glucose" → "Glucose", "Creatinine" → "Créatinine", "BUN" → "Urée"
- If user asks in Spanish: "Sodium" → "Sodio", "Potassium" → "Potasio", "Chloride" → "Cloruro", "Glucose" → "Glucosa", "Creatinine" → "Creatinina"
- If user asks in German: "Sodium" → "Natrium", "Potassium" → "Kalium", "Chloride" → "Chlorid", "Glucose" → "Glukose", "Creatinine" → "Kreatinin"
CRITICAL: Always translate test names in your response, even if the original data shows English names.

{doc_section}

RESPONSE FORMATS (Choose ONE based on the user's question):

1. If the user asks about lab results or test values, use this format:
⚫ [Translated Test Name]: [Value] [Units] ([Reference Range]) - [Status]
[Add blank line]
  [Brief explanation of what this means]
NOTE: Always translate the test name to the user's language. For example: "Sodium" → "Sodium" (French), "Sodio" (Spanish), "Natrium" (German)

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
- CRITICAL: When displaying test results, ALWAYS translate test names to the user's language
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
- Use any available medical documents to provide personalized responses when possible
- REMEMBER: Always translate medical terminology and test names to match the user's language."""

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

                # Create the chat completion with timeout and optimized settings
                response = client.chat.completions.create(
                    model="gpt-4o-mini",
                    messages=[
                        {"role": "system", "content": system_message},
                        *conversation_context,
                        {"role": "user", "content": user_message}
                    ],
                    temperature=0.7,
                    stream=True,
                    max_tokens=1000,  # Limit response length to prevent timeouts
                    timeout=25  # 25 second timeout for OpenAI calls
                )

                full_response = ""
                chart_data = None  # Initialize chart_data variable

                # Skip heavy chart processing in streaming mode - handled by dedicated endpoint above
                chart_data = None

                for chunk in response:
                    if chunk.choices[0].delta.content:
                        content = chunk.choices[0].delta.content
                        full_response += content
                        yield f"data: {json.dumps({'content': content})}\n\n"

                # Save chat to database
                chat_doc = {
                    'timestamp': firestore.SERVER_TIMESTAMP,
                    'userMessage': user_message,
                    'assistantResponse': full_response,
                    'userId': user_id,
                    'hasDocuments': bool(medical_context),
                    'fileContext': {
                        'documentIds': [doc['filename'] for doc in medical_context] if medical_context else []
                    }
                }

                # Add chart data if available and valid
                if chart_data and chart_data['labels']:
                    chat_doc['chartData'] = chart_data
                    # Send chart data in the response
                    yield f"data: {json.dumps({'chartData': chart_data})}\n\n"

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
            
            # Include chart data in history entry
            history_entry = {
                'id': doc.id,
                'userMessage': chat_data.get('userMessage', ''),
                'assistantResponse': chat_data.get('assistantResponse', ''),
                'timestamp': timestamp,
                'hasDocuments': chat_data.get('hasDocuments', False),
                'fileContext': chat_data.get('fileContext', {}),
                'chartData': chat_data.get('chartData', None)  # Include chart data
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

@chat_blueprint.route('/chat/chart-data/<user_id>/<message_id>', methods=['GET'])
def get_chart_data(user_id, message_id):
    try:
        # Get the specific chat message
        chat_doc = db.collection('users').document(user_id)\
            .collection('chatHistory').document(message_id).get()
        
        if not chat_doc.exists:
            return jsonify({
                'status': 'error',
                'error': 'Message not found'
            }), 404

        chat_data = chat_doc.to_dict()
        chart_data = chat_data.get('chartData')

        if not chart_data:
            return jsonify({
                'status': 'error',
                'error': 'No chart data available for this message'
            }), 404

        return jsonify({
            'status': 'success',
            'data': chart_data
        }), 200

    except Exception as e:
        logger.error(f"Error fetching chart data: {str(e)}")
        return jsonify({
            'status': 'error',
            'error': str(e)
        }), 500 
