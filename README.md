# LinkedIn Post Scheduler

LinkedIn Post Scheduler is a FastAPI application for writing, reviewing, scheduling, publishing, and managing LinkedIn posts. It provides a browser dashboard, LinkedIn OAuth 2.0 authentication, SQLite-backed post storage, media attachments, an optional Gemini AI writing assistant, and a background scheduler.

The application can publish text, image, video, and document posts, as well as event, celebration, and job announcements.

## Features

- Connect and sign out of LinkedIn accounts through OAuth 2.0
- Create drafts and reuse them across edits
- Write text posts, media posts, documents, events, celebrations, and job announcements
- Upload JPG, PNG, MP4, PDF, DOCX, or PPTX attachments up to 25 MB each
- Preview DOCX and PPTX document text
- Publish immediately or schedule a post for a future date and time
- Edit drafts and scheduled posts
- Cancel scheduled posts and delete drafts
- Retry confirmed failed posts
- Automatically run scheduled posts every 10 seconds
- Use APScheduler for background processing
- Encrypt LinkedIn access tokens with Fernet
- Store browser sessions in hashed, seven-day SQLite sessions
- Prevent duplicate submissions and conflicting workers
- Retry eligible temporary failures with increasing delays
- Flag uncertain publishing outcomes for manual verification
- Generate posts, rewrites, tones, hashtags, weekly ideas, and content calendars with Gemini

## Technology Stack

| Technology | Purpose |
|---|---|
| Python 3.11+ | Backend programming language |
| FastAPI | REST API framework |
| Uvicorn | ASGI application server |
| SQLite | Local application database |
| APScheduler 3.11 | Background scheduling |
| LinkedIn OAuth 2.0 | Account connection |
| LinkedIn REST API | Post and media publishing |
| Google Gemini API | Optional AI writing assistance |
| `google-genai` | Gemini API client |
| Cryptography / Fernet | Access-token encryption |
| HTML, CSS, and JavaScript | Browser dashboard |

## Project Structure

```text
linkedin-post-scheduler/
|-- main.py                 # FastAPI application and lifespan
|-- ai_writing.py           # Gemini writing assistant API
|-- database.py             # SQLite schema and database operations
|-- linkedin_auth.py        # LinkedIn OAuth flow
|-- linkedin_api.py         # LinkedIn post publishing
|-- linkedin_media.py       # LinkedIn image, video, and document uploads
|-- manage_posts.py         # Drafts, editing, cancellation, retry, and deletion
|-- posts.py                # Post listing and scheduling
|-- scheduler.py            # Due-post processing and retries
|-- security.py             # Fernet token encryption
|-- sessions.py             # Browser-session and write-request checks
|-- uploads.py              # Attachment validation and storage
|-- test_gemini.py          # Manual Gemini API test
|-- frontend/
|   |-- index.html
|   `-- assets/
|       |-- dashboard.js
|       `-- styles.css
|-- tests/
|   |-- test_scheduler.py
|   `-- test_upgrade.py
|-- uploads/                # Local uploaded-file storage
|-- scheduler.db            # SQLite database
|-- requirements.txt
|-- .env.example
|-- .env
`-- README.md
```

## Installation

### Prerequisites

- Python 3.11 or newer
- Git
- A LinkedIn account
- A LinkedIn Developer application
- Internet access for LinkedIn and optional Gemini API requests

### 1. Clone the repository

```powershell
git clone https://github.com/saksgupta/linkedin-post-scheduler.git
cd linkedin-post-scheduler
```

### 2. Create and activate a virtual environment

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
```

If PowerShell blocks activation, use Command Prompt instead:

```cmd
venv\Scripts\activate.bat
```

### 3. Install dependencies

```powershell
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

### 4. Create `.env`

```powershell
Copy-Item .env.example .env
```

Do not commit `.env`, `scheduler.db`, or uploaded files.

### 5. Configure LinkedIn

Create or select an application at the [LinkedIn Developer Portal](https://www.linkedin.com/developers/apps).

Configure these products and permissions:

- Sign In with LinkedIn using OpenID Connect
- Share on LinkedIn
- OAuth scopes: `openid`, `profile`, `w_member_social`

Register this local callback in the LinkedIn application:

```text
http://127.0.0.1:8000/auth/linkedin/callback
```

Set the matching values in `.env`:

```dotenv
LINKEDIN_CLIENT_ID=your_client_id
LINKEDIN_CLIENT_SECRET=your_client_secret
LINKEDIN_REDIRECT_URI=http://127.0.0.1:8000/auth/linkedin/callback
```

The callback path, hostname, scheme, and redirect URI must match the application's validation rules.

### 6. Configure token encryption

Generate a Fernet key:

```powershell
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Add the generated key to `.env`:

```dotenv
TOKEN_ENCRYPTION_KEY=generated_fernet_key
```

Do not replace an existing key because it cannot decrypt previously encrypted LinkedIn tokens.

### 7. Configure Gemini AI writing

Gemini is optional. To enable it, add a Gemini API key:

```dotenv
GEMINI_API_KEY=your_gemini_api_key
GEMINI_MODEL=gemini-3.8-flash
```

The application also accepts `Google_Gemini_api_key` as a fallback environment variable. When `GEMINI_MODEL` is omitted, it uses `gemini-3.8-flash`.

You can verify the client independently with:

```powershell
python test_gemini.py
```

### 8. Run the application

```powershell
python -m uvicorn main:app --reload
```

Open:

- Dashboard: http://127.0.0.1:8000/dashboard
- API documentation: http://127.0.0.1:8000/docs
- Health check: http://127.0.0.1:8000/

The database and required tables are initialized automatically during startup.

## Using the Dashboard

1. Open the dashboard and click **Connect LinkedIn**.
2. Complete LinkedIn authorization.
3. Choose a post type:
   - Text
   - Media
   - Document
   - Event announcement
   - Celebration
   - Job announcement
4. Enter the content and, where applicable, event or announcement details.
5. Add attachments while the post is a draft.
6. Save the post as a draft, schedule it for later, or publish it now.
7. Use the manage table to edit, cancel, retry, or delete supported posts.

Scheduling requires an ISO-style browser date and time with a timezone. Scheduled times are stored in UTC.

## AI Writing Assistant

The **AI writing assistant** is available inside **Create post** after LinkedIn is connected.

Supported actions:

| Action | Input | Output |
|---|---|---|
| Generate a post | Topic or theme | One ready-to-edit LinkedIn post |
| Rewrite current draft | Current editor content | One rewritten post |
| Change draft tone | Current editor content and selected tone | One revised post |
| Suggest hashtags | Topic or current draft | One line containing 3 to 5 hashtags |
| Weekly content ideas | Topic or theme | Seven Monday-through-Sunday ideas |
| Content calendar drafts | Theme, 2 to 7 post count | Multiple complete calendar drafts |

Professional, casual, and educational tones are available for prose generation. Generated posts are plain-text drafts and should be reviewed before scheduling or publishing. AI requests are handled by the server with a 45-second Gemini timeout.

## System Architecture

```text
Browser Dashboard
       |
       v
FastAPI Routers
       |
       +--> LinkedIn OAuth
       |
       +--> SQLite Database
       |         |
       |         +--> Accounts
       |         +--> Sessions
       |         +--> Posts
       |         `--> Attachments
       |
       +--> Gemini API (optional)
       |
       `--> APScheduler worker
                  |
                  v
          LinkedIn REST API
```

The scheduler runs every 10 seconds and processes at most one scheduler instance. Due posts are conditionally changed from `scheduled` to `processing`, preventing two workers from claiming the same post in SQLite.

## Database

The SQLite database is stored at `scheduler.db`.

### `linkedin_accounts`

| Column | Purpose |
|---|---|
| `id` | Local account ID |
| `linkedin_member_id` | LinkedIn OpenID subject/member ID |
| `encrypted_access_token` | Fernet-encrypted OAuth access token |
| `token_expires_at` | UTC token-expiration timestamp |

### `sessions`

| Column | Purpose |
|---|---|
| `token_hash` | SHA-256 hash of the browser-session cookie |
| `account_id` | Connected account |
| `expires_at` | Session expiration timestamp |

Sessions expire after seven days.

### `posts`

| Column | Purpose |
|---|---|
| `id` | Local post ID |
| `linkedin_account_id` | Post owner |
| `content` | Post text |
| `post_type` | `text`, `media`, `document`, `event`, `celebration`, or `job` |
| `details` | JSON object containing post-type-specific details |
| `scheduled_at` | UTC scheduled time, or `NULL` for drafts |
| `status` | Draft, scheduled, processing, published, failed, or cancelled state |
| `request_id` | Unique submission/draft key used for duplicate prevention |
| `retry_count` | Number of retries already used |
| `next_retry_at` | UTC time for the next retry |
| `error_message` | Publishing or media error |
| `linkedin_post_id` | LinkedIn post identifier when available |
| `needs_manual_verification` | Flag for uncertain publishing outcomes |
| `created_at` | Creation timestamp |
| `updated_at` | Last-update timestamp |

### `attachments`

| Column | Purpose |
|---|---|
| `id` | Local attachment ID |
| `post_id` | Parent post |
| `name` | Original filename |
| `path` | Local storage filename |
| `media_type` | Validated MIME type |
| `size` | File size in bytes |
| `asset_urn` | LinkedIn image, video, or document URN |

A post can contain up to 10 attachments.

## Post Statuses

| Status | Description |
|---|---|
| `draft` | Saved but not submitted for scheduling or publishing |
| `scheduled` | Waiting for its scheduled time or retry time |
| `processing` | Claimed by the background worker |
| `published` | LinkedIn returned HTTP 201 |
| `failed` | Publishing or attachment processing failed |
| `cancelled` | A scheduled post was cancelled |

Posts can be flagged for manual verification when a successful response is missing a LinkedIn post ID or when an uncertain network/server outcome could have reached LinkedIn.

## Retry and Duplicate Behavior

The initial attempt is followed by up to three eligible retries:

| Retry | Minimum delay |
|---|---|
| 1 | 30 seconds |
| 2 | 60 seconds |
| 3 | 120 seconds |

The worker also respects valid LinkedIn `Retry-After` values when they are later than the default backoff.

Automatic retries apply to eligible rate limits, connection timeouts, and temporarily processing media. Authentication failures, permission failures, expired tokens, and permanent media or response failures require attention instead.

Duplicate protection combines:

- Unique post `request_id` values
- Conditional transition from `scheduled` to `processing`
- Owner/account checks
- Request replay validation
- Manual-verification flags for uncertain outcomes

Exactly-once delivery still cannot be guaranteed if LinkedIn accepts a request and the network response is lost.

## API Reference

### Authentication

| Method | Endpoint | Purpose |
|---|---|---|
| `GET` | `/auth/linkedin/login` | Start OAuth authorization; supports `?dashboard=true` |
| `GET` | `/auth/linkedin/callback` | Complete OAuth authorization |
| `GET` | `/auth/linkedin/accounts` | Retrieve the connected account |
| `POST` | `/auth/linkedin/logout` | End the browser session |

### Posts

| Method | Endpoint | Purpose |
|---|---|---|
| `GET` | `/posts` | List posts owned by the current account |
| `POST` | `/posts` | Submit or replay a legacy text-post scheduling request |
| `POST` | `/posts/drafts` | Create or reuse a draft |
| `PATCH` | `/posts/{id}` | Save, schedule, or publish a draft |
| `POST` | `/posts/{id}/cancel` | Cancel a scheduled post |
| `POST` | `/posts/{id}/retry` | Retry a confirmed failed post |
| `DELETE` | `/posts/{id}` | Delete a draft |

### Attachments

| Method | Endpoint | Purpose |
|---|---|---|
| `POST` | `/posts/{id}/attachments` | Upload one attachment to a draft |
| `GET` | `/attachments/{id}` | Download or view an owned attachment |
| `GET` | `/attachments/{id}/preview` | Extract text for a DOCX or PPTX preview |
| `DELETE` | `/attachments/{id}` | Remove an attachment from a draft |

### AI Writing

| Method | Endpoint | Purpose |
|---|---|---|
| `POST` | `/ai/generate` | Generate, rewrite, retone, hashtag, ideas, or calendar output |

Swagger UI is available at `/docs`.

## Security

- OAuth state is random and validated on callback
- Access tokens are encrypted with Fernet
- Browser-session IDs are stored only as SHA-256 hashes
- Session cookies are HTTP-only, SameSite=Lax, and secure when HTTPS
- Mutating browser requests require `X-Scheduler-Request: 1`
- Post and attachment queries are account-scoped
- Attachments are stored outside public static routes
- Upload MIME types, signatures, sizes, and names are validated
- Private credentials remain in `.env`

Do not expose `scheduler.db`, `.env`, or `uploads/` through a public web server.

## Testing

Run the automated test suite:

```powershell
python -m unittest discover -s tests -v
```

The tests use temporary databases and mocked LinkedIn HTTP behavior. They cover scheduling, retries, concurrent claims, duplicate submissions, migrations, attachments, document previews, dashboard flows, and manual-verification outcomes.

Suggested manual checks:

- Connect and sign out of LinkedIn
- Create each post type
- Save and edit a draft
- Upload each supported attachment type
- Preview DOCX and PPTX text
- Publish immediately
- Schedule, edit, and cancel a post
- Verify a published post on LinkedIn
- Reconnect an expired account
- Restart the server with scheduled posts pending
- Review retry and manual-verification states
- Test Gemini generation when the API key is configured

## Troubleshooting

### Missing LinkedIn settings

Verify all three LinkedIn variables in `.env` and restart Uvicorn.

### Invalid redirect URI

The LinkedIn Developer application and `.env` value must exactly match:

```text
http://127.0.0.1:8000/auth/linkedin/callback
```

### Missing or invalid encryption key

Generate a Fernet key and set `TOKEN_ENCRYPTION_KEY`. Keep the key stable to retain access to existing tokens.

### AI writing unavailable

Set `GEMINI_API_KEY`, restart the server, and confirm the configured model is available to your Gemini account.

### Post remains processing

Check server logs and SQLite status. An interrupted worker or database result may require review before resubmission.

### Media upload fails

Confirm the LinkedIn app has the required products and permissions, then verify the attachment format and size. The API version can be overridden with `LINKEDIN_API_VERSION`; its default is `202609`.

## Limitations

- The server and scheduler must run for scheduled posts to publish.
- Scheduling persistence is local to SQLite and is not suitable for multi-instance deployment without coordination changes.
- LinkedIn publishing and media permissions vary by app status and developer product access.
- A post can require manual verification after an uncertain interrupted or lost-response outcome.
- The application does not retrieve or synchronize a complete LinkedIn post history.
- Signing out ends the browser session but does not revoke LinkedIn credentials on LinkedIn.
- Gemini availability and quotas depend on the external API account.

## Official Documentation

- [Python](https://docs.python.org/3/)
- [FastAPI](https://fastapi.tiangolo.com/)
- [SQLite](https://www.sqlite.org/docs.html)
- [APScheduler](https://apscheduler.readthedocs.io/en/3.x/)
- [LinkedIn OAuth](https://learn.microsoft.com/en-us/linkedin/shared/authentication/authorization-code-flow)
- [LinkedIn Posts API](https://learn.microsoft.com/en-us/linkedin/marketing/community-management/shares/posts-api)
- [LinkedIn Images API](https://learn.microsoft.com/en-us/linkedin/marketing/community-management/shares/images-api)
- [LinkedIn Videos API](https://learn.microsoft.com/en-us/linkedin/marketing/community-management/shares/videos-api)
- [Google Gemini API](https://ai.google.dev/gemini-api/docs)

## Author

Sakshi Gupta
