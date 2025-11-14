import logging
import fitz  # PyMuPDF
from pathlib import Path
from PIL import Image
import io
from docx import Document
from .extract_text import extract_text_from_image, analyze_image_with_gpt
import os

logger = logging.getLogger(__name__)

POPPLER_PATH = r'C:\Program Files\poppler\Library\bin'

async def process_pdf(file_path: str) -> dict:
    """Process PDF file using PyMuPDF with image detection and OCR"""
    doc = None
    try:
        doc = fitz.open(file_path)
        all_text = ""
        image_count = 0
        medical_images_found = []
        
        for page_num, page in enumerate(doc):
            print(f"📄 Processing PDF page {page_num + 1}")
            
            # Extract text from page
            page_text = page.get_text()
            if page_text.strip():
                all_text += f"\n\n--- Page {page_num + 1} ---\n\n" + page_text.strip()
            
            # Check for images in the page
            images = page.get_images()
            if images:
                print(f"️ Found {len(images)} images on page {page_num + 1}")
                
                for img_index, img in enumerate(images):
                    try:
                        # Extract image from PDF
                        xref = img[0]
                        pix = fitz.Pixmap(doc, xref)
                        
                        # Convert to PIL Image
                        img_data = pix.tobytes("png")
                        pil_image = Image.open(io.BytesIO(img_data))
                        
                        # Analyze image content
                        print(f"🔍 Analyzing image {img_index + 1} on page {page_num + 1}")
                        image_analysis = analyze_image_with_gpt(pil_image)
                        
                        if "error" not in image_analysis:
                            image_count += 1
                            
                            if image_analysis.get("type") == "medical":
                                medical_images_found.append({
                                    "page": page_num + 1,
                                    "image_index": img_index + 1,
                                    "content": image_analysis["content"]
                                })
                                print(f"🏥 Medical image detected on page {page_num + 1}")
                            
                            # Add image content to text
                            image_text = f"\n\n--- Image {img_index + 1} on Page {page_num + 1} ---\n"
                            image_text += f"Type: {image_analysis.get('type', 'unknown')}\n"
                            image_text += f"Content: {image_analysis['content']}\n"
                            all_text += image_text
                        
                        pix = None  # Free memory
                        
                    except Exception as e:
                        logger.error(f"Error processing image {img_index + 1} on page {page_num + 1}: {str(e)}")
                        continue
        
        # Prepare result
        if all_text.strip():
            result = {"text": all_text.strip()}
            
            if image_count > 0:
                result["image_count"] = image_count
                result["medical_images"] = medical_images_found
                print(f"✅ PDF processed: {image_count} images analyzed, {len(medical_images_found)} medical images found")
            
            return result
        else:
            return {"error": "No text content found in PDF"}
            
    except Exception as e:
        logger.error(f"Error processing PDF: {str(e)}")
        return {"error": f"Failed to process PDF: {str(e)}"}
    finally:
        if doc:
            try:
                doc.close()
            except Exception as e:
                logger.error(f"Error closing PDF document: {str(e)}")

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
        with Image.open(file_path) as image:
            if image.mode == 'RGBA':
                rgb_image = Image.new('RGB', image.size, (255, 255, 255))
                rgb_image.paste(image, mask=image.split()[3])
                image = rgb_image
            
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