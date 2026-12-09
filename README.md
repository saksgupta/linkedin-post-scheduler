# LinkedIn Post Scheduler

## 1. Project Overview

LinkedIn Post Scheduler is a web application that allows users to connect their LinkedIn account, create posts manually and publish them immediately or at a scheduled date and time.

The application stores scheduled posts in a SQLite database. A background scheduler checks for pending posts and automatically publishes them using the LinkedIn API.

The project also handles authentication, secure token storage, media uploads, retry mechanisms, duplicate-post prevention and publishing status.

This application uses normal software automation and does not require any AI model or LLM.

## 2. Project Features

- Connect a LinkedIn account using OAuth 2.0.
- Create LinkedIn posts manually.
- Add text, hashtags, links and emojis.
- Upload and preview supported media.
- Publish posts immediately.
- Schedule posts for a future date and time.
- Edit or cancel pending posts.
- Automatically publish scheduled posts.
- Store post history in a database.
- Retry eligible temporary API failures.
- Prevent duplicate post processing.
- Encrypt LinkedIn access tokens.
- Track post status and errors.

## 3. Technology Stack

| Technology | Purpose |
|---|---|
| Python | Backend programming language |
| FastAPI | Backend framework and REST APIs |
| HTML | Frontend structure |
| CSS | Frontend styling |
| JavaScript | Frontend functionality |
| SQLite | Database |
| APScheduler 3.x | Background job scheduling |
| Uvicorn | Application server |
| LinkedIn OAuth 2.0 | User authorization |
| LinkedIn REST API | Publishing posts and media |
| Cryptography / Fernet | Access token encryption |
| Git and GitHub | Version control |

## 4. Project Structure

The following are the main files and components used in the project.

    linkedin-post-scheduler/
    |
    |-- main.py
    |-- database.py
    |-- linkedin_auth.py
    |-- linkedin_api.py
    |-- linkedin_media.py
    |-- scheduler.py
    |-- security.py
    |-- sessions.py
    |-- posts.py
    |-- manage_posts.py
    |-- uploads.py
    |
    |-- uploads/
    |-- tests/
    |
    |-- requirements.txt
    |-- .env
    |-- .env.example
    |-- .gitignore
    |-- scheduler.db
    |-- README.md

The above is a logical representation of the main project components. Refer to the repository for their exact directory locations.

## 5. Explanation of Each File

| File | Responsibility |
|---|---|
| main.py | Main entry point. Starts the FastAPI application and background scheduler. |
| database.py | Connects to SQLite and manages database operations. |
| linkedin_auth.py | Handles LinkedIn login, OAuth authorization and access token retrieval. |
| linkedin_api.py | Sends publishing requests to the LinkedIn API. |
| linkedin_media.py | Handles image and video uploads to LinkedIn. |
| scheduler.py | Checks scheduled posts and handles publishing and retries. |
| security.py | Encrypts and decrypts LinkedIn access tokens. |
| sessions.py | Manages browser sessions and account access. |
| posts.py | Handles post creation and scheduling requests. |
| manage_posts.py | Handles post management operations such as editing, cancellation and retrying. |
| uploads.py | Validates and manages uploaded attachments. |
| requirements.txt | Contains required Python packages. |
| .env | Stores private application credentials. |
| .env.example | Provides an example of the required environment variables. |
| scheduler.db | SQLite database file created by the application. |
| uploads/ | Stores uploaded media files. |
| tests/ | Contains automated application tests. |

## 6. System Architecture

    User
      |
      v
    Frontend (HTML, CSS, JavaScript)
      |
      v
    FastAPI Backend
      |
      +------> LinkedIn OAuth
      |
      +------> SQLite Database
      |              |
      |              v
      |       Background Scheduler
      |              |
      |              v
      +------> LinkedIn REST API
                     |
                     v
              LinkedIn Profile

The frontend collects user input. FastAPI handles requests and stores the required information in SQLite.

The background scheduler checks the database for scheduled posts and sends publishing requests to LinkedIn when they become due.

After publishing, the application updates the post status in the database.

## 7. Installation and Setup

### Prerequisites

- Python 3.11 or newer
- SQLite 3.35 or newer
- Git
- VS Code
- LinkedIn account
- LinkedIn Developer Application

### Step 1: Clone the repository

    git clone YOUR_GITHUB_REPOSITORY_URL

    cd linkedin-post-scheduler

### Step 2: Create a virtual environment

Open PowerShell in the project directory.

    python -m venv venv

### Step 3: Install dependencies

    .\venv\Scripts\python.exe -m pip install -r requirements.txt

### Step 4: Create the environment file

Copy the .env.example file and rename the copy to .env.

    Copy-Item .env.example .env

Do not overwrite an existing environment file.

### Step 5: Configure LinkedIn credentials

Open the LinkedIn Developer Portal:

https://www.linkedin.com/developers/apps

Create a LinkedIn application or select an existing application.

Under the Products section, enable:

- Sign In with LinkedIn using OpenID Connect
- Share on LinkedIn

Under the Auth section:

- Copy the Client ID.
- Copy the Client Secret.
- Register the redirect URL configured in the environment file.

The local callback URL is:

    http://127.0.0.1:8000/auth/linkedin/callback

The callback URL must match the configured redirect URL exactly.

### Step 6: Configure token encryption

Generate an encryption key if one does not already exist.

    .\venv\Scripts\python.exe -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"

Copy the generated key into TOKEN_ENCRYPTION_KEY in the .env file.

Do not replace an existing encryption key unnecessarily because previously encrypted tokens may become inaccessible.

### Step 7: Run the application

    .\venv\Scripts\python.exe -m uvicorn main:app --reload

### Step 8: Open the application

Dashboard:

http://127.0.0.1:8000/dashboard

Swagger API documentation:

http://127.0.0.1:8000/docs

The SQLite database is automatically created or upgraded when the application starts.

## 8. How the Application Works

### Step 1: LinkedIn Authentication

The user clicks Connect LinkedIn.

The application redirects the user to LinkedIn's authorization page.

After the user grants permission, LinkedIn returns an authorization code to the application.

The backend exchanges the authorization code for an access token.

The access token is encrypted and stored in the database.

### Step 2: Create a Post

The user manually enters the post content.

The user can optionally attach supported media files and select a publishing date and time.

### Step 3: Store the Post

The backend validates the request and stores the post in SQLite.

The selected scheduling time is stored in UTC.

The post receives a scheduled status when submitted for future publishing.

### Step 4: Background Scheduling

APScheduler runs a background job every 10 seconds.

The worker checks whether any scheduled posts are ready to be published.

If a post is due, its status is conditionally changed from scheduled to processing.

### Step 5: Publish to LinkedIn

The backend retrieves and decrypts the user's access token.

If media is attached, the application uploads the media to LinkedIn first.

The application then sends a publishing request to the LinkedIn Posts API.

### Step 6: Update Post Status

If LinkedIn confirms successful publishing, the post status becomes published.

The LinkedIn post ID is stored when available.

If publishing fails, the application determines whether the error is eligible for a retry or requires manual attention.

## 9. Database Schema

The application uses SQLite, which stores data locally in scheduler.db.

There are four main database tables.

### linkedin_accounts

Stores connected LinkedIn account information.

| Stored information | Purpose |
|---|---|
| Local account ID | Identifies the account in the application |
| LinkedIn member ID | Identifies the LinkedIn user |
| Encrypted access token | Authorizes LinkedIn API requests |
| Token expiration | Tracks token validity |

### sessions

Stores browser session information.

| Stored information | Purpose |
|---|---|
| Hashed session token | Identifies an authenticated browser session |
| Account ID | Associates the session with an account |
| Expiration | Determines session validity |

### posts

Stores post content, scheduling details and publishing history.

| Stored information | Purpose |
|---|---|
| Account ID | Identifies the post owner |
| Post content | Stores manually entered text |
| Post type and details | Stores post configuration |
| Scheduled time | Determines when to publish |
| Status | Tracks publishing progress |
| Unique request ID | Prevents duplicate submissions |
| Retry count | Tracks retry attempts |
| Next retry time | Determines when to retry |
| Error information | Stores publishing failures |
| LinkedIn post ID | Identifies the published post |
| Manual verification flag | Identifies uncertain publishing outcomes |

### attachments

Stores information about uploaded media.

| Stored information | Purpose |
|---|---|
| Parent post ID | Associates media with a post |
| Original filename | Stores the uploaded filename |
| Storage path | Locates the saved file |
| MIME type | Identifies the file format |
| File size | Stores the attachment size |
| LinkedIn asset URN | Identifies uploaded LinkedIn media |

### Database Relationships

    linkedin_accounts
          |
          | One-to-Many
          |
          +------ sessions
          |
          +------ posts
                    |
                    | One-to-Many
                    |
                attachments

One LinkedIn account can have multiple sessions and posts.

One post can have associated attachments.

## 10. Post Status Management

| Status | Description |
|---|---|
| Scheduled | Waiting for the scheduled publishing time |
| Processing | Currently being handled by the background worker |
| Published | Successfully published on LinkedIn |
| Failed | Publishing failed or requires attention |

The application also supports draft creation and cancellation operations.

## 11. Retry Mechanism

Temporary API failures can occur because of rate limits, network problems or temporary media preparation failures.

The application supports up to three eligible retries after the initial attempt.

| Attempt | Minimum waiting time |
|---|---|
| Initial attempt | Scheduled publishing time |
| Retry 1 | 30 seconds |
| Retry 2 | 60 seconds |
| Retry 3 | 120 seconds |

The waiting time increases after each eligible failure. This approach is called exponential backoff.

If LinkedIn returns a valid Retry-After value requiring a longer wait, the application respects that delay.

Expired tokens and permission errors require attention rather than repeated automatic retries.

If the final publishing request has an uncertain outcome, the application flags it for manual verification instead of blindly retrying.

## 12. Duplicate-Post Prevention

Duplicate posts can occur when the same request is submitted multiple times or multiple workers attempt to process the same post.

The application uses the following mechanisms:

1. A unique request ID prevents duplicate submissions.
2. A conditional database update changes the post status from scheduled to processing.
3. Only a worker that successfully claims the post proceeds with publishing.
4. Uncertain publishing outcomes are flagged for manual verification.

These mechanisms reduce duplicate publishing risks.

However, local database protection alone cannot guarantee exactly-once delivery when LinkedIn accepts a request but the response is lost.

## 13. Security

The application uses the following security mechanisms:

- LinkedIn OAuth 2.0 authorization.
- Random OAuth state validation.
- Fernet encryption for access tokens.
- Hashed browser session tokens.
- Account-specific access to posts and attachments.
- Environment variables for private credentials.
- Private storage for uploaded files.
- Request and input validation.

Sensitive files such as .env, scheduler.db and uploads/ should not be committed to GitHub.

## 14. Application API Endpoints

### Authentication APIs

| Method | Endpoint | Purpose |
|---|---|---|
| GET | /auth/linkedin/login | Start LinkedIn authorization |
| GET | /auth/linkedin/callback | Handle OAuth callback |
| GET | /auth/linkedin/accounts | Retrieve connected account |
| POST | /auth/linkedin/logout | End browser session |

### Post APIs

| Method | Endpoint | Purpose |
|---|---|---|
| GET | /posts | Retrieve posts |
| POST | /posts | Schedule a text post |
| POST | /posts/drafts | Create a draft |
| PATCH | /posts/{id} | Edit or submit a pending post |
| POST | /posts/{id}/cancel | Cancel a pending post |
| POST | /posts/{id}/retry | Retry an eligible failed post |
| DELETE | /posts/{id} | Delete a draft |

### Attachment APIs

| Method | Endpoint | Purpose |
|---|---|---|
| POST | /posts/{id}/attachments | Upload an attachment |
| GET | /attachments/{id} | Retrieve an attachment |
| GET | /attachments/{id}/preview | Preview supported content |
| DELETE | /attachments/{id} | Remove a draft attachment |

All API endpoints can be explored using FastAPI Swagger documentation at /docs.

## 15. LinkedIn API Integration

The application communicates with LinkedIn for authorization, profile information, media uploads and post publishing.

| LinkedIn API | Purpose |
|---|---|
| /oauth/v2/authorization | Request user authorization |
| /oauth/v2/accessToken | Exchange authorization code for access token |
| /v2/userinfo | Retrieve LinkedIn member information |
| /rest/images | Initialize image uploads |
| /rest/videos | Initialize and finalize video uploads |
| /rest/posts | Publish LinkedIn posts |

The application uses the following OAuth permissions:

- openid
- profile
- w_member_social

Media operations depend on the permissions available to the LinkedIn Developer Application.

## 16. Error Handling and Logging

The application handles errors such as:

- Invalid input.
- Expired access tokens.
- Missing API permissions.
- API rate limits.
- Network failures.
- Media upload failures.
- Duplicate requests.
- Uncertain publishing responses.

Publishing errors and retry information are stored with the post record.

Invalid input returns HTTP 422, while conflicting requests or invalid post operations return HTTP 409.

## 17. Testing

Run automated tests using:

    .\venv\Scripts\python.exe -m unittest discover -s tests -v

The automated tests use temporary databases and test doubles for remote API requests.

### Manual Testing Checklist

- [ ] Connect LinkedIn successfully.
- [ ] Verify account information.
- [ ] Create a text post.
- [ ] Publish a post immediately.
- [ ] Schedule a future post.
- [ ] Verify the actual post on LinkedIn.
- [ ] Upload and publish an image.
- [ ] Upload and publish a video.
- [ ] Edit a pending post.
- [ ] Cancel a pending post.
- [ ] Verify retry handling.
- [ ] Verify duplicate-post prevention.
- [ ] Restart the server and verify scheduled posts remain stored.
- [ ] Verify publishing status and error information.

## 18. Current Limitations

- The backend and background scheduler must be running for scheduled publishing.
- LinkedIn API operations depend on granted permissions.
- Expired tokens may require the user to reconnect.
- Scheduled publishing is checked at 10-second intervals.
- The current application uses local SQLite history rather than retrieving the complete LinkedIn post history.
- An interrupted publishing operation may require manual verification.
- Signing out ends the browser session. Full account disconnection and saved-token removal require separate implementation.

## 19. Future Improvements

- Full LinkedIn account disconnection.
- Improved profile display.
- Simplified post editor.
- Cloud deployment.
- PostgreSQL database integration for larger-scale usage.
- Improved application monitoring.

## 20. Official Documentation

- Python: https://docs.python.org/3/
- FastAPI: https://fastapi.tiangolo.com/
- SQLite: https://www.sqlite.org/docs.html
- APScheduler: https://apscheduler.readthedocs.io/en/3.x/
- LinkedIn OAuth: https://learn.microsoft.com/en-us/linkedin/shared/authentication/authorization-code-flow
- LinkedIn Posts API: https://learn.microsoft.com/en-us/linkedin/marketing/community-management/shares/posts-api
- LinkedIn Images API: https://learn.microsoft.com/en-us/linkedin/marketing/community-management/shares/images-api
- LinkedIn Videos API: https://learn.microsoft.com/en-us/linkedin/marketing/community-management/shares/videos-api

## 21. Project Links

GitHub Repository: Add repository URL here.

Live Demo: Add deployment URL if available.

## Author

Sakshi Gupta

LinkedIn Post Scheduler — AI/LLM Engineer Technical Assessment.