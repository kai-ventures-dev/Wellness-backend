# Document OCR API

A FastAPI application that processes uploaded files (images, PDFs, text files, and Word documents) using OCR with Google Cloud Vision API.

## Features

- File upload endpoint (`/upload`)
- Supports multiple file types (.jpg, .jpeg, .png, .pdf, .txt, .doc, .docx)
- File validation (extension and MIME type)
- OCR processing using Google Cloud Vision API
- Error handling for various scenarios

## Prerequisites

- Python 3.8+
- Google Cloud Vision API credentials
- Python-magic (requires `libmagic` on your system)

### System Dependencies

#### Windows
Download and install the `libmagic` DLL from [here](https://github.com/pidydx/libmagicwin64)

#### Linux
```bash
sudo apt-get install libmagic1
```

## Setup

1. Clone the repository
2. Create a virtual environment:
   ```bash
   python -m venv venv
   source venv/bin/activate  # On Windows: venv\Scripts\activate
   ```

3. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```

4. Set up Google Cloud Vision API:
   - Create a project in Google Cloud Console
   - Enable the Vision API
   - Create a service account and download the JSON credentials
   - Set the environment variable:
     ```bash
     set GOOGLE_APPLICATION_CREDENTIALS=path/to/your/credentials.json
     ```

5. Create a temp directory:
   ```bash
   mkdir temp
   ```

## Running the Application

```bash
uvicorn main:app --reload
```

The API will be available at `http://localhost:8000`

## API Documentation

Once the application is running, visit:
- Swagger UI: `http://localhost:8000/docs`
- ReDoc: `http://localhost:8000/redoc`

## API Endpoints

### POST /upload

Upload a file for OCR processing.

**Request:**
- Method: POST
- Content-Type: multipart/form-data
- Body: file (binary)

**Response:**
```json
{
    "filename": "example.pdf",
    "text": "Extracted text content..."
}
```

## Error Handling

The API handles various error scenarios:
- Unsupported file types
- Invalid MIME types
- Empty documents
- Processing errors
- API errors

Each error returns an appropriate HTTP status code and a meaningful error message. 