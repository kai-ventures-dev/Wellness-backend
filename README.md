# Document Processing API

Backend service for processing and storing documents with OCR capabilities.

## Core Features
- Upload multiple documents (PDF, Images, DOC, DOCX, TXT)
- Extract text using OCR
- Store files in Firebase Storage
- Organize files by user ID
- Simple test interface included

## Setup Guide

### Prerequisites

1. **Python**
   - Download Python 3.12 from [python.org](https://www.python.org/downloads/)
   - Check "Add Python to PATH" during installation

2. **Git**
   - Download from [git-scm.com](https://git-scm.com/download/win)
   - Install with default options

3. **Tesseract OCR**
   - Download from [UB Mannheim](https://github.com/UB-Mannheim/tesseract/wiki)
   - Install to `C:\Program Files\Tesseract-OCR`
   - Add to PATH

4. **Poppler**
   - Download from [poppler releases](https://github.com/oschwartz10612/poppler-windows/releases/)
   - Extract to `C:\Program Files\poppler`
   - Add to PATH

5. **Google Cloud CLI**
   - Download from [cloud.google.com](https://cloud.google.com/sdk/docs/install)
   - Initialize and select project:
     ```bash
     gcloud init
     # Select project: wellness-app-442920
     ```
   - Set up authentication:
     ```bash
     gcloud auth application-default login
     ```

### Project Setup

1. **Clone Repository**
   ```bash
   git clone git@github.com:kai-ventures-dev/Wellness-backend.git
   cd Wellness-backend
   ```

2. **Create Virtual Environment**
   ```bash
   python -m venv venv
   venv\Scripts\activate
   ```

3. **Install Dependencies**
   ```bash
   pip install -r requirements.txt
   pip install --upgrade setuptools
   ```

4. **Environment Configuration**
   - Place the `.env` file in the project's root directory

## Running the Project

1. **Start Server**
   ```bash
   python run.py
   ```

2. **Access Application**
   - Open browser: `http://localhost:8000`
   - Use web interface for testing

## API Documentation

### File Upload 
`POST /api/upload`

Upload and process one or more files.

**Parameters:**
- `files`: Multiple file upload (form-data)
- `user_id`: Optional query parameter for file organization

**Supported File Types:**
- Images: .jpg, .jpeg, .png
- Documents: .pdf, .doc, .docx, .txt

**Success Response (200):**
```json
{
    "user_id": "123456",
    "total_files": 1,
    "successful": 1,
    "failed": 0,
    "results": [
        {
            "filename": "document.pdf",
            "saved_as": "20231212_123456_document.pdf",
            "text": "Extracted text content...",
            "storage_url": "https://firebase-url...",
            "status": "success"
        }
    ]
}
```

### List Files
`GET /api/files`

Retrieve list of stored files for a specific user.

**Parameters:**
- `user_id`: Required query parameter

**Success Response (200):**
```json
{
    "files": [
        {
            "filename": "document.pdf",
            "path": "uploads/123456/document.pdf",
            "url": "https://firebase-url...",
            "user_id": "123456"
        }
    ],
    "count": 1
}
```

**Not Found Response (404):**
```json
{
    "error": "No files found for user ID: 123456",
    "files": [],
    "count": 0
}
```

## File Processing Workflow

1. **Upload Process**
   - Files are received through multipart form data
   - Each file is temporarily saved
   - OCR processing extracts text content
   - File is uploaded to Firebase Storage
   - Temporary file is deleted
   - Response includes file details and extracted text

2. **Storage Organization**
   - Files are stored in Firebase with path: `uploads/{user_id}/{filename}`
   - Filenames include timestamp for uniqueness
   - User ID is generated if not provided
   - Each user's files are stored in separate directories

3. **Error Handling**
   - Invalid file types are rejected
   - Failed OCR attempts are reported
   - Upload failures are tracked
   - Temporary files are cleaned up

## Test Interface 

A simple web interface is provided at `http://localhost:8000` for testing:
- Multiple file selection
- Optional user ID input
- Response display with extracted text
