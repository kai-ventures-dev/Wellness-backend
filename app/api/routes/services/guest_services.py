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
from ..models.guest_models import (
    db, GUEST_COLLECTION, GuestModel, ensure_collection_exists, 
    safe_get_datetime, DEFAULT_CREDITS, FILE_UPLOAD_CREDITS
)

# Import utilities
from app.utils.ocr_processor.ocr_processor_m import process_file
from app.utils.lab_analyzer.lab_analyzer_m import lab_analyzer
from app.core.file_processor import generate_unique_filename
from app.core.firebase import firebase_handler
from ..helper_functions import has_medical_data, check_prompt_safety
from app.config import FILE_SIZE_LIMIT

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

    # Check prompt safety
    is_safe, warning_message, sanitized_message = check_prompt_safety(user_message)
    if not is_safe:
        warning_response = (
            "I apologize, but I cannot process that request. As a medical AI assistant, "
            "I must adhere to strict ethical guidelines and safety protocols.\n\n"
            f"{warning_message}\n\n"
            "If you have a legitimate medical question, please feel free to rephrase it "
            "and I'll be happy to help within my ethical guidelines."
        )
        
        # Save the warning interaction
        conversation_history = guest_data.get('conversationHistory', [])
        conversation_history.append({
            'userMessage': user_message,
            'botResponse': warning_response,
            'timestamp': datetime.now(timezone.utc).isoformat(),
            'isWarning': True
        })
        
        # Update the guest document
        guest_ref.update({
            'conversationHistory': conversation_history,
            'lastMessageTime': firestore.SERVER_TIMESTAMP
        })
        
        return {
            'status': 'success',
            'data': {
                'response': warning_response,
                'creditsRemaining': guest_data.get('creditsRemaining', 0)
            }
        }, 200

    # Continue with sanitized message
    user_message = sanitized_message
    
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
    
    # Check if the guest has any documents and get their content
    has_documents = GuestModel.has_documents(fingerprint)
    document_context = ""
    if has_documents:
        docs = GuestModel.get_documents(fingerprint)
        for doc in docs:
            doc_data = doc.to_dict()
            if doc_data.get('extractedText'):
                document_context += f"\n=== Document: {doc_data.get('filename', 'Unnamed')} ===\n"
                document_context += doc_data.get('extractedText', '')
    
    # Get AI response with document context
    bot_response = get_ai_response(user_message, conversation_context, has_documents, document_context)
    
    # Prepare conversation entry
    conversation_entry = {
        'userMessage': user_message,
        'botResponse': bot_response,
        'timestamp': datetime.now(timezone.utc).isoformat()
    }
    
    # Update the guest document
    GuestModel.update_guest_for_message(guest_ref, new_credits, conversation_entry)
    
    # Return response with status for frontend compatibility
    return {
        'status': 'success',
        'response': bot_response,
        'message': bot_response,  # Include both for backward compatibility
        'creditsRemaining': new_credits,
        'needsSignup': new_credits <= 0,
        'timestamp': datetime.now(timezone.utc).isoformat()
    }, 200

async def process_file_upload(file, guest_ref, guest_data, fingerprint):
    """Process a file upload and analyze it"""
    # Check if user has enough credits for file upload
    current_credits = guest_data.get('creditsRemaining', 0)
    if current_credits < FILE_UPLOAD_CREDITS:
        return {
            'error': 'Not enough credits',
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
        
        # Check file size before processing (5MB limit)
        file_size = os.path.getsize(temp_path)
        if file_size > FILE_SIZE_LIMIT:  # 5MB limit
            return {
                'status': 'error',
                'message': 'File is too large. Please try uploading a smaller file for max size of 5MB.',
                'error': 'File size exceeds the maximum allowed limit'
            }, 400
        
        # Process file with OCR
        ocr_result = await process_file(temp_path)
        extracted_text = ""
        
        if isinstance(ocr_result, dict) and "text" in ocr_result:
            extracted_text = ocr_result["text"]
        
        if not extracted_text:
            return {
                'error': 'Could not extract text from the file'
            }, 400
        
        # Check if the extracted text contains medical data
        if not has_medical_data(extracted_text):
            return {
                'error': 'No medical data found in the file'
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
        
        # Return response with status for frontend compatibility
        return {
            'status': 'success',
            'response': bot_response,
            'message': bot_response,  # Include both for backward compatibility
            'creditsRemaining': new_credits,
            'needsSignup': new_credits <= 0,
            'fileInfo': {
                'filename': file.filename,
                'documentId': doc_id,
                'storageUrl': download_url
            },
            'analysis': analysis_result,
            'timestamp': datetime.now(timezone.utc).isoformat()
        }, 200
        
    except Exception as e:
        error_message = str(e)
        logger.error(f"Error processing file: {error_message}")
        
        # Check for Firestore size limit error
        if "longer than 1048487 bytes" in error_message:
            return {
                'status': 'error',
                'message': 'File is too large. Please try uploading a smaller file for max size of 5MB.',
                'error': 'File size exceeds the maximum allowed limit'
            }, 400
            
        # Check for token limit error from lab analyzer
        if "tokens per min (TPM)" in error_message or "rate_limit_exceeded" in error_message:
            return {
                'status': 'error',
                'message': 'File is too large. Please try uploading a smaller file for max size of 5MB.',
                'error': 'File content exceeds processing limits'
            }, 400
            
        # For other errors
        return {
            'status': 'error',
            'message': f'Error processing file: {error_message}',
            'error': error_message
        }, 500
    finally:
        # Clean up temporary files
        if os.path.exists(temp_path):
            os.remove(temp_path)
        if os.path.exists(temp_dir):
            os.rmdir(temp_dir)

async def process_file_with_message(file, user_message, guest_ref, guest_data, fingerprint):
    """Process a file upload along with a user message"""
    # Check if user has enough credits for file upload
    current_credits = guest_data.get('creditsRemaining', 0)
    if current_credits < FILE_UPLOAD_CREDITS:
        return {
            'error': 'Not enough credits',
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
        
        # Check file size before processing (5MB limit)
        file_size = os.path.getsize(temp_path)
        if file_size > FILE_SIZE_LIMIT:  # 5MB limit
            return {
                'status': 'error',
                'message': 'File is too large. Please try uploading a smaller file for max size of 5MB.',
                'error': 'File size exceeds the maximum allowed limit'
            }, 400
            
        # Process file with OCR
        ocr_result = await process_file(temp_path)
        extracted_text = ""
        
        if isinstance(ocr_result, dict) and "text" in ocr_result:
            extracted_text = ocr_result["text"]
        
        if not extracted_text:
            return {
                'error': 'Could not extract text from the file'
            }, 400
        
        # Check if the extracted text contains medical data
        if not has_medical_data(extracted_text):
            return {
                'error': 'No medical data found in the file'
            }, 400
        
        # Generate a unique filename
        unique_filename = generate_unique_filename(file.filename)
        
        # Path in Firebase storage
        storage_path = f"guest_uploads/{fingerprint}/{unique_filename}"
        
        # Upload to Firebase storage
        download_url = firebase_handler.upload_file(temp_path, storage_path)
        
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
        
        # Get AI response specifically for the user's question with file context
        bot_response = get_ai_response_with_file_context(user_message, extracted_text, file.filename)
        
        # Deduct credits for the file upload
        new_credits = max(0, current_credits - FILE_UPLOAD_CREDITS)
        
        # Create conversation entry with both file and message context
        conversation_entry = {
            'userMessage': f"{user_message}\n[Uploaded file: {file.filename}]",
            'timestamp': datetime.now(timezone.utc).isoformat(),
            'fileUpload': {
                'filename': file.filename,
                'documentId': doc_id,
                'storageUrl': download_url
            },
            'botResponse': bot_response
        }
        
        # Update the guest document
        GuestModel.update_guest_for_file_upload(guest_ref, new_credits, conversation_entry)
        
        return {
            'status': 'success',
            'response': bot_response,
            'message': bot_response,
            'creditsRemaining': new_credits,
            'needsSignup': new_credits <= 0,
            'fileInfo': {
                'filename': file.filename,
                'documentId': doc_id,
                'storageUrl': download_url
            },
            'analysis': analysis_result,
            'timestamp': datetime.now(timezone.utc).isoformat()
        }, 200
        
    except Exception as e:
        error_message = str(e)
        logger.error(f"Error processing file with message: {error_message}")
        
        # Check for Firestore size limit error
        if "longer than 5242880 bytes" in error_message:
            return {
                'status': 'error',
                'message': 'File is too large. Please try uploading a smaller file or splitting your document into smaller parts.',
                'error': 'File size exceeds the maximum allowed limit'
            }, 400
            
        # Check for token limit error from lab analyzer
        if "tokens per min (TPM)" in error_message or "rate_limit_exceeded" in error_message:
            return {
                'status': 'error',
                'message': 'File is too large. Please try uploading a smaller file or splitting your document into smaller parts.',
                'error': 'File content exceeds processing limits'
            }, 400
            
        # For other errors
        return {
            'status': 'error',
            'message': f'Error processing file and message: {error_message}',
            'error': error_message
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
    system_message = f"""You are an AI health assistant focused on helping patients understand their medical documents. 
    The user has uploaded a document and asked a specific question about it. You should analyze the document text and provide 
    a direct answer to their question. Focus on being precise and relevant to their specific query.
    
    IMPORTANT: Always respond in the same language that the user uses to ask their question. Translate ALL medical test names to the user's language. For example:
    - If user asks in French: "Sodium" becomes "Sodium", "Glucose" becomes "Glucose", "Cholesterol" becomes "Cholestérol"
    - If user asks in Spanish: "Sodium" becomes "Sodio", "Glucose" becomes "Glucosa", "Cholesterol" becomes "Colesterol"
    - If user asks in German: "Sodium" becomes "Natrium", "Glucose" becomes "Glukose", "Cholesterol" becomes "Cholesterin"
    Always translate test names to match the user's language, keeping medical accuracy.
    
    RESPONSE GUIDELINES:
    1. Always directly address the user's specific question first
    2. Use information from the document to support your answer
    3. If asked about specific data points (like name, age, dates, test results), extract and present them clearly
    4. If the requested information is not in the document, clearly state that
    5. Keep your response focused and relevant to the question
    6. Use clear, simple language
    7. Format numbers and measurements consistently
    8. If you find abnormal or concerning values, note them
    
    DOCUMENT CONTEXT:
    Filename: {filename}
    Document Text:
    {extracted_text}
    
    USER QUESTION:
    {user_message}
    """
    
    try:
        # Get response from the AI
        response = client.chat.completions.create(
            model="gpt-4o-mini",  # Or your preferred model
            messages=[
                {"role": "system", "content": system_message},
                {"role": "user", "content": user_message}
            ],
            temperature=0.7
        )
        
        # Extract the assistant's response
        return response.choices[0].message.content
        
    except Exception as ai_error:
        logger.error(f"Error getting AI response with file context: {str(ai_error)}")
        return f"I encountered an error while analyzing your document: {str(ai_error)[:100]}. Please try again in a moment."

def clean_response_format(response: str) -> str:
    """Remove unwanted formatting characters from the response."""
    # Define characters to remove
    unwanted_chars = ['•', '*', '-', '🔴', '🟡', '🟢']
    # Log the original response for debugging
    logger.debug(f"Original response: {response}")
    # Remove unwanted characters
    for char in unwanted_chars:
        response = response.replace(char, '')
    # Log the cleaned response for debugging
    logger.debug(f"Cleaned response: {response}")
    return response

def generate_ai_response(file, analysis_result):
    """Generate AI response based on file analysis"""
    # Create a summary message with key findings
    key_findings = "No significant findings"
    abnormal_tests = []
    vital_signs = []
    summary_points = []
    
    if analysis_result.get("status") == "success":
        if analysis_result.get("type") == "full_analysis":
            abnormal_tests = analysis_result.get("analysis", {}).get("abnormal_values", [])
            vital_signs = analysis_result.get("analysis", {}).get("vital_signs", [])
            summary_points = analysis_result.get("analysis", {}).get("summary", [])
            
            findings_list = []
            
            if abnormal_tests:
                findings_list.append(f"Found {len(abnormal_tests)} test results that need attention")
            
            if vital_signs:
                findings_list.append(f"Your vital signs have been recorded")
            
            if summary_points:
                key_summary = ". ".join(summary_points[:2]) if len(summary_points) > 0 else ""
                if key_summary:
                    findings_list.append(key_summary)
            
            if findings_list:
                key_findings = ". ".join(findings_list)
    
    # Build a more detailed context for the AI
    file_ext = file.filename.rsplit('.', 1)[1].lower() if '.' in file.filename else ''
    
    # Format the abnormal tests and vital signs for display
    abnormal_tests_str = ', '.join(str(test) for test in abnormal_tests[:3]) if abnormal_tests else 'None'
    vital_signs_str = ', '.join(str(vital) for vital in vital_signs[:3]) if vital_signs else ''
    summary_points_str = '. '.join(str(point) for point in summary_points[:3]) if summary_points else 'No additional summary points'
    
    system_prompt = f"""You are a medical document analysis assistant. Analyze the provided medical document information and create a detailed, informative response.

    DOCUMENT ANALYSIS GUIDELINES:
    1. Focus on the key findings and abnormal values first
    2. Explain any medical terms in simple language
    3. Be clear about what requires attention
    4. Maintain a professional but approachable tone
    
    FORMATTING GUIDELINES:
    1. Use plain text only
    2. Use paragraph breaks to separate ideas
    3. No special formatting or characters
    4. Keep response clear and organized
    
    Document Information:
    - Type: {file_ext}
    - Name: {file.filename}
    - Analysis Status: {analysis_result.get('status')}
    
    Key Findings: {key_findings}
    
    Abnormal Tests: {len(abnormal_tests)} found
    {abnormal_tests_str}
    
    Vital Signs: {'Present' if vital_signs else 'Not found'}
    {vital_signs_str}
    
    Summary Points:
    {summary_points_str}
    """
    
    ai_context = "Please analyze this medical document and provide a clear, helpful response that explains the findings and their significance."
    
    try:
        # First attempt
        ai_response = client.chat.completions.create(
            model="gpt-4o-mini",  # Use your specific model
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": ai_context}
            ],
            temperature=0.7
        )
        ai_content = ai_response.choices[0].message.content
        # Clean the response format for guest users
        return clean_response_format(ai_content)
    except Exception as first_error:
        logger.warning(f"First attempt failed, retrying: {str(first_error)}")
        # Second attempt after a brief pause
        try:
            import time
            time.sleep(1)
            ai_response = client.chat.completions.create(
                model="gpt-4o-mini",  # Use your specific model
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": ai_context}
                ],
                temperature=0.7
            )
            ai_content = ai_response.choices[0].message.content
            # Clean the response format for guest users
            return clean_response_format(ai_content)
        except Exception as retry_error:
            logger.error(f"Retry attempt failed: {str(retry_error)}")
            if key_findings != "No significant findings":
                return f"I found these key points in your document: {key_findings}\n\nHowever, I encountered an error while generating a detailed analysis: {str(retry_error)[:100]}. Please try again in a moment."
            return f"I encountered an error while analyzing your document: {str(retry_error)[:100]}. Please try again in a moment."
    except Exception as ai_error:
        logger.error(f"Error getting AI response after retry: {str(ai_error)}")
        if key_findings != "No significant findings":
            return f"I found these key points in your document: {key_findings}\n\nHowever, I encountered an error while generating a detailed analysis: {str(ai_error)[:100]}. Please try again in a moment."
        return f"I encountered an error while analyzing your document: {str(ai_error)[:100]}. Please try again in a moment."

def get_ai_response(user_message, conversation_context, has_documents, document_context=""):
    """Get response from AI model"""
    # Check if this is a question about what to ask doctors
    doctor_question_terms = [
        'what should i ask my doctor',
        'questions for my doctor',
        'questions to ask doctor',
        'ask my healthcare provider',
        'questions for healthcare provider',
        'questions for my physician',
        'what to ask at my appointment',
        'questions for my appointment',
        'generate questions'  # Add this term to catch more question generation requests
    ]
    is_doctor_question = any(term in user_message.lower() for term in doctor_question_terms)
    
    # Check for greetings
    greeting_terms = ['hi', 'hello']
    is_greeting = any(term == user_message.lower().strip() for term in greeting_terms)
    
    # Check for expressions of gratitude
    gratitude_terms = ['thanks', 'thank you']
    is_gratitude = any(term in user_message.lower() for term in gratitude_terms)
    
    if is_doctor_question:
        system_message = """You are an AI health assistant focused on helping patients prepare questions for their healthcare providers.
        Generate questions in exactly this format:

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
        - Start each question with 🔴, 🟡, or 🟢 based on priority
        - Each question MUST be on its own line
        - Each question MUST be followed by a blank line
        - No stars, bullets, or special characters
        - No markdown or formatting
        - Keep exact spacing as shown
        - Questions MUST NOT be in paragraph form
        - Questions MUST be in a list format with one question per line
        - 🔴 for urgent/important questions
        - 🟡 for follow-up questions
        - 🟢 for general health questions"""
    elif is_greeting:
        return "Hello! I'm your AI health assistant. I can help you understand medical documents, analyze lab results, and suggest questions for your doctor. Feel free to ask any health-related questions or upload medical documents for analysis."
    elif is_gratitude:
        return "You're welcome! If you have any more questions or need further assistance, feel free to ask."
    else:
        system_message = """You are a health assistant focused on helping patients understand their medical documents. 
        The user has previously uploaded medical documents, so you can reference general findings from those documents.
        
        IMPORTANT: Always respond in the same language that the user uses to ask their question. Translate ALL medical test names to the user's language. For example:
        - If user asks in French: "Sodium" becomes "Sodium", "Glucose" becomes "Glucose", "Cholesterol" becomes "Cholestérol"
        - If user asks in Spanish: "Sodium" becomes "Sodio", "Glucose" becomes "Glucosa", "Cholesterol" becomes "Colesterol"  
        - If user asks in German: "Sodium" becomes "Natrium", "Glucose" becomes "Glukose", "Cholesterol" becomes "Cholesterin"
        Always translate test names to match the user's language, keeping medical accuracy.

        RESPONSE FORMATS (Choose ONE based on the user's question):

        0. If the user sends a greeting (like "Hi", "Hello", etc.), respond with:
        Hello! I'm your AI health assistant. I can help you understand medical documents, analyze lab results, and suggest questions for your doctor. Feel free to ask any health-related questions or upload medical documents for analysis.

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
        - For greetings, always use format #0 first, then encourage medical discussion
        - Choose only ONE format based on the user's question type
        - Use plain text only
        - Start each point with ⚫, 🔴, 🟡, or 🟢 based on the format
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
        - REMEMBER: Always translate medical terminology and test names to match the user's language"""
    
    if document_context:
        system_message += f"\n\nDocument Contents:\n{document_context}"
    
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

# def format_chat_history(conversation_history):
#     """Format conversation history for response"""
#     formatted_history = []
#     for entry in conversation_history:
#         formatted_entry = {
#             'userMessage': entry.get('userMessage', ''),
#             'assistantResponse': entry.get('botResponse', ''),
#             'timestamp': entry.get('timestamp'),
#             'fileUpload': entry.get('fileUpload')  # Include file upload info if present
#         }
#         formatted_history.append(formatted_entry)
    
#     return formatted_history
def format_chat_history(conversation_history):
    """Format conversation history for response"""
    formatted_history = []
    for entry in conversation_history:
        formatted_entry = {
            'userMessage': entry.get('userMessage', ''),
            'assistantResponse': entry.get('botResponse', ''),
            'timestamp': entry.get('timestamp'),
            'fileUpload': entry.get('fileUpload'),  # Include file upload info if present
            'chartData': entry.get('chartData')
        }
        
        # Include chart data if present
        if entry.get('chartData'):
            # Convert chartData to labData format for frontend compatibility
            chart_data = entry.get('chartData')
            lab_data = {
                'analysis': {
                    'analysis': {
                        'test_results': [
                            {
                                'name': chart_data['labels'][i],
                                'value': chart_data['values'][i],
                                'range': chart_data['references'][i],
                                'status': 'Normal' if chart_data['inRange'][i] else 'Abnormal'
                            }
                            for i in range(len(chart_data['labels']))
                        ]
                    }
                }
            }
            formatted_entry['labData'] = lab_data
        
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