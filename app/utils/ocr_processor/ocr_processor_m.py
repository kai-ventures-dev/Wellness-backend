import io
import logging
from pathlib import Path
import time
from .files_proecssing import process_pdf, process_docx, process_image, process_text

# Set up logging
logger = logging.getLogger(__name__)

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
        print(f"🕒 Text Extraction Time: {duration:.2f} seconds")
        
        return result
    except Exception as e:
        end_time = time.time()
        duration = end_time - start_time
        logger.error(f"Error processing file: {str(e)}")
        logger.info(f"🕒 Text Extraction Time (failed): {duration:.2f} seconds")
        return {"error": f"Failed to process file: {str(e)}"} 

def check_dependencies(POPPLER_PATH):
    """Check if required dependencies are properly installed"""
    # Check Poppler
    poppler_path = Path(POPPLER_PATH)
    if not poppler_path.exists() or not (poppler_path / 'pdftoppm.exe').exists():
        raise Exception(
            "Poppler is not properly installed. Please install from "
            "https://github.com/oschwartz10612/poppler-windows/releases/ "
            "and extract to C:\\Program Files\\poppler"
        )