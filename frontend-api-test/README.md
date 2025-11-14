# Wellness Frontend Application

Frontend web application for the Wellness Health Assistant platform, providing an intuitive interface for document processing, health analytics, and AI-powered insights.

## Core Features

- **User Authentication**
  - Secure login and registration
  - Email verification
  - Password reset functionality
  - Session management

- **Document Management**
  - Upload medical documents (PDF, PNG, JPG, JPEG)
  - View uploaded documents and analysis results
  - Track document history

- **Health Analytics**
  - View and interpret lab results
  - Track health metrics over time
  - Visualize health data with interactive charts
  - Receive personalized wellness recommendations

- **AI-Powered Chat**
  - Interact with an AI health assistant
  - Ask questions about your health data
  - Get personalized health advice
  - View and manage chat history

- **Healthcare Provider Questions**
  - Generate personalized questions for healthcare providers
  - Prioritize questions based on health data
  - Save and manage questions for appointments


## Setup Guide

### Prerequisites

1. **Python**
   - Download Python 3.12 from [python.org](https://www.python.org/downloads/)
   - Check "Add Python to PATH" during installation

2. **Git**
   - Download from [git-scm.com](https://git-scm.com/download/win)
   - Install with default options

3. **Backend Service**
   - The Wellness Backend API should be running
   - Default URL: http://localhost:8080

### Project Setup

1. **Clone Repository**
   ```bash
   git clone git@github.com:kai-ventures-dev/Wellness-frontend.git
   cd Wellness-frontend
   ```

2. **Create Virtual Environment**
   ```bash
   python -m venv venv
   venv\Scripts\activate
   ```

3. **Install Dependencies**
   ```bash
   pip install -r requirements.txt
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
     API_BASE_URL=http://localhost:8080
     ```
   
   **Note:** The `API_BASE_URL` environment variable allows you to connect to different backend deployments:
   - Local development: `http://localhost:8080` (default)
   - Google Cloud Run: Your Cloud Run service URL (e.g., `https://your-service.run.app`)
   - Other deployments: Set to your backend API URL

## Running the Frontend

1. **Start Streamlit Server**
   ```bash
   streamlit run Home.py
   ```

2. **Server Information**
   - Default URL: http://localhost:8501
   - The application will open automatically in your default web browser

## Frontend Architecture

### Core Components

- **Streamlit Application**
  - Main web application framework
  - Interactive UI components
  - Page-based navigation

- **Firebase Integration**
  - Authentication services via Pyrebase
  - Firestore database for user data
  - Session management

- **Backend API Integration**
  - RESTful API calls to the backend service
  - File upload handling
  - Data retrieval and processing

- **Data Visualization**
  - Interactive charts with Plotly
  - Health data visualization
  - Trend analysis

## Application Structure

### Pages

1. **Home (Home.py)**
   - Authentication (Login/Signup)
   - Welcome dashboard
   - Document upload
   - Session management

2. **Analytics (1_Analytics.py)**
   - Lab result visualization
   - Health metrics tracking
   - Wellness recommendations
   - Data interpretation

3. **Health Tracking (2_Health_Tracking.py)**
   - Track health metrics over time
   - Set health goals
   - Monitor progress
   - Receive personalized insights

4. **Questions (3_Questions.py)**
   - Generate questions for healthcare providers
   - Prioritize questions based on health data
   - Save and manage questions for appointments

5. **Chat (4_Chat.py)**
   - Interact with AI health assistant
   - Ask health-related questions
   - Get personalized advice
   - View and manage chat history

## User Workflows

1. **Authentication Flow**
   - User registers with email and password
   - Email verification is sent
   - User verifies email and logs in
   - Session is maintained with expiry

2. **Document Upload Flow**
   - User uploads medical documents
   - Documents are sent to backend for processing
   - Results are displayed with analysis
   - User can view document history

3. **Health Analytics Flow**
   - User views lab results and analysis
   - Abnormal values are highlighted
   - Wellness recommendations are provided
   - User can track metrics over time

4. **Chat Interaction Flow**
   - User sends message to AI assistant
   - Message is processed by backend
   - Response is streamed back to user
   - Chat history is maintained

## Development

### Project Structure
```
Wellness-frontend/
├── Home.py                  # Main application entry point
├── pages/                   # Streamlit pages
│   ├── 1_Analytics.py       # Health data analytics
│   ├── 2_Health_Tracking.py # Health metrics tracking
│   ├── 3_Questions.py       # Healthcare provider questions
│   ├── 4_Chat.py            # AI health assistant chat
│   └── 5_Account.py         # User account management
├── WELLNES-LOGO.png         # Application logo
├── requirements.txt         # Python dependencies
└── .env                     # Environment variables
```
