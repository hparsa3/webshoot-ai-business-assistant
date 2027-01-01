# Webshoot Inc. AI Business Assistant

An AI-powered business assistant for creative production and digital services.

This repository contains a FastAPI backend and a small customer inquiry page served at `/`. The page asks the client to choose a service before submitting an inquiry, then lets the Webshoot Inc. team prepare a service-specific AI reply draft for review.

## Services accepted by the inquiry endpoint

- `photography`
- `videography`
- `both` (photography and videography)
- `website_design`
- `music_production`
- `music_video`

## Requirements

- Python 3.10 or newer
- Git (for version control)

## Run locally (Windows PowerShell)

Open PowerShell in this folder, then run:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
uvicorn app.main:app --reload
```

If PowerShell blocks virtual environment activation, run the server directly:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

## API routes

- `GET /health` — health check
- `GET /` — customer inquiry form
- `POST /inquiries` — validate and save a prospective client inquiry
- `GET /inquiries` — list saved inquiries, newest first
- `POST /inquiries/{inquiry_id}/draft-reply` — draft a reply with the OpenAI API
- `GET /docs` — interactive Swagger UI

The inquiry list and AI draft route require the `X-Admin-Key` header. Set a long, random `ADMIN_API_KEY` value in the environment before using either route. Do not place this key in the customer-facing page or commit it to GitHub.

The server runs at `http://127.0.0.1:8000` by default.

## Client portal

Open `http://127.0.0.1:8000/portal/` while the FastAPI server is running. The existing inquiry page remains at `/`.

The responsive React and TypeScript portal includes sign-in, an overview, project status filters, project details and milestones, messages, private file uploads and downloads, and a service-specific request form. The request form saves inquiries through `POST /inquiries`. Client projects, updates, messages and file contents are stored in PostgreSQL and scoped to the signed-in client. Notifications for team messages can be marked individually by opening them or all at once. Read receipts are stored per client in the database.

### Client access and staff setup

The team console is available at `/portal/#/team`. Open **Team** in the client portal or **Team access** on the sign-in screen, then enter the server's `ADMIN_API_KEY`. The key is kept in page memory until sign-out or navigation away. Use HTTPS outside localhost. The console supports client and project creation, project settings, client-facing updates, messages and file sharing. The protected API and Swagger routes remain available.

On startup, SQLAlchemy creates the new portal tables alongside the existing inquiries table. Back up the database before deploying changes. Use HTTPS in production and set a strong, private `ADMIN_API_KEY` on the server.

1. Open `/docs` and use **Authorize** with the admin key for staff endpoints.
2. Call `POST /portal-admin/users` with a client name, email, and a unique password of at least 12 characters. Save the returned user ID securely.
3. Call `POST /portal-admin/projects` with that `user_id`, `name`, `service`, `status`, `target` (YYYY-MM-DD), and `milestone`.
4. Use `PATCH /portal-admin/projects/{project_id}` to change status, target and milestone. Use `POST /portal-admin/projects/{project_id}/updates` for client-facing updates and `POST /portal-admin/projects/{project_id}/messages` to reply.
5. Open `/portal/` and sign in with the client account.

Passwords are hashed with PBKDF2-SHA256. Sessions use random tokens stored as hashes, HttpOnly SameSite=Strict cookies, eight-hour expiry, and Secure cookies on HTTPS or Render. Client mutation endpoints require a custom header. Login throttling is process-local and intended for a single instance. Before wider production use, add shared rate limiting, account recovery and rotation, monitoring, and a managed migration process. Never share screenshots of passwords or admin keys.

### Tests

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

Portal tests use an isolated in-memory SQLite database and do not modify the configured PostgreSQL database.

The HTTP smoke test also starts a local server with a disposable SQLite database. The GitHub Actions workflow runs it with an isolated PostgreSQL service. See [deployment checklist](docs/deployment-checklist.md) before publishing to Render.

### Develop and build

Install Node.js 18 or newer, then run from the repository root in PowerShell.

```powershell
Set-Location frontend
npm ci
npm run build
Set-Location ..
```

The build writes the production files to `app/portal_dist`. These files are committed so the existing Render Python deployment can serve the portal without a Node build step. Rebuild and commit them whenever the frontend changes.

For live frontend development, run the FastAPI server on port 8000 in one terminal and run the following in another.

```powershell
Set-Location frontend
npm run dev
```

Open `http://127.0.0.1:5173/portal/`. The development server proxies inquiry requests to FastAPI. To inspect the built frontend with the same proxy, use `npm run preview` and open the URL printed in the terminal.

### Automatic updates

The client portal connects to `GET /portal-api/events` using the signed-in session. The server checks the client's project changes every five seconds and signals the browser to refresh its workspace. Reconnection triggers a refresh, and the client falls back to a 20-second refresh when the event connection is unavailable. The team console refreshes its workspace every 15 seconds and file lists every 20 seconds. Unsaved form fields are preserved during background refresh. These intervals provide near-real-time updates and require an active browser session.

### Private project files

Open a project and select **Upload file** to attach a PDF, PNG, JPEG or ZIP up to 10 MB. Select **Preview** on a file row to see its details and download it. The server checks the extension, file signature, size and project ownership. Staff can upload through `POST /portal-admin/projects/{project_id}/files?name=filename.pdf` using the admin key and a raw `application/octet-stream` body. Staff can list files with `GET /portal-admin/projects/{project_id}/files` and download with `GET /portal-admin/files/{file_id}/download`.

File contents are stored in the database. Signature checks do not detect malware. Add malware scanning and object storage with appropriate backup and retention controls before handling larger volumes or untrusted files in production. Project messages are stored in the portal. Optional email alerts can be enabled with `MESSAGE_EMAIL_NOTIFICATIONS=true` and `TEAM_NOTIFICATION_EMAIL` after configuring the mail sender. See the [deployment checklist](docs/deployment-checklist.md) for details.

## Try the inquiry endpoint

In Swagger UI at `http://127.0.0.1:8000/docs`, open `POST /inquiries`, click **Try it out**, and use the example request:

```json
{
  "client_name": "Alex Morgan",
  "email": "alex@example.com",
  "service_type": "website_design",
  "event_date": "2027-06-15",
  "message": "I need a new website for my photography business."
}
```

The endpoint requires the client to choose a `service_type`, validates the fields, saves the inquiry in PostgreSQL, and returns its generated ID. The AI draft uses that stored selection to ask relevant follow-up questions for the chosen service.

## PostgreSQL configuration

Copy `.env.example` to `.env` and set `DB_PASSWORD` to the password chosen for the local PostgreSQL `postgres` user. The `.env` file is ignored by Git and must not be committed. On startup, the API creates the `inquiries` table if it does not already exist. Successful `POST /inquiries` requests are saved in the `webshoot_ai` database.

For hosted PostgreSQL providers that supply a connection URL, set the `DATABASE_URL` environment variable instead of the individual `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT`, and `DB_NAME` settings. Keep the connection URL private.

## AI reply drafts

The team project workspace also includes an [AI feedback assistant](docs/ai-feedback-assistant.md) for summarizing recent project feedback and preparing a reply for human review. Generating a summary sends the selected text to OpenAI and may incur usage charges.

Set `OPENAI_API_KEY` and `ADMIN_API_KEY` in the local `.env` file. The `OPENAI_MODEL` setting defaults to `gpt-6-luna`. After submitting an inquiry, an authorized team member can copy its ID from the response and call `POST /inquiries/{inquiry_id}/draft-reply` with the `X-Admin-Key` header. The API returns and saves a draft in the customer's language; it does not send the draft. Each call to this endpoint uses the configured OpenAI API account and may incur API usage charges. Saved drafts appear in the protected `GET /inquiries` route.

## Customer inquiry page

The page at `/` presents six service choices as selectable cards. Once a client chooses a service, the form updates its guidance and date label, then saves the inquiry through the API. It confirms receipt to the customer; only an authorized team member can prepare a service-specific AI reply draft for review. Drafts are not sent automatically. Secrets should be stored in environment variables and never committed to Git.

### Booking approval

Set `BOOKING_TIMEZONE` to the business's IANA time zone in Render before accepting bookings. It defaults to `UTC`. Keep the configured zone stable once bookings are in use. The forms display this zone.

Clients can provide a preferred booking date and time together. In the team workspace, open a project and select **Approve & reserve** with the intended date and time. Subsequent inquiries for the same exact minute receive a 409 response and the customer is asked to choose another time. The team can release a reservation in the project workspace. Reservations apply across all services and cover one exact start time; duration and overlapping time ranges are not tracked. Target dates remain separate from booking times. Requests without a preferred booking time can still be submitted for review.

## Teaser review and manual payments

In the team workspace, open a project and use **Teaser review & delivery** to upload an MP4, enter the amount and select a three-letter currency code such as USD or CAD. New uploads are stored in 1 MiB database chunks and streamed for playback and download. There is no application-defined file-size limit. Available database and temporary disk space, hosting request limits and connection duration still apply. The server creates a watermarked preview using FFmpeg. The original remains private in the database.

### Import a teaser from Google Drive

In **Teaser review & delivery**, choose **Google Drive link** as the video source, paste a link to an MP4 file, and select **Import teaser**. The server copies the file into the same private storage and generates the same watermarked preview as a direct upload. The client receives no Drive link from the portal. Subsequent changes in Drive do not update the imported copy. Approval, manual payment and delivery work as for uploads.

To enable this option, create a Google Cloud project, enable the **Google Drive API**, and create an API key restricted to that API. Set `GOOGLE_DRIVE_API_KEY` in the server environment (Render → Environment) and redeploy. Use a server-compatible key restriction; browser referrer restrictions will not work for server requests. Never commit the key.

The file must be shared as **Anyone with the link → Viewer**, with downloading permitted. Anyone who obtains that Drive link can access the original outside the portal. For confidential originals, keep Drive sharing restricted and use direct upload instead. Private Drive access via OAuth is not configured. Check the team preview status for import errors. Large files still require sufficient temporary disk and database space.

The client opens **Teaser reviews**, watches the preview, and can request changes or approve it. Feedback is saved in the project conversation and shown to the team. Upload a revised video as a new teaser after changes. Approval opens a payment details page showing the amount, currency, reference and transfer address. The default address is `webshootco@gmail.com`.

After verifying the transfer outside the application, the team selects **Confirm payment**. This releases the original and creates a private download link valid for seven days. The team can issue a replacement link, which invalidates the previous link. No payment provider is connected and payment confirmation is manual.

The team can use **Delete teaser** to permanently remove a teaser, its stored original and preview. A confirmation is required. Existing delivery links stop working. Deleting an imported teaser does not delete the source file from Google Drive. If preview processing is active, wait for it to finish before deleting.

In **Team workspace → Projects**, use **Search & filter projects** to search by project name, client name or email, and filter by target or creation date, year or full date. **Delete project** permanently removes the project and its files, teasers, messages, updates and reservation after confirmation. The client account and original inquiry remain. Existing teaser delivery links stop working.

In **Clients**, use **Edit client** to correct the name or email. Changing the email invalidates existing sessions and invitation/reset links. **Delete client** permanently removes the account and its associated projects and project data after confirmation. Original public inquiries remain. Project settings also allow editing the project name and service.

### Delivery email configuration

Set the following environment variables in Render to enable automatic delivery email:

- `PUBLIC_PORTAL_URL` — the public portal URL, for example `https://webshoot-ai-business-assistant.onrender.com/portal`
- `TRANSFER_EMAIL` — optional, defaults to `webshootco@gmail.com`
- `SMTP_HOST`, `SMTP_PORT` (default 587), `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_FROM` — your trusted STARTTLS SMTP settings

Without working SMTP settings, the team receives a private link to copy and share manually after confirming payment. Keep the link private. Verify your SMTP provider permits the sender address. Keep all credentials in environment variables.

Preview processing runs in the web service. If a deployment interrupts processing, use **Retry interrupted preview** after confirming the old job is no longer running. Large videos consume database space and processing memory. For higher volumes, use private object storage and a separate job worker. Browser download controls are hidden for the preview and the watermark is embedded in the video; screen recording remains possible.

## Client onboarding and password recovery

In **Team workspace → Create client**, choose **Create invitation**. The client receives a single-use activation link and sets their own password (minimum 12 characters). Invitations expire after 24 hours. Open the client profile to issue a replacement. Existing accounts and the manual password option continue to work.

The sign-in screen includes **Forgot password?**. Reset links expire after 30 minutes and invalidate existing sessions when used. The response does not reveal whether an email belongs to an account.

For production, set `PUBLIC_PORTAL_URL` to the HTTPS portal URL (for example `https://webshoot-ai-business-assistant.onrender.com/portal`) and configure `SMTP_HOST`, `SMTP_PORT`, `SMTP_FROM`, and your SMTP credentials in Render. Invitation links can be shared privately by the team if email delivery is unavailable. Password recovery requires working SMTP. Never put SMTP credentials or private links in Git.


### Resend HTTPS email

Render Free blocks outbound SMTP ports. To send invitations, password resets and teaser delivery links through Resend, verify your sending domain in Resend and set these Render environment variables:

- `RESEND_API_KEY` — a Resend API key with sending permission
- `RESEND_FROM` — e.g. `Webshoot Inc. <portal@mail.webshootco.com>` after verifying `mail.webshootco.com`
- `RESEND_REPLY_TO` — optional, e.g. `webshootco@gmail.com`
- `PUBLIC_PORTAL_URL` — `https://webshoot-ai-business-assistant.onrender.com/portal`

When a Resend key is set, the app uses the HTTPS API. Otherwise it uses the existing SMTP configuration. API acceptance does not guarantee inbox delivery. Check Resend email logs for delivery or bounce details. Never commit the API key.
