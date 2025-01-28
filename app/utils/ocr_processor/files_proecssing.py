import logging
import fitz  # PyMuPDF
from pathlib import Path
from PIL import Image
import io
from docx import Document
from .extract_text import extract_text_from_image, analyze_image_with_gpt
import os

logger = logging.getLogger(__name__)

# Configure paths
POPPLER_PATH = r'C:\Program Files\poppler\Library\bin'

async def process_pdf(file_path: str) -> dict:
    """Process PDF file using PyMuPDF"""
    try:
        doc = fitz.open(file_path)
        text = ""
        for page in doc:
            text += page.get_text()
        
        if text.strip():
            return {"text": text.strip()}
        return {"error": "No text content found in PDF"}
            
    except Exception as e:
        logger.error(f"Error processing PDF: {str(e)}")
        return {"error": f"Failed to process PDF: {str(e)}"}

async def process_docx(file_path: str) -> dict:
    """Process DOCX file"""
    try:
        doc = Document(file_path)
        text_content = []
        
        for paragraph in doc.paragraphs:
            if paragraph.text.strip():
                text_content.append(paragraph.text)
                
        if text_content:
            return {"text": "\n\n".join(text_content)}
        return {"error": "No text content found in DOCX"}
        
    except Exception as e:
        logger.error(f"Error processing DOCX: {str(e)}")
        return {"error": f"Failed to process DOCX: {str(e)}"}

async def process_image(file_path: str) -> dict:
    """Process image file"""
    try:
        # Open image using PIL
        with Image.open(file_path) as image:
            # Convert RGBA to RGB if needed
            if image.mode == 'RGBA':
                rgb_image = Image.new('RGB', image.size, (255, 255, 255))
                rgb_image.paste(image, mask=image.split()[3])
                image = rgb_image
            
            # Use GPT-4 to analyze the image
            result = analyze_image_with_gpt(image)
            if "error" not in result:
                return {"text": result["content"]}
            return result
    except Exception as e:
        logger.error(f"Error processing image: {str(e)}")
        return {"error": f"Failed to process image: {str(e)}"}

async def process_text(file_path: str) -> dict:
    """Process text file"""
    try:
        with open(file_path, 'r', encoding='utf-8') as file:
            text = file.read()
            if text.strip():
                return {"text": text}
            return {"error": "No text content found in text file"}
            
    except Exception as e:
        logger.error(f"Error processing text file: {str(e)}")
        return {"error": f"Failed to process text file: {str(e)}"}
