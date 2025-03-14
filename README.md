# Wellness Backend API

Backend service for the Wellness Health Assistant platform, providing document processing, health analytics, and AI-powered insights.

## Core Features

- **Document Processing**
  - Upload and process medical documents (PDF, PNG, JPG, JPEG)
  - Extract text using OCR
  - Analyze lab results and medical images
  - Store files in Firebase Storage

- **Health Data Analysis**
  - Lab result interpretation with AI
  - Wellness goal recommendation generation
  - Health activity impact analysis

- **API Services**
  - Authentication and user management
  - Document storage and retrieval
  - AI-powered analytics endpoints
  - Custom prompt handling for all AI features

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
     # Select project: wellness-app-a00a6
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
   - Place the `.env` file in the project's root directory with the following variables:
     ```
     FIREBASE_API_KEY=your_api_key
     FIREBASE_AUTH_DOMAIN=your_auth_domain
     FIREBASE_DATABASE_URL=your_database_url
     FIREBASE_PROJECT_ID=your_project_id
     FIREBASE_STORAGE_BUCKET=your_storage_bucket
     FIREBASE_MESSAGING_SENDER_ID=your_messaging_sender_id
     FIREBASE_APP_ID=your_app_id
     FIREBASE_MEASUREMENT_ID=your_measurement_id
     GOOGLE_CLOUD_PROJECT=your_project_id
     OPENAI_API_KEY=your_openai_api_key
     ```

## Running the Backend

1. **Start Server**
   ```bash
   python main.py
   ```

2. **Server Information**
   - Default port: 8080
   - All API endpoints available at `http://localhost:8080/api/`

## Backend Architecture

### Core Components

- **Flask Application**
  - Main application server
  - Blueprint-based route organization
  - Error handling and logging

- **Firebase Integration**
  - Authentication services
  - Firestore database for document metadata
  - Cloud Storage for file storage

- **Document Processing**
  - OCR text extraction using Tesseract
  - PDF processing with Poppler
  - Image processing with Pillow

- **AI Services**
  - OpenAI API integration
  - LangChain for structured prompts
  - Custom prompt handling

## API Documentation

### Authentication

#### Register User
`POST /api/auth/register`

Register a new user.

**Request Body:**
```json
{
    "email": "user@example.com",
    "password": "securepassword"
}
```

#### Login
`POST /api/auth/login`

Authenticate a user.

**Request Body:**
```json
{
    "email": "user@example.com",
    "password": "securepassword"
}
```

#### Reset Password
`POST /api/auth/reset-password`

Send password reset email.

**Request Body:**
```json
{
    "email": "user@example.com"
}
```

### Document Management

#### Upload Documents
`POST /api/upload`

Upload and process one or more medical documents.

**Parameters:**
- `files`: Multiple file upload (form-data)
- `custom_prompt`: Optional custom prompt for lab analysis

**Supported File Types:**
- Images: .jpg, .jpeg, .png
- Documents: .pdf

**Success Response (200):**
```json
{
    "user_id": "user123",
    "total_files": 1,
    "medical_files": ["document.pdf"],
    "skipped_files": [],
    "analysis": {
        "test_results": [...],
        "abnormal_values": [...],
        "vital_signs": [...],
        "summary": "..."
    }
}
```

### Health Analytics

#### Wellness Recommendations
`POST /api/recommendations`

Get personalized wellness goal recommendations based on abnormal test results.

**Request Body:**
```json
{
    "abnormal_tests": [
        {"name": "Glucose", "value": "120", "units": "mg/dL", "range": "70-100"}
    ],
    "custom_prompt": "Optional custom prompt for recommendations"
}
```

**Success Response (200):**
```json
{
    "status": "success",
    "data": {
        "Glucose": {
            "target_range": "70-100",
            "status": "High",
            "timeline": "4-6 weeks",
            "actions": [...]
        }
    }
}
```

#### Generate Questions
`GET /api/generate-questions/{user_id}`

Generate personalized questions for healthcare providers based on medical documents.

**Query Parameters:**
- `custom_prompt`: Optional custom prompt for question generation

**Success Response (200):**
```json
{
    "status": "success",
    "data": {
        "questions": [
            {
                "question": "...",
                "context": "...",
                "priority": "High"
            }
        ]
    }
}
```

### Chat Services

#### Send Message
`POST /api/chat/chat/{user_id}`

Send a message to the AI health assistant.

**Request Body:**
```json
{
    "message": "What do my glucose levels mean?",
    "has_documents": true,
    "custom_prompt": "Optional custom prompt for the assistant"
}
```

**Success Response (200):**
Streaming response with the assistant's message.

#### Get Chat History
`GET /api/chat/chat-history/{user_id}`

Retrieve chat history for a user.

**Success Response (200):**
```json
{
    "messages": [
        {
            "role": "user",
            "content": "What do my glucose levels mean?",
            "timestamp": "2023-06-15T14:30:00Z"
        },
        {
            "role": "assistant",
            "content": "...",
            "timestamp": "2023-06-15T14:30:05Z"
        }
    ]
}
```

#### Clear Chat History
`DELETE /api/chat/chat-clear/{user_id}`

Clear chat history for a user.

**Success Response (200):**
```json
{
    "message": "Chat history cleared successfully"
}
```

### Custom Prompts

#### Get Prompt
`GET /api/prompts/{prompt_type}`

Get a custom prompt for a specific feature.

**Path Parameters:**
- `prompt_type`: Type of prompt (lab_analyzer, wellness_goals, questions, chat, health_tracking)

**Success Response (200):**
```json
{
    "prompt": "Custom prompt text or default if not set",
    "is_default": true/false
}
```

#### Set Prompt
`POST /api/prompts/{prompt_type}`

Set a custom prompt for a specific feature.

**Path Parameters:**
- `prompt_type`: Type of prompt (lab_analyzer, wellness_goals, questions, chat, health_tracking)

**Request Body:**
```json
{
    "prompt": "Custom prompt text",
    "reset": false
}
```

**Success Response (200):**
```json
{
    "message": "Prompt updated successfully",
    "prompt_type": "lab_analyzer"
}
```

## File Processing Workflow

1. **Upload Process**
   - Files are received through multipart form data
   - Each file is temporarily saved
   - OCR processing extracts text content
   - AI analyzes the extracted text for lab results and medical information
   - File is uploaded to Firebase Storage
   - Temporary file is deleted
   - Response includes file details and analysis results

2. **Storage Organization**
   - Files are stored in Firebase with path: `users/{user_id}/documents/{filename}`
   - Each user's files are stored in separate directories
   - Document metadata is stored in Firestore

3. **Error Handling**
   - Invalid file types are rejected
   - Failed OCR attempts are reported
   - Upload failures are tracked
   - Temporary files are cleaned up

## Development

### Project Structure
```
Wellness-backend/
├── app/
│   ├── api/
│   │   ├── routes/
│   │   │   ├── auth_routes.py
│   │   │   ├── chat_routes.py
│   │   │   ├── prompts_routes.py
│   │   │   └── routes_m.py
│   │   └── __init__.py
│   ├── utils/
│   │   ├── lab_analyzer/
│   │   │   └── lab_analyzer_m.py
│   │   ├── document_processor.py
│   │   └── firebase_utils.py
│   └── __init__.py
├── frontend/
├── run.py
├── requirements.txt
└── .env
```
