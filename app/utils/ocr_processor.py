import os
from pathlib import Path
import docx
import asyncio
from typing import Dict, Any
import pytesseract
from PIL import Image
from pdf2image import convert_from_path
import tempfile

# Set Tesseract CMD path for image and PDF processing only
pytesseract.pytesseract.tesseract_cmd = r'C:\Program Files\Tesseract-OCR\tesseract.exe'

# Set Poppler path for PDF processing
POPPLER_PATH = r'C:\Program Files\poppler\Library\bin'

def check_poppler_installation():
    """Check if Poppler is properly installed"""
    try:
        # Try to find pdftoppm.exe in the Poppler path
        poppler_exe = Path(POPPLER_PATH) / 'pdftoppm.exe'
        if not poppler_exe.exists():
            raise Exception(
                "Poppler is not properly installed. Please install Poppler from "
                "https://github.com/oschwartz10612/poppler-windows/releases/ "
                "and extract it to C:\\Program Files\\poppler"
            )
    except Exception as e:
        raise Exception(f"Poppler check failed: {str(e)}")

def extract_text_from_docx(file_path: Path) -> str:
    """Extract text from Word document without using OCR"""
    try:
        doc = docx.Document(file_path)
        
        # Extract text from paragraphs
        text = []
        for paragraph in doc.paragraphs:
            if paragraph.text.strip():
                text.append(paragraph.text)
        
        # Extract text from tables
        for table in doc.tables:
            for row in table.rows:
                for cell in row.cells:
                    if cell.text.strip():
                        text.append(cell.text)
        
        return "\n".join(text)
    except Exception as e:
        raise Exception(f"Failed to read Word document: {str(e)}")

async def process_image_with_ocr(image_path: Path) -> str:
    """Process image using Tesseract OCR"""
    try:
        image = Image.open(image_path)
        text = pytesseract.image_to_string(image)
        return text.strip()
    except Exception as e:
        raise Exception(f"Failed to process image: {str(e)}")

async def process_pdf_with_ocr(pdf_path: Path) -> str:
    """Process PDF using pdf2image and Tesseract OCR"""
    try:
        # Check Poppler installation before processing
        check_poppler_installation()
        
        with tempfile.TemporaryDirectory() as temp_dir:
            try:
                pages = convert_from_path(
                    pdf_path,
                    poppler_path=POPPLER_PATH,
                    dpi=300,  # Increase DPI for better quality
                    fmt='jpeg',  # Use JPEG format for better memory usage
                    thread_count=2  # Use multiple threads for faster processing
                )
            except Exception as e:
                raise Exception(f"PDF conversion failed: {str(e)}")
            
            if not pages:
                raise Exception("No pages found in PDF")
            
            text = ""
            for i, page in enumerate(pages):
                try:
                    page_text = pytesseract.image_to_string(page)
                    if page_text.strip():
                        text += f"[Page {i+1}]\n{page_text}\n\n"
                except Exception as e:
                    text += f"[Page {i+1} - OCR Failed: {str(e)}]\n\n"
            
            return text.strip() if text.strip() else "No readable text found in PDF"
    except Exception as e:
        raise Exception(f"Failed to process PDF: {str(e)}")

async def process_text_file(file_path: Path) -> str:
    """Process text file by reading its contents"""
    try:
        with open(file_path, 'r', encoding='utf-8') as file:
            return file.read().strip()
    except UnicodeDecodeError:
        # Try different encodings if UTF-8 fails
        encodings = ['latin-1', 'cp1252', 'iso-8859-1']
        for encoding in encodings:
            try:
                with open(file_path, 'r', encoding=encoding) as file:
                    return file.read().strip()
            except UnicodeDecodeError:
                continue
        raise Exception("Unable to read text file with supported encodings")
    except Exception as e:
        raise Exception(f"Failed to read text file: {str(e)}")

async def process_file(file_path: Path) -> Dict[str, Any]:
    """Main function to process files based on their extension"""
    try:
        file_ext = file_path.suffix.lower()
        
        # Process each file type with appropriate method
        if file_ext in ['.doc', '.docx']:
            text = extract_text_from_docx(file_path)
        elif file_ext in ['.jpg', '.jpeg', '.png']:
            text = await process_image_with_ocr(file_path)
        elif file_ext == '.pdf':
            text = await process_pdf_with_ocr(file_path)
        elif file_ext == '.txt':
            text = await process_text_file(file_path)
        else:
            return {"error": f"Unsupported file type: {file_ext}"}
        
        # Check if any text was extracted
        if not text.strip():
            return {"error": "No text content found in the document"}
        
        return {"text": text.strip()}
        
    except Exception as e:
        return {"error": str(e)} 