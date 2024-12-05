import os
from fastapi import FastAPI, File, UploadFile
from fastapi.responses import JSONResponse
from PIL import Image
import pytesseract
import io
import re

# Set Tesseract CMD path - update this path according to your installation
pytesseract.pytesseract.tesseract_cmd = r'C:\Program Files\Tesseract-OCR\tesseract.exe'

app = FastAPI(title="OCR API")

def clean_text(text: str) -> str:
    # Remove extra whitespace and normalize line breaks
    text = ' '.join(text.split())
    # Remove any remaining escape characters
    text = text.strip()
    return text

@app.post("/extract-text/")
async def extract_text(file: UploadFile = File(...)):
    try:
        # Read the image file
        contents = await file.read()
        image = Image.open(io.BytesIO(contents))
        
        # Extract text from the image using Tesseract
        text = pytesseract.image_to_string(image)
        
        # Clean the extracted text
        cleaned_text = clean_text(text)
        
        return JSONResponse(content={"text": cleaned_text}, status_code=200)
    except Exception as e:
        return JSONResponse(
            content={"error": str(e)},
            status_code=500
        )

@app.get("/")
async def root():
    return {"message": "Welcome to OCR API. Use /extract-text/ endpoint to upload an image and extract text."} 