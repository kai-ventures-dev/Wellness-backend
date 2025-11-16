# Wellness Backend API Endpoints Documentation

This document lists all API endpoints exposed by the Wellness Backend Flask application.

## Base URL

The API base URL depends on your deployment:
- **Local Development**: `http://localhost:8080`
- **Google Cloud Run**: Your Cloud Run service URL

All endpoints are prefixed with `/api` unless otherwise specified.

---

## Authentication Endpoints (`/api/auth/*`)

### Sign Up - Initiate
**POST** `/api/auth/signup/initiate`

Create a new user account.

**Request Headers:**
- `Content-Type: application/json`

**Request Body:**
```json
{
  "email": "user@example.com",
  "password": "SecurePassword123",
  "firstName": "John",
  "lastName": "Doe",
  "guestFingerprint": "optional_guest_fingerprint"
}
```

**Response:**
- **201 Created**: Account created successfully
  ```json
  {
    "status": "success",
    "message": "Account created successfully. Please verify your email.",
    "user": {
      "uid": "user_id",
      "email": "user@example.com",
      "firstName": "John",
      "lastName": "Doe"
    }
  }
  ```
- **400 Bad Request**: Missing required fields
- **409 Conflict**: Email already exists

---

### Sign Up - Verify
**POST** `/api/auth/signup/verify`

Verify email and complete signup process.

**Request Headers:**
- `Content-Type: application/json`

**Request Body:**
```json
{
  "email": "user@example.com",
  "password": "SecurePassword123"
}
```

**Response:**
- **200 OK**: Email verified successfully
  ```json
  {
    "message": "Email verified successfully",
    "token": "firebase_id_token",
    "user": {
      "uid": "user_id",
      "email": "user@example.com",
      ...
    }
  }
  ```
- **400 Bad Request**: Email not verified or invalid credentials

---

### Sign Up - Resend Verification
**POST** `/api/auth/signup/resend-verification`

Resend email verification link.

**Request Headers:**
- `Content-Type: application/json`

**Request Body:**
```json
{
  "email": "user@example.com",
  "password": "SecurePassword123"
}
```

**Response:**
- **200 OK**: Verification email sent
- **400 Bad Request**: Missing credentials
- **401 Unauthorized**: Invalid password
- **404 Not Found**: Email not found

---

### Login
**POST** `/api/auth/login`

Authenticate user and get access token.

**Request Headers:**
- `Content-Type: application/json`

**Request Body:**
```json
{
  "email": "user@example.com",
  "password": "SecurePassword123"
}
```

**Response:**
- **200 OK**: Login successful
  ```json
  {
    "status": "success",
    "message": "Login successful",
    "user": {
      "uid": "user_id",
      "email": "user@example.com",
      "firstName": "John",
      "lastName": "Doe",
      "idToken": "firebase_id_token",
      "photoURL": "optional_photo_url"
    },
    "migrationStatus": {
      "success": true,
      "message": "Guest data migrated",
      "stats": {...}
    }
  }
  ```
- **400 Bad Request**: Missing credentials
- **401 Unauthorized**: Invalid credentials
- **403 Forbidden**: Email not verified
- **404 Not Found**: User not found

---

### Social Login
**POST** `/api/auth/social-login`

Handle social login (Google, Facebook, etc.).

**Request Headers:**
- `Content-Type: application/json`

**Request Body:**
```json
{
  "user": {
    "uid": "user_id",
    "email": "user@example.com",
    "provider": "google",
    "firstName": "John",
    "lastName": "Doe",
    "displayName": "John Doe",
    "photoURL": "photo_url"
  },
  "accessToken": "firebase_access_token"
}
```

**Response:**
- **200 OK**: Login successful (existing user)
- **201 Created**: New account created
- **400 Bad Request**: Missing required data
- **401 Unauthorized**: Invalid access token

---

### Reset Password
**POST** `/api/auth/reset-password`

Send password reset email.

**Request Headers:**
- `Content-Type: application/json`
- `Authorization: Bearer <token>` (optional, for authenticated users)

**Request Body:**
```json
{
  "email": "user@example.com"
}
```

**Response:**
- **200 OK**: Password reset email sent
- **400 Bad Request**: Email required
- **404 Not Found**: Email not found
- **429 Too Many Requests**: Too many attempts

---

### Update Profile
**POST/PUT** `/api/auth/profile/update`

Update user profile information.

**Request Headers:**
- `Authorization: Bearer <token>`
- `Content-Type: application/json`

**Request Body:**
```json
{
  "firstName": "John",
  "lastName": "Doe"
}
```

**Response:**
- **200 OK**: Profile updated successfully
- **401 Unauthorized**: Invalid or missing token
- **400 Bad Request**: No valid fields to update

---

### Update Password
**POST** `/api/auth/password/update`

Update user password (sends reset email).

**Request Headers:**
- `Authorization: Bearer <token>`
- `Content-Type: application/json`

**Request Body:**
```json
{
  "currentPassword": "OldPassword123",
  "newPassword": "NewPassword123"
}
```

**Response:**
- **200 OK**: Password reset email sent
- **400 Bad Request**: Missing passwords
- **401 Unauthorized**: Current password incorrect

---

### Update Profile Photo
**POST** `/api/auth/profile/update-photo`

Upload and update user profile photo.

**Request Headers:**
- `Authorization: Bearer <token>`
- `Content-Type: multipart/form-data`

**Request Body:**
- `photo`: Image file (jpg, jpeg, png)

**Response:**
- **200 OK**: Photo updated successfully
  ```json
  {
    "status": "success",
    "message": "Profile photo updated successfully",
    "photoURL": "https://storage.googleapis.com/..."
  }
  ```
- **400 Bad Request**: No file provided or invalid file type
- **401 Unauthorized**: Invalid token

---

## File & Document Management Endpoints (`/api/*`)

### Upload Files
**POST** `/api/upload`

Upload and analyze medical documents.

**Request Headers:**
- `Authorization: Bearer <token>`
- `Content-Type: multipart/form-data`

**Request Body:**
- `files`: One or more files (PDF, PNG, JPG, JPEG, DOC, DOCX)
- `custom_prompt`: (optional) Custom prompt for analysis

**Response:**
- **200 OK**: Files processed successfully
  ```json
  {
    "user_id": "user_id",
    "total_files": 2,
    "medical_files": ["file1.pdf", "file2.jpg"],
    "skipped_files": [],
    "analysis": {
      "analysis": {
        "test_results": [...],
        "abnormal_values": [...],
        "vital_signs": [...],
        "summary": [...],
        "loinc_reference": [...]
      },
      "lab_result_id": "lab_result_id",
      "status": "success",
      "type": "full_analysis"
    },
    "bot_response": "Analysis response",
    "file_details": [...],
    "message": "Files processed successfully"
  }
  ```
- **400 Bad Request**: No files uploaded or file too large (>5MB)
- **401 Unauthorized**: Missing or invalid token
- **500 Internal Server Error**: Processing error

---

### Get User Documents
**GET** `/api/documents`

Retrieve all documents for the authenticated user.

**Request Headers:**
- `Authorization: Bearer <token>`

**Query Parameters:**
- `include_text`: (optional) Include extracted text in response
- `limit`: (optional) Maximum number of documents to return

**Response:**
- **200 OK**: Documents retrieved successfully
  ```json
  {
    "status": "success",
    "documents": [
      {
        "id": "doc_id",
        "name": "filename.pdf",
        "type": "pdf",
        "date": "January 15, 2024",
        "status": "Processed",
        "storageUrl": "https://...",
        "extractedText": "..."
      }
    ]
  }
  ```
- **401 Unauthorized**: Invalid token
- **500 Internal Server Error**: Database error

---

### Delete Document
**DELETE** `/api/documents/<document_id>`

Delete a specific document.

**Request Headers:**
- `Authorization: Bearer <token>`

**Response:**
- **200 OK**: Document deleted successfully
  ```json
  {
    "status": "success",
    "message": "Document deleted successfully",
    "documentId": "doc_id"
  }
  ```
- **401 Unauthorized**: Invalid token
- **404 Not Found**: Document not found
- **500 Internal Server Error**: Deletion error

---

### Get Lab Results
**GET** `/api/lab-results/<user_id>`

Get the latest lab results for a user.

**Request Headers:**
- `Authorization: Bearer <token>`

**Response:**
- **200 OK**: Lab results retrieved
  ```json
  {
    "status": "success",
    "data": {
      "testResults": [...],
      "abnormalValues": [...],
      "vitalSigns": [...],
      "summary": [...],
      "uploadDate": "timestamp",
      "id": "lab_result_id"
    }
  }
  ```
- **401 Unauthorized**: Invalid token
- **403 Forbidden**: User ID mismatch
- **500 Internal Server Error**: Database error

---

### Get Latest Lab Data
**GET** `/api/get-latest-lab-data`

Get the latest lab data for the authenticated user.

**Request Headers:**
- `Authorization: Bearer <token>`

**Query Parameters:**
- `limit`: (optional) Number of documents to retrieve (1-5, default: 1)

**Response:**
- **200 OK**: Lab data retrieved
  ```json
  {
    "analysis": {
      "analysis": {
        "test_results": [...],
        "abnormal_values": [...],
        "vital_signs": [...],
        "summary": [...],
        "loinc_reference": [...]
      },
      "lab_result_id": "lab_result_id",
      "status": "success",
      "type": "full_analysis"
    },
    "bot_response": "Here are your latest lab results.",
    "user_id": "user_id",
    ...
  }
  ```
- **401 Unauthorized**: Invalid token
- **500 Internal Server Error**: Error fetching data

---

### Get Recommendations
**POST** `/api/recommendations`

Get personalized health recommendations for abnormal test results.

**Request Headers:**
- `Authorization: Bearer <token>`
- `Content-Type: application/json`

**Request Body:**
```json
{
  "abnormal_tests": [
    {
      "name": "Glucose",
      "current": 150,
      "range": "70-100",
      "status": "HIGH",
      "units": "mg/dL"
    }
  ]
}
```

**Response:**
- **200 OK**: Recommendations generated
  ```json
  {
    "status": "success",
    "data": {
      "Glucose": {
        "status": "HIGH",
        "actions": [
          {
            "category": "Physical Activity",
            "action": "Take a 15-minute walk after meals",
            "impact": "Helps improve test values"
          }
        ],
        "timeline": "2-4 weeks for noticeable improvement",
        "current": 150,
        "target_range": "70-100"
      }
    }
  }
  ```
- **400 Bad Request**: No abnormal tests provided
- **401 Unauthorized**: Invalid token
- **500 Internal Server Error**: Error generating recommendations

---

### Generate Questions
**GET** `/api/generate-questions/<user_id>`

Generate personalized questions for healthcare providers based on user's medical documents.

**Request Headers:**
- `Authorization: Bearer <token>`

**Response:**
- **200 OK**: Questions generated
  ```json
  {
    "status": "success",
    "data": {
      "questions": [
        {
          "question": "What do my elevated glucose levels mean?",
          "category": "Lab Results",
          "context": "Recent lab results showed glucose level of 150 mg/dL",
          "priority": "High"
        }
      ],
      "questionId": "question_doc_id",
      "sourceDocuments": ["doc_id1", "doc_id2"]
    }
  }
  ```
- **401 Unauthorized**: Invalid token
- **403 Forbidden**: User ID mismatch
- **500 Internal Server Error**: Error generating questions

---

## Health Tracking Endpoints (`/api/health/*`)

### Track Health Action
**POST** `/api/health/track-action/<user_id>`

Record a health action (exercise, medication, etc.).

**Request Headers:**
- `Authorization: Bearer <token>`
- `Content-Type: application/json`

**Request Body:**
```json
{
  "action_type": "exercise",
  "value": 30,
  "unit": "minutes",
  "notes": "Morning walk"
}
```

**Response:**
- **200 OK**: Action tracked successfully
  ```json
  {
    "message": "Health action tracked successfully",
    "id": "action_id"
  }
  ```
- **401 Unauthorized**: Invalid token
- **403 Forbidden**: User ID mismatch
- **500 Internal Server Error**: Error tracking action

---

### Get Health Actions
**GET** `/api/health/actions/<user_id>`

Retrieve health actions for a user.

**Request Headers:**
- `Authorization: Bearer <token>`

**Query Parameters:**
- `start_date`: (optional) Filter actions from this date
- `end_date`: (optional) Filter actions until this date

**Response:**
- **200 OK**: Actions retrieved
  ```json
  {
    "actions": [
      {
        "id": "action_id",
        "timestamp": "timestamp",
        "action_type": "exercise",
        "value": 30,
        "unit": "minutes",
        "notes": "Morning walk"
      }
    ]
  }
  ```
- **401 Unauthorized**: Invalid token
- **403 Forbidden**: User ID mismatch
- **500 Internal Server Error**: Error retrieving actions

---

### Get Impact Analysis
**GET** `/api/health/impact-analysis/<user_id>`

Get AI-powered health impact analysis based on lab results.

**Request Headers:**
- `Authorization: Bearer <token>`

**Response:**
- **200 OK**: Analysis generated
  ```json
  {
    "status": "success",
    "test_analysis": {
      "Glucose": {
        "status": "HIGH",
        "analysis": "Value is 50 units above normal range",
        "recommendations": [...]
      }
    },
    "summary": "Analysis based on your latest lab results."
  }
  ```
- **401 Unauthorized**: Invalid token
- **403 Forbidden**: User ID mismatch
- **500 Internal Server Error**: Error generating analysis

---

## Questions Generator Endpoints (`/api/questions/*`)

### Get Generated Questions
**GET** `/api/questions/generate-questions/<user_id>`

Retrieve all generated questions for a user, organized by date.

**Request Headers:**
- `Authorization: Bearer <token>`

**Response:**
- **200 OK**: Questions retrieved
  ```json
  {
    "status": "success",
    "questions": [
      {
        "date": "timestamp",
        "questions": [...],
        "sourceDocuments": ["doc_id1", "doc_id2"]
      }
    ]
  }
  ```
- **401 Unauthorized**: Missing authorization header
- **500 Internal Server Error**: Error fetching questions

---

## Chat Endpoints (`/api/chat/*`)

### Chat with Assistant
**POST** `/api/chat/chat/<user_id>`

Send a message to the AI health assistant (streaming response).

**Request Headers:**
- `Authorization: Bearer <token>`
- `Content-Type: application/json`

**Request Body:**
```json
{
  "message": "What do my lab results mean?",
  "has_documents": true,
  "fileContext": {
    "documentIds": ["doc_id1"]
  }
}
```

**Response:**
- **200 OK**: Streaming response (Server-Sent Events)
  ```
  data: {"content": "Based on your lab results..."}
  data: {"content": "..."}
  data: {"done": true}
  ```
- **400 Bad Request**: No message provided
- **401 Unauthorized**: Invalid token
- **403 Forbidden**: User ID mismatch
- **500 Internal Server Error**: Error processing message

---

### Get Chat History
**GET** `/api/chat/chat-history/<user_id>`

Retrieve chat history for a user.

**Request Headers:**
- `Authorization: Bearer <token>`

**Response:**
- **200 OK**: Chat history retrieved
  ```json
  {
    "status": "success",
    "data": {
      "history": [
        {
          "id": "message_id",
          "userMessage": "What do my results mean?",
          "assistantResponse": "Based on your lab results...",
          "timestamp": "2024-01-15 10:30:00",
          "hasDocuments": true,
          "fileContext": {...},
          "chartData": {...}
        }
      ],
      "hasDocuments": true,
      "availableDocuments": [...]
    }
  }
  ```
- **401 Unauthorized**: Invalid token
- **403 Forbidden**: User ID mismatch
- **500 Internal Server Error**: Error fetching history

---

### Clear Chat History
**DELETE** `/api/chat/chat-clear/<user_id>`

Clear all chat history for a user.

**Request Headers:**
- `Authorization: Bearer <token>`

**Response:**
- **200 OK**: Chat history cleared
  ```json
  {
    "status": "success",
    "message": "Chat history cleared successfully. Deleted 50 messages."
  }
  ```
- **401 Unauthorized**: Invalid token
- **403 Forbidden**: User ID mismatch
- **500 Internal Server Error**: Error clearing history

---

### Get Chart Data
**GET** `/api/chat/chat/chart-data/<user_id>/<message_id>`

Retrieve chart data associated with a specific chat message.

**Request Headers:**
- `Authorization: Bearer <token>`

**Response:**
- **200 OK**: Chart data retrieved
  ```json
  {
    "status": "success",
    "data": {
      "labels": ["Glucose", "Cholesterol"],
      "values": [150, 200],
      "references": ["70-100", "<200"],
      "inRange": [false, false],
      "originalValues": [150, 200]
    }
  }
  ```
- **404 Not Found**: Message not found or no chart data available
- **500 Internal Server Error**: Error fetching chart data

---

## Guest Routes Endpoints (`/api/guest/*`)

### Initialize Guest
**GET/POST** `/api/guest/initialize`

Initialize or retrieve guest user profile based on fingerprint.

**Request Headers:**
- `X-Fingerprint: <fingerprint>` (required)

**Response:**
- **200 OK**: Guest initialized
  ```json
  {
    "status": "success",
    "guestId": "fingerprint",
    "creditsRemaining": 10,
    "messagesCount": 0
  }
  ```
- **400 Bad Request**: Valid fingerprint required
- **500 Internal Server Error**: Initialization error

---

### Use Credit
**POST** `/api/guest/use-credit`

Deduct one credit when a message is sent (guest).

**Request Headers:**
- `X-Fingerprint: <fingerprint>`
- `Content-Type: application/json`

**Request Body:**
```json
{
  "message": "Hello"
}
```

**Response:**
- **200 OK**: Credit used and message processed
- **400 Bad Request**: No message provided or invalid fingerprint
- **403 Forbidden**: No credits remaining
- **500 Internal Server Error**: Processing error

---

### Upload File (Guest)
**POST** `/api/guest/upload-file`

Upload and analyze a file for a guest user.

**Request Headers:**
- `X-Fingerprint: <fingerprint>`
- `Content-Type: multipart/form-data`

**Request Body:**
- `file`: File to upload (PDF, PNG, JPG, JPEG)
- `message`: (optional) Message to accompany file

**Response:**
- **200 OK**: File uploaded and processed
- **400 Bad Request**: No file uploaded or invalid file type
- **403 Forbidden**: No credits remaining
- **500 Internal Server Error**: Upload error

---

### Guest Chat
**POST** `/api/guest/chat`

Process a chat message for a guest user.

**Request Headers:**
- `X-Fingerprint: <fingerprint>`
- `Content-Type: application/json`

**Request Body:**
```json
{
  "message": "What do my lab results mean?"
}
```

**Response:**
- **200 OK**: Message processed
  ```json
  {
    "status": "success",
    "response": "Based on your lab results...",
    "chartData": {...},
    "creditsRemaining": 9
  }
  ```
- **400 Bad Request**: No message provided
- **403 Forbidden**: No credits remaining
- **500 Internal Server Error**: Processing error

---

### Get Guest Chat History
**GET** `/api/guest/chat-history`

Get chat history for a guest user.

**Request Headers:**
- `X-Fingerprint: <fingerprint>`

**Response:**
- **200 OK**: Chat history retrieved
  ```json
  {
    "status": "success",
    "data": {
      "history": [...],
      "creditsRemaining": 8,
      "hasDocuments": true
    }
  }
  ```
- **400 Bad Request**: Valid fingerprint required
- **500 Internal Server Error**: Error fetching history

---

### Clear Guest Chat History
**DELETE** `/api/guest/chat-clear`

Clear chat history for a guest user.

**Request Headers:**
- `X-Fingerprint: <fingerprint>`

**Response:**
- **200 OK**: Chat history cleared
- **400 Bad Request**: Valid fingerprint required
- **404 Not Found**: Guest not found
- **500 Internal Server Error**: Error clearing history

---

### Get Guest Documents
**GET** `/api/guest/documents`

Get documents for a guest user.

**Request Headers:**
- `X-Fingerprint: <fingerprint>`

**Response:**
- **200 OK**: Documents retrieved
  ```json
  {
    "status": "success",
    "data": {
      "documents": [...],
      "creditsRemaining": 8
    }
  }
  ```
- **400 Bad Request**: Valid fingerprint required
- **404 Not Found**: Guest not found
- **500 Internal Server Error**: Error fetching documents

---

### Get Guest Status
**GET** `/api/guest/status`

Get current credit status for guest user.

**Request Headers:**
- `X-Fingerprint: <fingerprint>`

**Response:**
- **200 OK**: Status retrieved
  ```json
  {
    "status": "success",
    "guestId": "fingerprint",
    "creditsRemaining": 8,
    "messagesCount": 2,
    "needsSignup": false,
    "hasDocuments": true,
    "fileUploadCreditCost": 2
  }
  ```
- **400 Bad Request**: Valid fingerprint required
- **500 Internal Server Error**: Error fetching status

---

### Reset Credits (Admin)
**POST** `/api/guest/reset-credits`

Admin endpoint to reset credits for testing.

**Request Headers:**
- `Content-Type: application/json`

**Request Body:**
```json
{
  "guestId": "fingerprint"
}
```

**Response:**
- **200 OK**: Credits reset
- **400 Bad Request**: No guest ID provided
- **404 Not Found**: Guest not found
- **500 Internal Server Error**: Error resetting credits

---

### Get Guest Latest Lab Data
**GET** `/api/guest/get-latest-lab-data`

Get the latest lab data for a guest user.

**Request Headers:**
- `X-Fingerprint: <fingerprint>`

**Response:**
- **200 OK**: Lab data retrieved (same format as authenticated user endpoint)
- **400 Bad Request**: Valid fingerprint required
- **404 Not Found**: Guest session not found
- **500 Internal Server Error**: Error fetching lab data

---

## Authentication

Most endpoints require Bearer token authentication in the `Authorization` header:
```
Authorization: Bearer <firebase_id_token>
```

**Exceptions:**
- `/api/auth/signup/initiate` - No authentication required
- `/api/auth/signup/verify` - No authentication required
- `/api/auth/signup/resend-verification` - No authentication required
- `/api/auth/login` - No authentication required
- `/api/auth/reset-password` - Authentication optional
- `/api/guest/*` - Uses fingerprint-based authentication via `X-Fingerprint` header

## Error Responses

All endpoints may return the following error responses:

- **400 Bad Request**: Invalid request parameters or missing required fields
- **401 Unauthorized**: Missing or invalid authentication token
- **403 Forbidden**: User does not have permission (e.g., user ID mismatch)
- **404 Not Found**: Resource not found
- **429 Too Many Requests**: Rate limit exceeded
- **500 Internal Server Error**: Server error

Error response format:
```json
{
  "status": "error",
  "message": "Error description",
  "details": "Additional error details"
}
```

## Rate Limiting

Currently, no rate limiting is implemented. Consider implementing rate limiting for production deployments.

## CORS

CORS is enabled for all origins (`*`). For production, consider restricting to specific domains.

---

## Notes

- All timestamps are in ISO 8601 format or Firebase Server Timestamp
- File uploads are limited to 5MB per file
- Supported file types: PDF, PNG, JPG, JPEG, DOC, DOCX
- Guest users have a limited number of credits (default: 10)
- File uploads consume more credits than regular messages
- Streaming responses use Server-Sent Events (SSE) format

