import os
import smtplib
import ssl
from email.message import EmailMessage


def send_mail(to: str, subject: str, body: str) -> bool:
    host, sender = os.getenv("SMTP_HOST"), os.getenv("SMTP_FROM")
    if not host or not sender:
        return False
    try:
        msg = EmailMessage()
        msg["From"], msg["To"], msg["Subject"] = sender, to, subject
        msg.set_content(body)
        with smtplib.SMTP(host, int(os.getenv("SMTP_PORT", "587")), timeout=15) as smtp:
            smtp.starttls(context=ssl.create_default_context())
            if os.getenv("SMTP_USERNAME"):
                smtp.login(os.environ["SMTP_USERNAME"], os.getenv("SMTP_PASSWORD", ""))
            smtp.send_message(msg)
        return True
    except (OSError, ValueError, smtplib.SMTPException):
        return False


def portal_base() -> str:
    configured = os.getenv("PUBLIC_PORTAL_URL")
    if configured:
        return configured.rstrip("/")
    render_url = os.getenv("RENDER_EXTERNAL_URL")
    return (render_url.rstrip("/") if render_url else "http://127.0.0.1:8000") + "/portal"
