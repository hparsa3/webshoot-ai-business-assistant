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

Set `OPENAI_API_KEY` and `ADMIN_API_KEY` in the local `.env` file. The `OPENAI_MODEL` setting defaults to `gpt-6-luna`. After submitting an inquiry, an authorized team member can copy its ID from the response and call `POST /inquiries/{inquiry_id}/draft-reply` with the `X-Admin-Key` header. The API returns and saves a draft in the customer's language; it does not send the draft. Each call to this endpoint uses the configured OpenAI API account and may incur API usage charges. Saved drafts appear in the protected `GET /inquiries` route.

## Customer inquiry page

The page at `/` presents six service choices as selectable cards. Once a client chooses a service, the form updates its guidance and date label, then saves the inquiry through the API. It confirms receipt to the customer; only an authorized team member can prepare a service-specific AI reply draft for review. Drafts are not sent automatically. Secrets should be stored in environment variables and never committed to Git.
