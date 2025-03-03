import logging
import re
import shutil
from pathlib import Path
from openai import OpenAI
import os
import json

logger = logging.getLogger(__name__)

USER_ID_PATTERN = re.compile(r'^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$')

def cleanup_temp_folder(temp_path: Path) -> None:
    """Clean up temporary folder and its contents"""
    try:
        if temp_path.exists():
            temp_dir = temp_path.parent
            shutil.rmtree(temp_dir)
            logger.info(f"Successfully cleaned up temp directory: {temp_dir}")
    except Exception as e:
        logger.error(f"Error cleaning up temp directory: {str(e)}")

def validate_user(user_id: str) -> bool:
    """Validate user ID format (UUID format or numbers and hyphens allowed)"""
    if not user_id:
        return True 
    return bool(USER_ID_PATTERN.match(user_id))

def has_medical_data(text: str) -> bool:
    """
    Check if the text contains medical data using GPT API for accurate detection.
    Returns True if medical data is detected, False otherwise.
    """
    try:
        client = OpenAI(api_key=os.getenv('OPENAI_API_KEY'))
        
        system_prompt = """You are a medical data detection system. Analyze the given text and determine if it contains 
        any medical related information such as lab results, prescriptions, medical reports, or any other medical data. 
        Respond with a JSON object containing:
        - "contains_medical_data": boolean
        """
        
        user_prompt = f"Analyze this text for medical data: {text[:1000]}"
        
        response = client.chat.completions.create(
            model="gpt-4o-mini", 
            response_format={ "type": "json_object" },
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt}
            ],
            temperature=0.1
        )
        
        response_text = response.choices[0].message.content
        print("GPT Raw Response: ", response_text)
        
        result = json.loads(response_text)
        print("Parsed GPT Response: ", result)
        
        if result.get("contains_medical_data", False):
            logger.info("Medical data detected by GPT")
            return True
            
        logger.info("No medical data detected by GPT")
        return False
        
    except Exception as e:
        logger.error(f"Error in GPT medical data detection: {str(e)}")
        return False

