# Document Processing API

Backend service for processing and storing documents with OCR capabilities.

## Core Features
- Upload multiple documents (PDF, Images, DOC, DOCX, TXT)
- Extract text using OCR
- Store files in Firebase Storage
- Organize files by user ID
- Simple test interface included

## File Organization
- Files are stored in Firebase with path: `uploads/{user_id}/{filename}`
- Each file gets a unique name with timestamp
- Optional user ID can be provided, else auto-generated

## API Endpoints

`POST /api/upload`
- Upload one or more files
- Query param: `user_id` (optional)
- Returns file details and extracted text

`GET /api/files`
- List all stored files
- Query param: `user_id` (optional) to filter by user

## Test Interface
Access `http://localhost:8000` to use the built-in test interface for uploading files. 