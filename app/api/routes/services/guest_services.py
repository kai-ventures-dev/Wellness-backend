"""
guest_services.py - Business logic and helper functions for guest user operations
"""

import json
import logging
import re
import os
import tempfile
from datetime import datetime, timedelta, timezone
from werkzeug.utils import secure_filename
from flask import g, request
from openai import OpenAI
import asyncio
from firebase_admin import firestore

# Import models
from ..models.guest_models import GuestModel, ensure_collection_exists, safe_get_datetime
from ..models.guest_models import DEFAULT_CREDITS, FILE_UPLOAD_CREDITS

# Import utilities
from app.utils.ocr_processor.ocr_processor_m import process_file
from app.utils.lab_analyzer.lab_analyzer_m import lab_analyzer
from app.core.file_processor import generate_unique_filename
from app.core.firebase import firebase_handler
from ..helper_functions import has_medical_data

logger = logging.getLogger(__name__)
client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))

def verify_fingerprint():
    """
    Verify and validate the fingerprint sent from the client
    """
    # Get client-provided fingerprint
    fingerprint = request.args.get('fingerprint') or request.headers.get('X-Fingerprint')
    
    if not fingerprint:
        # Try to get from JSON body if using POST
        if request.is_json:
            data = request.get_json()
            fingerprint = data.get('fingerprint')
    
    if not fingerprint or not isinstance(fingerprint, str) or len(fingerprint) < 10:
        return None, {
            'error': 'Invalid or missing fingerprint',
            'timestamp': datetime.now(timezone.utc).isoformat()
        }
    
    # Sanitize the fingerprint to prevent injection attacks
    # Only allow alphanumeric characters and common separators
    if not re.match(r'^[a-zA-Z0-9_\-\.]+$', fingerprint):
        return None, {
            'error': 'Fingerprint contains invalid characters',
            'timestamp': datetime.now(timezone.utc).isoformat()
        }
    
    # Collect additional verification data
    ip_address = request.remote_addr
    user_agent = request.headers.get('User-Agent', '')
    
    fingerprint_data = {
        'fingerprint': fingerprint,
        'ipAddress': ip_address,
        'userAgent': user_agent
    }
    
    return fingerprint, fingerprint_data

def initialize_guest_session(fingerprint, fingerprint_data):
    """Initialize or retrieve a guest session"""
    # Ensure collection exists
    ensure_collection_exists()
    
    # Check if guest already exists
    guest_ref, guest_doc = GuestModel.get_guest(fingerprint)
    
    if guest_doc.exists:
        # Guest exists, update verification data and last active timestamp
        guest_data = guest_doc.to_dict()
        
        # Update verification data
        GuestModel.update_verification(guest_ref, fingerprint_data)
        
        # Check if credits have expired
        last_active = guest_data.get('lastActive', None)
        credits_reset = False
        
        if last_active:
            # Convert Firestore timestamp to Python datetime
            last_active_dt = safe_get_datetime(last_active)
            expiration_date = datetime.now(timezone.utc) - timedelta(days=7)  # CREDIT_EXPIRY_DAYS
            
            # Reset credits if expired
            if last_active_dt < expiration_date:
                GuestModel.reset_credits(guest_ref)
                guest_data['creditsRemaining'] = DEFAULT_CREDITS
                credits_reset = True
        
        return {
            'status': 'success',
            'message': 'Existing guest session retrieved',
            'guestId': fingerprint,
            'creditsRemaining': guest_data.get('creditsRemaining', 0),
            'isReturningUser': True,
            'creditsReset': credits_reset
        }
    
    # Create new guest
    guest_ref, guest_data = GuestModel.create_guest(fingerprint, fingerprint_data)
    
    return {
        'status': 'success',
        'message': 'New guest session created',
        'guestId': fingerprint,
        'creditsRemaining': DEFAULT_CREDITS,
        'isNewUser': True
    }

def process_message(user_message, guest_ref, guest_data, fingerprint):
    """Process a chat message and deduct credits"""
    # Check for spam or abuse (simple rate limiting)
    last_message_time = guest_data.get('lastMessageTime')
    if last_message_time:
        try:
            # Convert to datetime if it's a Firestore timestamp
            last_msg_time = safe_get_datetime(last_message_time)
            
            # If the last message was less than 1 second ago, reject
            now = datetime.now(timezone.utc)
            if (now - last_msg_time).total_seconds() < 1:
                return {
                    'status': 'error',
                    'message': 'Please wait before sending another message'
                }, 429
        except Exception as e:
            logger.warning(f"Error in rate limiting check: {str(e)}. Continuing...")
    
    # Deduct credit
    current_credits = guest_data.get('creditsRemaining', 0)
    new_credits = max(0, current_credits - 1)
    
    # Bot response - in a real system, this would come from your AI service
    bot_response = "Thank you! We've received your report. A visual graph and smart suggestions are on the way to help you understand your health and talk to your doctor better."
    
    # Prepare conversation entry
    conversation_entry = {
        'userMessage': user_message,
        'botResponse': bot_response,
        'timestamp': datetime.now(timezone.utc).isoformat()
    }
    
    # Update the guest document
    GuestModel.update_guest_for_message(guest_ref, new_credits, conversation_entry)
    
    # Create JSON-serializable response
    result = {
        'status': 'success',
        'message': 'Credit used successfully',
        'creditsRemaining': new_credits,
        'response': bot_response,
        'needsSignup': new_credits <= 0,
        'timestamp': datetime.now(timezone.utc).isoformat()
    }
    
    return result, 200

async def process_file_upload(file, guest_ref, guest_data, fingerprint):
    """Process a file upload and analyze it"""
    # Import the db reference from the models module
    from ..models.guest_models import db, GUEST_COLLECTION
    
    # Check if user has enough credits for file upload
    current_credits = guest_data.get('creditsRemaining', 0)
    if current_credits < FILE_UPLOAD_CREDITS:
        return {
            'status': 'error',
            'message': f'Not enough credits. File upload requires {FILE_UPLOAD_CREDITS} credits.',
            'creditsRemaining': current_credits,
            'creditsRequired': FILE_UPLOAD_CREDITS,
            'needsSignup': True
        }, 403
    
    # Create temporary file
    temp_dir = tempfile.mkdtemp()
    temp_path = os.path.join(temp_dir, secure_filename(file.filename))
    
    try:
        # Save uploaded file
        file.save(temp_path)
        
        # Process file with OCR
        ocr_result = await process_file(temp_path)
        extracted_text = ""
        
        if isinstance(ocr_result, dict) and "text" in ocr_result:
            extracted_text = ocr_result["text"]
        
        if not extracted_text:
            return {
                'status': 'error',
                'message': 'Could not extract text from the file.'
            }, 400
        
        # Check if the extracted text contains medical data
        if not has_medical_data(extracted_text):
            return {
                'status': 'error',
                'message': 'No medical data found in the file.'
            }, 400
        
        # Generate a unique filename
        unique_filename = generate_unique_filename(file.filename)
        
        # Path in Firebase storage
        storage_path = f"guest_uploads/{fingerprint}/{unique_filename}"
        
        # Upload to Firebase storage
        download_url = firebase_handler.upload_file(temp_path, storage_path)
        
        # Store document info in Firestore - using a manual approach to avoid issues
        # Generate a unique document ID
        import uuid
        doc_id = str(uuid.uuid4())
        
        # Get the documents collection reference
        docs_collection = db.collection(GUEST_COLLECTION).document(fingerprint).collection('documents')
        
        # Create document with the generated ID
        document_data = {
            'filename': file.filename,
            'savedAs': unique_filename,
            'uploadDate': firestore.SERVER_TIMESTAMP,
            'extractedText': extracted_text,
            'storageUrl': download_url,
            'status': 'processed'
        }
        
        # Set the document with the specific ID
        docs_collection.document(doc_id).set(document_data)
        
        # Analyze the extracted text
        analysis_result = lab_analyzer.analyze_text(extracted_text)
        
        # Deduct credits for the file upload
        new_credits = max(0, current_credits - FILE_UPLOAD_CREDITS)
        
        # Create AI response based on the analysis
        bot_response = generate_ai_response(file, analysis_result)
        
        # Prepare conversation entry
        conversation_entry = {
            'userMessage': f"[Uploaded file: {file.filename}]",
            'botResponse': bot_response,
            'timestamp': datetime.now(timezone.utc).isoformat(),
            'fileUpload': {
                'filename': file.filename,
                'documentId': doc_id,
                'storageUrl': download_url
            }
        }
        
        # Update the guest document
        GuestModel.update_guest_for_file_upload(guest_ref, new_credits, conversation_entry)
        
        return {
            'status': 'success',
            'message': 'File uploaded and processed successfully',
            'creditsRemaining': new_credits,
            'needsSignup': new_credits <= 0,
            'fileInfo': {
                'filename': file.filename,
                'documentId': doc_id,
                'storageUrl': download_url
            },
            'analysis': analysis_result,
            'response': bot_response,
            'timestamp': datetime.now(timezone.utc).isoformat()
        }, 200
        
    except Exception as e:
        logger.error(f"Error processing file: {str(e)}")
        return {
            'status': 'error',
            'message': f'Error processing file: {str(e)}'
        }, 500
    finally:
        # Clean up temporary files
        if os.path.exists(temp_path):
            os.remove(temp_path)
        if os.path.exists(temp_dir):
            os.rmdir(temp_dir)

async def process_file_with_message(file, user_message, guest_ref, guest_data, fingerprint):
    """Process a file upload combined with a message - extracts text but doesn't store the file"""
    # Check if user has enough credits for file upload
    current_credits = guest_data.get('creditsRemaining', 0)
    if current_credits < FILE_UPLOAD_CREDITS:
        return {
            'status': 'error',
            'message': f'Not enough credits. File upload requires {FILE_UPLOAD_CREDITS} credits.',
            'creditsRemaining': current_credits,
            'creditsRequired': FILE_UPLOAD_CREDITS,
            'needsSignup': True
        }, 403
    
    # Check file type - only accept PDF, PNG, or JPG
    allowed_extensions = {'pdf', 'png', 'jpg', 'jpeg'}
    file_ext = file.filename.rsplit('.', 1)[1].lower() if '.' in file.filename else ''
    
    if file_ext not in allowed_extensions:
        return {
            'status': 'error',
            'message': 'Invalid file type. Only PDF, PNG, or JPG files are allowed.'
        }, 400
    
    # Create temporary file
    temp_dir = tempfile.mkdtemp()
    temp_path = os.path.join(temp_dir, secure_filename(file.filename))
    
    try:
        # Save uploaded file temporarily
        file.save(temp_path)
        
        # Process file with OCR
        ocr_result = await process_file(temp_path)
        extracted_text = ""
        
        if isinstance(ocr_result, dict) and "text" in ocr_result:
            extracted_text = ocr_result["text"]
        
        if not extracted_text:
            return {
                'status': 'error',
                'message': 'Could not extract text from the file.'
            }, 400
        
        # Deduct credits for the file upload
        new_credits = max(0, current_credits - FILE_UPLOAD_CREDITS)
        
        # Send the extracted text and user message to GPT
        bot_response = get_ai_response_with_file_context(user_message, extracted_text, file.filename)
        
        # Prepare conversation entry - don't store the file, just the interaction
        conversation_entry = {
            'userMessage': f"{user_message} [Referenced file: {file.filename}]",
            'botResponse': bot_response,
            'timestamp': datetime.now(timezone.utc).isoformat()
        }
        
        # Update the guest document
        GuestModel.update_guest_for_message(guest_ref, new_credits, conversation_entry)
        
        return {
            'status': 'success',
            'message': 'File processed and message answered successfully',
            'creditsRemaining': new_credits,
            'needsSignup': new_credits <= 0,
            'response': bot_response,
            'extractedTextSample': extracted_text[:200] + "..." if len(extracted_text) > 200 else extracted_text,
            'timestamp': datetime.now(timezone.utc).isoformat()
        }, 200
        
    except Exception as e:
        logger.error(f"Error processing file with message: {str(e)}")
        return {
            'status': 'error',
            'message': f'Error processing file with message: {str(e)}'
        }, 500
    finally:
        # Clean up temporary files
        if os.path.exists(temp_path):
            os.remove(temp_path)
        if os.path.exists(temp_dir):
            os.rmdir(temp_dir)

def get_ai_response_with_file_context(user_message, extracted_text, filename):
    """Get response from AI model with context from an uploaded file"""
    # Create a system message that includes instructions to process the document text
    system_message = """You are an AI health assistant focused on helping patients understand their medical documents. 
    The user has uploaded a document and asked a question about it. You should analyze the document text and provide 
    a helpful, informative response focused on answering their question.
    
    IMPORTANT FORMATTING GUIDELINES:
    1. Provide your response in simple plain text only
    2. Do not use markdown formatting, bullet points, or numbered lists
    3. Do not use special characters for formatting
    4. Use only simple paragraph breaks to separate ideas
    5. Do not use headings, bold, italics, or any other text formatting
    6. If you need to structure information, use simple phrases like "First," or "Additionally," without numbering
    7. Avoid using symbols like asterisks, hashes, or dashes for formatting
    
    CONTENT GUIDELINES:
    1. Focus on answering the user's specific question about their document
    2. Provide clear, easy-to-understand explanations of medical terms and concepts
    3. If the document contains lab results, explain what they mean in plain language
    4. Always remind users that you cannot provide personalized medical advice or diagnosis
    5. Encourage users to consult healthcare professionals for specific medical concerns
    6. Be empathetic and supportive while maintaining professionalism
    7. Focus on information contained in the document, but you can provide general health information as needed
    8. If the document doesn't contain information relevant to the question, clearly state this
    
    Keep your response concise and focused on the user's question."""
    
    # Prepare messages for the AI
    file_context = f"DOCUMENT TEXT:\n{extracted_text}\n\nFILENAME: {filename}"
    
    messages = [
        {"role": "system", "content": system_message},
        {"role": "user", "content": file_context},
        {"role": "user", "content": f"USER QUESTION: {user_message}"}
    ]
    
    try:
        # Get response from the AI
        response = client.chat.completions.create(
            model="gpt-4o-mini",  # Or your preferred model
            messages=messages,
            temperature=0.7
        )
        
        # Extract the assistant's response
        return response.choices[0].message.content
        
    except Exception as ai_error:
        logger.error(f"Error getting AI response with file context: {str(e)}")
        # Fallback response
        return f"I've analyzed your document '{filename}', but I'm having trouble generating a specific response. Could you please try asking a more specific question about the content? Remember, I'm here to help you understand your health information."

def generate_ai_response(file, analysis_result):
    """Generate AI response based on file analysis"""
    system_prompt = """You are a helpful medical assistant. A user has just uploaded a medical document for analysis. 
    Provide a brief, helpful response that:
    
    IMPORTANT FORMATTING GUIDELINES:
    1. Provide your response in simple plain text only
    2. Do not use markdown formatting, bullet points, or numbered lists
    3. Do not use special characters for formatting
    4. Use only simple paragraph breaks to separate ideas
    5. Do not use headings, bold, italics, or any other text formatting
    
    CONTENT GUIDELINES:
    1. Acknowledges receipt of their medical document
    2. Summarizes key findings in 2-3 sentences
    3. Offers to answer specific questions about the document
    4. Is empathetic and professional
    
    Keep your response under 200 words and avoid medical jargon when possible."""
    
    # Create a summary message with key findings
    key_findings = "No significant findings"
    if analysis_result.get("status") == "success":
        if analysis_result.get("type") == "full_analysis":
            abnormal_tests = analysis_result.get("analysis", {}).get("abnormal_values", [])
            vital_signs = analysis_result.get("analysis", {}).get("vital_signs", [])
            summary_points = analysis_result.get("analysis", {}).get("summary", [])
            
            findings_list = []
            
            if abnormal_tests:
                findings_list.append(f"Found {len(abnormal_tests)} abnormal test results")
            
            if vital_signs:
                findings_list.append(f"Recorded {len(vital_signs)} vital signs")
            
            if summary_points:
                key_summary = ". ".join(summary_points[:2]) if len(summary_points) > 0 else ""
                if key_summary:
                    findings_list.append(key_summary)
            
            if findings_list:
                key_findings = ". ".join(findings_list)
    
    file_ext = file.filename.rsplit('.', 1)[1].lower() if '.' in file.filename else ''
    ai_context = f"""
    Document type: {file_ext.upper()}
    Document name: {file.filename}
    Key findings: {key_findings}
    """
    
    try:
        ai_response = client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": ai_context}
            ],
            temperature=0.7
        )
        
        return ai_response.choices[0].message.content
    except Exception as ai_error:
        logger.error(f"Error getting AI response: {str(ai_error)}")
        return "I've processed your medical document and found some information that might be helpful. Let me know if you have any specific questions about it."

def process_chat_message(user_message, guest_ref, guest_data, fingerprint):
    """Process a chat message with AI and deduct credits"""
    # Check for spam or abuse (simple rate limiting)
    last_message_time = guest_data.get('lastMessageTime')
    if last_message_time:
        try:
            # Convert to datetime if it's a Firestore timestamp
            last_msg_time = safe_get_datetime(last_message_time)
            
            # If the last message was less than 1 second ago, reject
            now = datetime.now(timezone.utc)
            if (now - last_msg_time).total_seconds() < 1:
                return {
                    'status': 'error',
                    'message': 'Please wait before sending another message'
                }, 429
        except Exception as e:
            logger.warning(f"Error in rate limiting check: {str(e)}. Continuing...")
    
    # Deduct credit
    current_credits = guest_data.get('creditsRemaining', 0)
    new_credits = max(0, current_credits - 1)
    
    # Get chat history for context
    conversation_history = guest_data.get('conversationHistory', [])
    
    # Limit history to the last 5 exchanges for context
    recent_history = conversation_history[-5:] if len(conversation_history) > 5 else conversation_history
    
    # Build context from recent conversations
    conversation_context = []
    for exchange in recent_history:
        if 'userMessage' in exchange:
            conversation_context.append({"role": "user", "content": exchange.get('userMessage', '')})
        if 'botResponse' in exchange:
            conversation_context.append({"role": "assistant", "content": exchange.get('botResponse', '')})
    
    # Check if the user has any documents
    has_documents = GuestModel.has_documents(fingerprint)
    
    # Check if this is a graph request
    graph_terms = ['graph', 'chart', 'visualize', 'visualization', 'plot', 'display my results', 'show my results']
    is_graph_request = any(term in user_message.lower() for term in graph_terms)
    
    # Get AI response
    bot_response = get_ai_response(user_message, conversation_context, has_documents)
    
    # Check if we need to extract chart data for graph requests
    chart_data = None
    if is_graph_request and has_documents:
        # Get the documents to extract data
        docs = GuestModel.get_documents(fingerprint)
        lab_data = extract_lab_data_from_docs(docs)
        
        if lab_data and len(lab_data) > 0:
            chart_data = {
                "labels": [item["test"] for item in lab_data],
                "values": [float(item["value"]) for item in lab_data],
                "references": [item["reference"] for item in lab_data],
                "inRange": [is_value_in_reference_range(item["value"], item["reference"]) for item in lab_data]
            }
    
    # Prepare conversation entry
    conversation_entry = {
        'userMessage': user_message,
        'botResponse': bot_response,
        'timestamp': datetime.now(timezone.utc).isoformat()
    }
    
    # Update the guest document
    GuestModel.update_guest_for_message(guest_ref, new_credits, conversation_entry)
    
    # Prepare the response
    response_data = {
        'response': bot_response,
        'timestamp': datetime.now(timezone.utc).isoformat()
    }
    
    # Add chart data if available
    if chart_data:
        response_data['chartData'] = chart_data
    
    # Return response
    return {
        'status': 'success',
        'message': 'Message processed successfully',
        'data': response_data,
        'creditsRemaining': new_credits,
        'needsSignup': new_credits <= 0
    }, 200

def get_ai_response(user_message, conversation_context, has_documents):
    """Get response from AI model"""
    # Check if this is a graph-related request
    graph_terms = ['graph', 'chart', 'visualize', 'visualization', 'plot', 'display my results', 'show my results']
    is_graph_request = any(term in user_message.lower() for term in graph_terms)
    
    # Handle graph requests differently
    if is_graph_request:
        if has_documents:
            try:
                # Get the fingerprint from the context or request
                fingerprint = None
                if hasattr(g, 'fingerprint'):
                    fingerprint = g.fingerprint
                else:
                    fingerprint = request.headers.get('X-Fingerprint') or request.args.get('fingerprint')
                
                if not fingerprint:
                    return "I need to identify your documents to visualize your lab results. Please try again."
                
                # Get documents from Firestore
                from ..models.guest_models import GuestModel
                docs = GuestModel.get_documents(fingerprint)
                
                # Extract lab test data
                lab_data = extract_lab_data_from_docs(docs)
                
                if lab_data and len(lab_data) > 0:
                    return "I've analyzed your lab results and created a visualization for you. Here's a chart of your test results. The green bars represent values within normal range, while red bars indicate values outside the reference range."
                else:
                    return "I found your documents but couldn't identify lab test results. Please upload lab reports to see visualizations."
                    
            except Exception as e:
                logger.error(f"Error extracting lab data: {str(e)}")
                return "I encountered an error processing your lab data. Please try again or upload another document."
        else:
            # No documents available, ask user to upload
            return "I don't see any lab results in your uploaded documents. Please upload your lab report so I can visualize that data for you."
    
    # System message for regular AI responses
    system_message = """You are an AI health assistant focused on providing general medical information and guidance.

        IMPORTANT FORMATTING GUIDELINES:
        1. Provide your response in simple plain text only
        2. Do not use markdown formatting, bullet points, or numbered lists
        3. Do not use special characters for formatting
        4. Use only simple paragraph breaks to separate ideas
        5. Do not use headings, bold, italics, or any other text formatting
        6. If you need to structure information, use simple phrases like "First," or "Additionally," without numbering
        7. Avoid using symbols like asterisks, hashes, or dashes for formatting

        CONTENT GUIDELINES:
        1. Only answer questions related to health, medicine, wellness, and medical terminology
        2. For any non-medical questions, politely redirect the conversation to health topics
        3. Provide clear, easy-to-understand explanations of medical terms and concepts
        4. Always remind users that you cannot provide personalized medical advice or diagnosis
        5. Encourage users to consult healthcare professionals for specific medical concerns
        6. Be empathetic and supportive while maintaining professionalism
        7. Do not make diagnoses or prescribe treatments
        8. For any questions about specific medical conditions, provide general information only
        
        For graph requests but when no documents are available, tell the user to upload their medical documents or lab results first.
        
        Remember: You are a general health information assistant. Keep responses helpful but concise."""
    
    # If the user has documents, use a more personalized message
    if has_documents:
        system_message = """You are an AI health assistant focused on helping patients understand their medical records.
        The user has previously uploaded medical documents, so you can reference general findings from those documents.
        
        IMPORTANT FORMATTING GUIDELINES:
        1. Provide your response in simple plain text only
        2. Do not use markdown formatting, bullet points, or numbered lists
        3. Do not use special characters for formatting
        4. Use only simple paragraph breaks to separate ideas
        5. Do not use headings, bold, italics, or any other text formatting
        6. If you need to structure information, use simple phrases like "First," or "Additionally," without numbering
        7. Avoid using symbols like asterisks, hashes, or dashes for formatting
        
        CONTENT GUIDELINES:
        1. Focus on answering questions about general medical concepts and the user's documents
        2. Provide clear, easy-to-understand explanations of medical terms and concepts
        3. Always remind users that you cannot provide personalized medical advice or diagnosis
        4. Encourage users to consult healthcare professionals for specific medical concerns
        5. Be empathetic and supportive while maintaining professionalism
        6. Do not make diagnoses or prescribe treatments
        7. You can refer to information from their uploaded documents in general terms
        
        For graph requests, never say you cannot create visualizations. Instead, explain what lab values you found in their documents.
        
        Remember: You are here to help the user understand their health information better."""
    
    # Prepare messages for the AI
    messages = [
        {"role": "system", "content": system_message}
    ]
    
    # Add conversation history if available
    if conversation_context:
        messages.extend(conversation_context)
    
    # Add the current user message
    messages.append({"role": "user", "content": user_message})
    
    try:
        # Get response from the AI
        response = client.chat.completions.create(
            model="gpt-4o-mini",  # Or your preferred model
            messages=messages,
            temperature=0.7
        )
        
        # Extract the assistant's response
        return response.choices[0].message.content
        
    except Exception as ai_error:
        logger.error(f"Error getting AI response: {str(ai_error)}")
        # Fallback response
        return "I'm having trouble processing your request right now. Could you please try again? Remember, I'm here to help with general health information."

def is_value_in_reference_range(value, reference):
    """Check if a value is within the reference range"""
    try:
        # Convert value to float
        value_float = float(value)
        
        # Parse reference range
        if not reference or reference == "N/A":
            return True  # Default to true if no reference range
            
        # Try to extract range from formats like "70-99", "70 - 99", "70 to 99", etc.
        range_pattern = r'(\d+\.?\d*)\s*[-–—to]+\s*(\d+\.?\d*)'
        range_match = re.search(range_pattern, reference)
        
        if range_match:
            lower = float(range_match.group(1))
            upper = float(range_match.group(2))
            return lower <= value_float <= upper
            
        # Handle "less than" format like "< 5.0"
        less_than_pattern = r'[<＜]\s*(\d+\.?\d*)'
        less_than_match = re.search(less_than_pattern, reference)
        if less_than_match:
            threshold = float(less_than_match.group(1))
            return value_float < threshold
            
        # Handle "greater than" format like "> 2.0"
        greater_than_pattern = r'[>＞]\s*(\d+\.?\d*)'
        greater_than_match = re.search(greater_than_pattern, reference)
        if greater_than_match:
            threshold = float(greater_than_match.group(1))
            return value_float > threshold
            
        # If we can't parse the reference range, default to true
        return True
            
    except (ValueError, TypeError):
        return True  # Default to true if conversion fails

def extract_lab_data_from_docs(docs):
    """Extract structured lab data from documents"""
    lab_data = []
    
    for doc in docs:
        doc_data = doc.to_dict()
        extracted_text = doc_data.get('extractedText', '')
        
        if not extracted_text:
            continue
            
        # Use regex to find common lab test patterns
        # This is a simplified example - you'd need more robust parsing
        test_patterns = [
            r'(\w+[\s\w]*)\s*:\s*(\d+\.?\d*)\s*(?:mg/dL|mmol/L|g/dL)?\s*(?:\(Reference:?\s*(\d+\.?\d*\s*-\s*\d+\.?\d*)\))?',
            r'(\w+[\s\w]*)\s*(\d+\.?\d*)\s*(?:mg/dL|mmol/L|g/dL)?\s*(?:Reference:?\s*(\d+\.?\d*\s*-\s*\d+\.?\d*))?',
            r'(\w+[\s\w]*)\s*result:?\s*(\d+\.?\d*)\s*(?:\((?:normal|reference):?\s*(\d+\.?\d*\s*-\s*\d+\.?\d*)\))?'
        ]
        
        for pattern in test_patterns:
            matches = re.finditer(pattern, extracted_text, re.IGNORECASE)
            for match in matches:
                try:
                    test_name = match.group(1).strip()
                    test_value = match.group(2).strip()
                    reference = match.group(3).strip() if match.group(3) else "N/A"
                    
                    # Skip non-numeric values
                    float(test_value)  # This will throw an exception if not numeric
                    
                    # Don't add duplicates
                    if not any(item["test"] == test_name for item in lab_data):
                        lab_data.append({
                            "test": test_name,
                            "value": test_value,
                            "reference": reference
                        })
                except:
                    continue
    
    return lab_data

def format_chat_history(conversation_history):
    """Format conversation history for response"""
    formatted_history = []
    for entry in conversation_history:
        formatted_entry = {
            'userMessage': entry.get('userMessage', ''),
            'assistantResponse': entry.get('botResponse', ''),
            'timestamp': entry.get('timestamp'),
            'fileUpload': entry.get('fileUpload')  # Include file upload info if present
        }
        formatted_history.append(formatted_entry)
    
    return formatted_history

# def format_documents(docs):
#     """Format documents for response"""
#     documents = []
#     for doc in docs:
#         doc_data = doc.to_dict()
#         # Add the document ID to each document
#         doc_data['id'] = doc.id
#         # Convert Firebase timestamp to string if needed
#         if 'uploadDate' in doc_data and isinstance(doc_data['uploadDate'], (firestore.SERVER_TIMESTAMP, firestore.Timestamp)):
#             doc_data['date'] = doc_data['uploadDate'].strftime('%B %d, %Y') if hasattr(doc_data['uploadDate'], 'strftime') else str(doc_data['uploadDate'])
        
#         # Format for frontend display
#         documents.append({
#             'id': doc.id,
#             'name': doc_data.get('filename', ''),
#             'type': 'pdf' if doc_data.get('filename', '').lower().endswith('.pdf') else 'image',
#             'date': doc_data.get('date', ''),
#             'status': doc_data.get('status', 'Processed'),
#             'storageUrl': doc_data.get('storageUrl', ''),
#             'extractedText': doc_data.get('extractedText', '')
#         })
    
#     return documents


def format_documents(docs):
    """Format documents for response"""
    documents = []
    for doc in docs:
        doc_data = doc.to_dict()
        # Add the document ID to each document
        doc_data['id'] = doc.id
        # Convert Firebase timestamp to string if needed
        if 'uploadDate' in doc_data and hasattr(doc_data['uploadDate'], 'strftime'):
            doc_data['date'] = doc_data['uploadDate'].strftime('%B %d, %Y')
        
        # Format for frontend display
        documents.append({
            'id': doc.id,
            'name': doc_data.get('filename', ''),
            'type': 'pdf' if doc_data.get('filename', '').lower().endswith('.pdf') else 'image',
            'date': doc_data.get('date', ''),
            'status': doc_data.get('status', 'Processed'),
            'storageUrl': doc_data.get('storageUrl', ''),
            'extractedText': doc_data.get('extractedText', '')
        })
    
    return documents