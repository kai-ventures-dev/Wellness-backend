import io
import logging
from pathlib import Path
import time
import os
from .files_proecssing import process_pdf, process_docx, process_image, process_text

# Set up logging
logger = logging.getLogger(__name__)

async def process_file(file_path: str) -> dict:
    """
    Process a file and extract text content
    Returns a dictionary with the extracted text or error message
    """
    start_time = time.time()
    
    try:
        file_path = str(file_path)
        file_extension = Path(file_path).suffix.lower()
        
        # Process based on file type
        if file_extension in ['.pdf']:
            result = await process_pdf(file_path)
        elif file_extension in ['.docx', '.doc']:
            result = await process_docx(file_path)
        elif file_extension in ['.jpg', '.jpeg', '.png', '.bmp', '.tiff', '.tif']:
            result = await process_image(file_path)
        elif file_extension in ['.txt']:
            result = await process_text(file_path)
        else:
            result = {"error": f"Unsupported file type: {file_extension}"}
        
        duration = time.time() - start_time
        logger.info(f"🕒 Text Extraction Time: {duration:.2f} seconds")
        print(f"🕒 Text Extraction Time: {duration:.2f} seconds")
        
        return result
        
    except Exception as e:
        duration = time.time() - start_time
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