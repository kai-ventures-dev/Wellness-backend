import io
import base64
from PIL import Image
from typing import Dict
import logging
from openai import OpenAI
import pytesseract
import os

logger = logging.getLogger(__name__)

# Initialize OpenAI client
client = OpenAI()

async def extract_text_from_image(image: Image.Image) -> str:
    """Extract text from image using OCR"""
    try:
        # Convert image to RGB if necessary
        if image.mode not in ('L', 'RGB'):
            image = image.convert('RGB')
        
        # Use pytesseract to extract text
        text = pytesseract.image_to_string(image)
        
        if text.strip():
            return text.strip()
        return ""
        
    except Exception as e:
        logger.error(f"Error processing image: {str(e)}")
        return ""

def analyze_image_with_gpt(image: Image.Image) -> Dict[str, str]:
    """
    Analyze image using GPT-4o-mini API to determine content type and extract information
    """
    # Save image to temporary buffer
    with io.BytesIO() as buffer:
        image.save(buffer, format="JPEG")
        base64_image = base64.b64encode(buffer.getvalue()).decode("utf-8")

    try:
        response = client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "text",
                            "text": "Analyze this image. If it contains only text, respond with 'TYPE: TEXT' followed by the text content. If it's a medical image (like X-ray, CT scan, MRI, etc.), respond with 'TYPE: MEDICAL' followed by a detailed medical description of what you see in the image.",
                        },
                        {
                            "type": "image_url",
                            "image_url": {
                                "url": f"data:image/jpeg;base64,{base64_image}"
                            },
                        },
                    ],
                }
            ],
            max_tokens=500,
        )

        content = response.choices[0].message.content

        print("GPT Response: ", content)
        
        # Parse the response
        if content.startswith("TYPE: TEXT"):
            return {
                "type": "text",
                "content": content[11:].strip()  # Remove "TYPE: TEXT" prefix
            }
        elif content.startswith("TYPE: MEDICAL"):
            return {
                "type": "medical",
                "content": content[13:].strip()  # Remove "TYPE: MEDICAL" prefix
            }
        else:
            return {
                "type": "unknown",
                "content": content.strip()
            }

    except Exception as e:
        logger.error(f"Error analyzing image with GPT: {str(e)}")
        return {"error": f"Failed to analyze image: {str(e)}"}

