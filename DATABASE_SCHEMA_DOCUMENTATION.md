# Wellness Application - Database Schema Documentation

## Overview
This document provides a comprehensive overview of the Firestore database schema used in the Wellness application. The application supports both guest users (temporary access) and registered users (full access) with health tracking, document analysis, and AI-powered insights.

## Database Architecture

### Collections Overview
- **`users`** - Registered user profiles and data
- **`guestUsers`** - Temporary guest user profiles
- **`common_lab_results`** - Reference data for lab result interpretation
- **`dataMigrations`** - Migration tracking for guest-to-user data transfer

---

## Main Collections

### 1. `users` Collection
**Purpose:** Stores registered user profiles and serves as the root for user-specific subcollections.

**Document ID:** Firebase UID (`localId`)

#### User Profile Schema
```json
{
  "firstName": "string",           // User's first name
  "lastName": "string",            // User's last name
  "email": "string",               // User's email address
  "createdAt": "timestamp",        // Account creation timestamp
  "lastLogin": "timestamp",        // Last login timestamp
  "emailVerified": "boolean",      // Email verification status
  "photoURL": "string (optional)", // Profile photo URL (social login)
  "displayName": "string (optional)", // Display name (social login)
  "provider": "string (optional)", // Authentication provider
  "socialLogin": "boolean (optional)", // Social login flag
  "pendingGuestFingerprint": "string (optional)" // For guest data migration
}
```

#### User Subcollections
- **`documents`** - Medical documents and files
- **`chatHistory`** - AI conversation history
- **`health_actions`** - Health tracking data
- **`labResults`** - Laboratory test results
- **`generatedQuestions`** - AI-generated health questions

---

### 2. `guestUsers` Collection
**Purpose:** Manages temporary guest users with limited access and credit system.

**Document ID:** Guest fingerprint (unique browser/device identifier)

#### Guest Profile Schema
```json
{
  "verificationData": "object",           // Browser fingerprint data
  "lastVerified": "timestamp",            // Last verification timestamp
  "creditsRemaining": "number",           // Available credits (default: 8)
  "messagesCount": "number",              // Total messages sent
  "lastActive": "timestamp",              // Last activity timestamp
  "firstSeen": "timestamp",               // First visit timestamp
  "conversationHistory": "array",         // Chat history array
  "lastMessageTime": "timestamp (optional)", // Last message timestamp
  "creditsReset": "string (optional)"     // Credits reset timestamp
}
```

#### Guest Credit System
- **Default Credits:** 8 per guest session
- **File Upload Cost:** 5 credits per upload
- **Credit Expiry:** 7 days
- **Reset Mechanism:** Automatic reset after expiry

#### Guest Subcollections
- **`documents`** - Guest's uploaded documents

---

### 3. `common_lab_results` Collection
**Purpose:** Reference database for laboratory test interpretation.

**Document ID:** LOINC number (standard medical coding)

#### Lab Reference Schema
```json
{
  "LOINC_NUM": "string",              // LOINC code
  "LONG_COMMON_NAME": "string",       // Full test name
  "Basic_Explanation": "string",      // Patient-friendly explanation
  "Technical_Explanation": "string"   // Technical medical explanation
}
```

---

### 4. `dataMigrations` Collection
**Purpose:** Tracks guest-to-user data migration processes.

**Document ID:** Auto-generated

#### Migration Record Schema
```json
{
  "user_id": "string",                // Target user ID
  "guest_fingerprint": "string",      // Source guest fingerprint
  "migration_date": "timestamp",      // Migration completion timestamp
  "status": "string",                 // Migration status
  "conversation_entries": "number",   // Number of conversations migrated
  "documents": "number"               // Number of documents migrated
}
```

---

## Subcollection Schemas

### `users/{userId}/documents`
**Purpose:** Stores metadata for user-uploaded medical documents.

```json
{
  "filename": "string",               // Original filename
  "savedAs": "string",                // Unique stored filename
  "uploadDate": "timestamp",          // Upload timestamp
  "extractedText": "string",          // OCR extracted text
  "status": "string",                 // Processing status (processing/processed)
  "storageUrl": "string"              // Firebase Storage URL
}
```

### `users/{userId}/chatHistory`
**Purpose:** Stores AI conversation history for registered users.

```json
{
  "userMessage": "string",            // User's message
  "botResponse": "string",            // AI response
  "timestamp": "timestamp",           // Message timestamp
  "fileUpload": {                     // Optional file context
    "filename": "string",
    "documentId": "string",
    "storageUrl": "string"
  }
}
```

### `users/{userId}/health_actions`
**Purpose:** Comprehensive health tracking data.

#### Base Schema
```json
{
  "timestamp": "timestamp",           // Action timestamp
  "action_type": "string",            // Type of health action
  "value": "string/number",           // Action value
  "unit": "string",                   // Measurement unit
  "notes": "string",                  // Additional notes
  "mood": "string (optional)"         // Mood indicator
}
```

#### Action-Specific Fields

**Physical Activity Actions:**
```json
{
  "duration": "number",               // Duration in minutes
  "intensity": "string",              // Low/Medium/High
  "activity_type": "string",          // Specific activity type
  "pain_level": "number (optional)"   // Pain level (1-10)
}
```

**Daily Steps:**
```json
{
  "steps": "number"                   // Step count
}
```

**Sleep Tracking:**
```json
{
  "sleep_hours": "number",            // Hours slept
  "sleep_quality": "string"           // Quality rating
}
```

**Nutrition/Hydration:**
```json
{
  "quantity": "number",               // Amount consumed
  "unit": "string",                   // Measurement unit
  "category": "string"                // Food/drink category
}
```

### `users/{userId}/labResults`
**Purpose:** Stores analyzed laboratory test results.

```json
{
  "uploadDate": "timestamp",          // Upload/analysis timestamp
  "testResults": [                    // Array of test results
    {
      "name": "string",               // Test name
      "value": "string",              // Test value
      "range": "string",              // Reference range
      "status": "string",             // Normal/High/Low
      "loinc": "string"               // LOINC code
    }
  ],
  "summary": "string",                // AI-generated summary
  "documentId": "string (optional)"   // Source document reference
}
```

### `users/{userId}/generatedQuestions`
**Purpose:** Stores AI-generated health questions for users.

```json
{
  "questions": "array of strings",    // Generated questions
  "generatedAt": "timestamp",         // Generation timestamp
  "context": "string"                 // Context for generation
}
```

### `guestUsers/{fingerprint}/documents`
**Purpose:** Stores metadata for guest-uploaded documents.

```json
{
  "filename": "string",               // Original filename
  "savedAs": "string",                // Unique stored filename
  "uploadDate": "timestamp",          // Upload timestamp
  "extractedText": "string",          // OCR extracted text
  "storageUrl": "string",             // Firebase Storage URL
  "status": "string"                  // Processing status
}
```

---

## File Storage Structure

### Firebase Storage Paths
- **User Files:** `uploads/{userId}/{uniqueFilename}`
- **Guest Files:** `guest_uploads/{fingerprint}/{uniqueFilename}`

### File Processing Flow
1. File uploaded to temporary storage
2. OCR processing extracts text
3. Medical data validation
4. Upload to Firebase Storage
5. Metadata saved to Firestore
6. AI analysis performed

---

## Data Migration Process

### Guest-to-User Migration
1. **Trigger:** User registration with guest fingerprint
2. **Process:**
   - Copy conversation history to `users/{userId}/chatHistory`
   - Copy documents to `users/{userId}/documents`
   - Update file storage paths
   - Create migration record
   - Delete guest data (optional)

### Migration Safety
- Atomic operations where possible
- Rollback capability
- Detailed logging
- User notification system

---

## Security Considerations

### Access Control
- **User Data:** Protected by Firebase Authentication
- **Guest Data:** Fingerprint-based identification
- **API Endpoints:** Bearer token authentication

### Data Privacy
- **PII Protection:** Minimal personal data storage
- **Medical Data:** Encrypted in transit and at rest
- **Guest Anonymity:** No personal identifiers required

### Data Retention
- **Guest Data:** 7-day expiry with automatic cleanup
- **User Data:** Persistent with user control
- **Migration Records:** Permanent audit trail

---

## API Endpoints Reference

### Authentication
- `POST /auth/signup/initiate` - User registration
- `POST /auth/login` - User login
- `POST /auth/social-login` - Social authentication
- `POST /auth/migrate-guest-data` - Guest data migration

### File Management
- `POST /upload` - File upload (users)
- `POST /guest/upload` - File upload (guests)
- `GET /documents/{userId}` - List user documents
- `DELETE /documents/{userId}/{docId}` - Delete document

### Health Tracking
- `POST /health/track-action/{userId}` - Track health action
- `GET /health/actions/{userId}` - Get health actions
- `GET /health/impact-analysis/{userId}` - Get impact analysis

### Chat & AI
- `POST /chat/{userId}` - Send message (users)
- `POST /guest/chat` - Send message (guests)
- `GET /chat/history/{userId}` - Get chat history
- `POST /questions/generate/{userId}` - Generate health questions

---

## Database Indexes

### Recommended Indexes
```javascript
// Users collection
users: {
  email: "ascending",
  createdAt: "descending",
  lastLogin: "descending"
}

// Health actions
users/{userId}/health_actions: {
  timestamp: "descending",
  action_type: "ascending"
}

// Chat history
users/{userId}/chatHistory: {
  timestamp: "descending"
}

// Documents
users/{userId}/documents: {
  uploadDate: "descending"
}
```

---

## Monitoring & Analytics

### Key Metrics
- **User Engagement:** Active users, session duration
- **Health Tracking:** Actions logged, trends
- **File Processing:** Upload success rate, processing time
- **AI Performance:** Response quality, user satisfaction

### Error Tracking
- **Authentication Failures:** Login attempts, token issues
- **File Processing:** OCR failures, storage errors
- **API Errors:** Rate limiting, validation failures

---

## Backup & Recovery

### Backup Strategy
- **Daily Backups:** Full database snapshots
- **Incremental Backups:** Hourly changes
- **Cross-Region Replication:** Disaster recovery

### Recovery Procedures
- **Point-in-Time Recovery:** 30-day retention
- **Data Export:** User data portability
- **Migration Rollback:** Guest data restoration

---

## Development Guidelines

### Schema Evolution
- **Backward Compatibility:** Maintain existing field structures
- **New Fields:** Add as optional initially
- **Deprecation:** Gradual phase-out with migration scripts

### Performance Optimization
- **Query Efficiency:** Use composite indexes
- **Data Denormalization:** Balance consistency vs. performance
- **Caching Strategy:** Redis for frequently accessed data

### Testing
- **Unit Tests:** Individual collection operations
- **Integration Tests:** Cross-collection workflows
- **Load Testing:** High-volume scenarios

---

*Last Updated: [Current Date]*
*Version: 1.0*
*Maintained by: Development Team*
