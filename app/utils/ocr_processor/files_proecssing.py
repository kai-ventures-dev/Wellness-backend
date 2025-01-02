import logging
from pathlib import Path
from PIL import Image
import io
from pdf2image import convert_from_path
from docx import Document
from .extract_text import extract_text_from_image
logger = logging.getLogger(__name__)

# Configure paths
POPPLER_PATH = r'C:\Program Files\poppler\Library\bin'

def process_pdf(file_path: str) -> dict:
    """Process PDF file - converts to images and extracts text from each page"""
    from .ocr_processor_m import check_dependencies
    try:
        # Check dependencies before processing
        check_dependencies(POPPLER_PATH)
        
        pages = convert_from_path(
            file_path,
            poppler_path=POPPLER_PATH,
            dpi=300,
            fmt='jpeg'
        )
        
        results = []
        for i, page in enumerate(pages, 1):
            # Process the page
            page_rgb = page.convert('RGB')
            analysis_result = extract_text_from_image(page_rgb)
            
            if "error" not in analysis_result:
                results.append({
                    "page": i,
                    "type": analysis_result["type"],
                    "content": analysis_result["content"]
                })
        
        if not results:
            return {"error": "No content found in PDF"}
        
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
                        
                        # Analyze image with GPT
                        analysis_result = extract_text_from_image(image)
                        if "error" not in analysis_result:
                            results.append({
                                "type": analysis_result["type"],
                                "content": analysis_result["content"]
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
        with Image.open(file_path) as img:
            # Convert to RGB if necessary
            if img.mode not in ('L', 'RGB'):
                img = img.convert('RGB')
            
            analysis_result = extract_text_from_image(img)
            
            if "error" not in analysis_result:
                return {
                    "type": "image",
                    "content": [{
                        "type": analysis_result["type"],
                        "content": analysis_result["content"]
                    }]
                }
            return {"error": "Failed to analyze image"}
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
