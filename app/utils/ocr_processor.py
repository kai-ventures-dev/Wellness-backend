import os
import pytesseract
from PIL import Image
from pdf2image import convert_from_path
from docx import Document
import io
import logging
from pathlib import Path
import time
from .medical_image_analyzer import medical_image_analyzer

# Set up logging
logger = logging.getLogger(__name__)

# Configure paths
POPPLER_PATH = r'C:\Program Files\poppler\Library\bin'
pytesseract.pytesseract.tesseract_cmd = r'C:\Program Files\Tesseract-OCR\tesseract.exe'

def check_dependencies():
    """Check if required dependencies are properly installed"""
    try:
        # Check Poppler
        poppler_path = Path(POPPLER_PATH)
        if not poppler_path.exists() or not (poppler_path / 'pdftoppm.exe').exists():
            raise Exception(
                "Poppler is not properly installed. Please install from "
                "https://github.com/oschwartz10612/poppler-windows/releases/ "
                "and extract to C:\\Program Files\\poppler"
            )
        
        # Check Tesseract
        pytesseract.get_tesseract_version()
        
        logger.info("All dependencies checked successfully")
        return True
    except Exception as e:
        logger.error(f"Dependency check failed: {str(e)}")
        raise

def extract_text_from_image(image) -> str:
    """Extract text from a PIL Image object"""
    try:
        return pytesseract.image_to_string(image)
    except Exception as e:
        logger.error(f"Error extracting text from image: {str(e)}")
        return ""

def process_pdf(file_path: str) -> dict:
    """Process PDF file - converts to images and extracts text from each page"""
    try:
        # Check dependencies before processing
        check_dependencies()
        
        # Convert PDF to images with specified DPI for better quality
        pages = convert_from_path(
            file_path,
            poppler_path=POPPLER_PATH,
            dpi=300,  # Higher DPI for better quality
            fmt='jpeg'  # JPEG format for better memory handling
        )
        
        results = []
        for i, page in enumerate(pages, 1):
            # Enhance image before OCR
            page = page.convert('L')  # Convert to grayscale
            text = extract_text_from_image(page)
            
            if text.strip():
                results.append({
                    "page": i,
                    "type": "text",
                    "content": text.strip()
                })
        
        if not results:
            return {"error": "No readable text found in PDF"}
        
        return {
            "type": "pdf",
            "total_pages": len(pages),
            "content": results
        }
    except Exception as e:
        logger.error(f"Error processing PDF: {str(e)}")
        return {"error": f"Failed to process PDF: {str(e)}"}

def process_docx(file_path: str) -> dict:
    """Process DOCX file - extracts text and handles embedded images"""
    try:
        doc = Document(file_path)
        results = []
        
        # Process each paragraph
        for para in doc.paragraphs:
            if para.text.strip():
                results.append({
                    "type": "text",
                    "content": para.text.strip()
                })
        
        # Process tables if present
        for table in doc.tables:
            for row in table.rows:
                for cell in row.cells:
                    if cell.text.strip():
                        results.append({
                            "type": "text",
                            "content": cell.text.strip()
                        })
        
        # Process images from document
        temp_dir = Path(file_path).parent / "temp_images"
        temp_dir.mkdir(exist_ok=True)
        
        try:
            # Extract and process embedded images
            for rel in doc.part.rels.values():
                if "image" in rel.target_ref:
                    try:
                        image_data = rel.target_part.blob
                        image = Image.open(io.BytesIO(image_data))
                        
                        # Convert to RGB if necessary
                        if image.mode not in ('L', 'RGB'):
                            image = image.convert('RGB')
                        
                        # Extract text from image
                        image_text = extract_text_from_image(image)
                        if image_text.strip():
                            results.append({
                                "type": "image_text",
                                "content": image_text.strip()
                            })
                    except Exception as img_err:
                        logger.warning(f"Failed to process embedded image: {str(img_err)}")
                        continue
        finally:
            # Cleanup temp directory
            if temp_dir.exists():
                for file in temp_dir.glob("*"):
                    try:
                        file.unlink()
                    except:
                        pass
                temp_dir.rmdir()
        
        if not results:
            return {"error": "No content found in document"}
            
        return {
            "type": "docx",
            "content": results
        }
    except Exception as e:
        logger.error(f"Error processing DOCX: {str(e)}")
        return {"error": f"Failed to process DOCX: {str(e)}"}

def process_image(file_path: str) -> dict:
    """Process image file"""
    try:
        start_time = time.time()
        logger.info(f"Starting image processing for: {file_path}")
        
        # Try medical image analysis first
        try:
            logger.info("Attempting medical image analysis")
            result = medical_image_analyzer.analyze_image(file_path)
            if result and "type" in result and result["type"] == "medical_image":
                duration = time.time() - start_time
                logger.info(f"🕒 Medical image processing time: {duration:.2f} seconds")
                return result
        except Exception as e:
            logger.warning(f"Medical image analysis failed: {str(e)}")
            # Continue with OCR if medical image analysis fails
            
        # If not a medical image, proceed with OCR
        logger.info("Proceeding with OCR analysis")
        with Image.open(file_path) as img:
            # Convert to RGB if necessary
            if img.mode not in ('L', 'RGB'):
                img = img.convert('RGB')
            
            # Convert to grayscale for better OCR
            img = img.convert('L')
            
            # Extract text
            text = extract_text_from_image(img)
            
            duration = time.time() - start_time
            logger.info(f"🕒 OCR processing time: {duration:.2f} seconds")
            
            if text.strip():
                return {
                    "type": "image",
                    "content": [{
                        "type": "text",
                        "content": text.strip()
                    }]
                }
            logger.warning("No text found in image")
            return {"error": "No text found in image"}
    except Exception as e:
        logger.error(f"Error processing image: {str(e)}")
        return {"error": f"Failed to process image: {str(e)}"}

def process_text(file_path: str) -> dict:
    """Process text file"""
    try:
        with open(file_path, 'r', encoding='utf-8') as file:
            text = file.read()
            if text.strip():
                return {
                    "type": "text",
                    "content": [{
                        "type": "text",
                        "content": text.strip()
                    }]
                }
            return {"error": "File is empty"}
    except UnicodeDecodeError:
        # Try different encodings if UTF-8 fails
        for encoding in ['latin-1', 'cp1252', 'iso-8859-1']:
            try:
                with open(file_path, 'r', encoding=encoding) as file:
                    text = file.read()
                    if text.strip():
                        return {
                            "type": "text",
                            "content": [{
                                "type": "text",
                                "content": text.strip()
                            }]
                        }
            except UnicodeDecodeError:
                continue
        return {"error": "Unable to read file with supported encodings"}
    except Exception as e:
        logger.error(f"Error processing text file: {str(e)}")
        return {"error": f"Failed to process text file: {str(e)}"}

async def process_file(file_path: str) -> dict:
    """
    Process file based on its extension.
    Returns structured content including text from both document and embedded images.
    """
    start_time = time.time()
    try:
        ext = Path(file_path).suffix.lower()
        
        # Process based on file type
        if ext in {'.pdf'}:
            result = process_pdf(file_path)
        elif ext in {'.docx', '.doc'}:
            result = process_docx(file_path)
        elif ext in {'.png', '.jpg', '.jpeg'}:
            result = process_image(file_path)
        elif ext == '.txt':
            result = process_text(file_path)
        else:
            return {"error": f"Unsupported file type: {ext}"}

        # If processing was successful, combine all text content
        if "error" not in result:
            all_text = []
            for item in result["content"]:
                if isinstance(item, dict) and "content" in item:
                    all_text.append(item["content"])
            
            result["text"] = "\n\n".join(all_text)
        
        end_time = time.time()
        duration = end_time - start_time
        logger.info(f"🕒 Text Extraction Time: {duration:.2f} seconds")
        
        return result
    except Exception as e:
        end_time = time.time()
        duration = end_time - start_time
        logger.error(f"Error processing file: {str(e)}")
        logger.info(f"🕒 Text Extraction Time (failed): {duration:.2f} seconds")
        return {"error": f"Failed to process file: {str(e)}"} 