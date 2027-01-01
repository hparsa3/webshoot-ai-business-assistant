# Portal deployment checklist

## Verify locally

From the repository root in PowerShell, run

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
Set-Location frontend
npm ci
npm run build
Set-Location ..
git status --short
```

The default HTTP smoke test starts a local server against a disposable SQLite database. GitHub Actions additionally runs it against an isolated PostgreSQL service named `portal_ci_test`, including application startup and the live event stream. Never point `PORTAL_SMOKE_POSTGRES_URL` at a real database.

## Publish to the existing Render service

1. Back up the production database. The app creates portal tables on startup and adds the existing inquiry draft column if needed.
2. Confirm the Render web service uses the intended GitHub repository and branch. Keep its Python build command `pip install -r requirements.txt` and start command `uvicorn app.main:app --host 0.0.0.0 --port $PORT`. Set the health check path to `/health`.
3. In Render's environment settings, confirm `DATABASE_URL` points to the intended PostgreSQL database and `ADMIN_API_KEY` is a long, random secret. Configure `OPENAI_API_KEY` and `OPENAI_MODEL` only if using AI drafts. Never commit `.env` or paste secrets into screenshots.
4. Commit the source, tests, workflow, and built `app/portal_dist` assets. Push to the intended branch when ready. Review the GitHub Actions checks and Render deployment logs.
5. Open the Render URL at `/portal/` over HTTPS. Sign in as a test client, verify a project and file, and check the team console at `/portal/#/team`. Verify automatic updates between two sessions.

The existing public inquiry form remains at `/`. A failed deployment can be rolled back to the previous Render deploy. Database changes persist across application rollbacks, so retain the backup and review schema compatibility before restoring data.

## Optional message email alerts

In Render Environment, configure the existing Resend or SMTP sender and set
`PUBLIC_PORTAL_URL` to the HTTPS portal base, ending in `/portal`. To enable
alerts for newly sent messages, set `MESSAGE_EMAIL_NOTIFICATIONS=true` and
`TEAM_NOTIFICATION_EMAIL` to the team's notification address. Leave the flag
unset or set it to false to disable email alerts. Client messages notify the
team address and team replies notify the assigned client.

Emails contain a sign-in link without message text or attachments. Delivery
jobs are stored in the database and retried up to three times. A crash after
provider acceptance can cause a duplicate email. Check the provider logs for
delivery failures. Test with an authorized test account after deployment.
