import json
import logging
import os
import re
import smtplib
import ssl
from email.message import EmailMessage
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

logger = logging.getLogger(__name__)


def safe_error_detail(value: object) -> str:
    text = str(value)[:1000]
    text = re.sub(r"https?://\S+|[^\s<>]+@[^\s<>]+|\bre_[\w-]+|[\w-]{16,}", "[redacted]", text, flags=re.IGNORECASE)
    return " ".join(text.split())[:200]


def resend_error_category(exc: HTTPError) -> str:
    # Never log the raw response, which may contain addresses or other private data.
    try:
        raw = exc.read(4096).decode("utf-8")
        if raw.strip().lower() == "error code: 1010":
            return "edge_client_signature"
        if "cloudflare" in raw.lower() or "cf-ray" in raw.lower():
            return "edge_response"
        if raw.lstrip().startswith("<"):
            return "html_response"
        data = json.loads(raw)
        if not isinstance(data, dict):
            return "unknown"
        message = str(data.get("message", "")).lower()
        name = str(data.get("name", "")).lower()
    except (OSError, ValueError, KeyError, AttributeError, TypeError):
        return "unknown"
    if "domain" in message and ("verif" in message or "not found" in message):
        return "sender_domain"
    if "domain" in message and ("restrict" in message or "permission" in message):
        return "domain_restriction"
    if "testing" in message or "only send" in message or "only send" in name:
        return "testing_recipient"
    if "api key" in message or "api_key" in name or "restricted" in name:
        return "api_key_permissions"
    logger.warning("Resend unclassified error name=%s message=%s",
                   safe_error_detail(data.get("name", "")), safe_error_detail(data.get("message", "")))
    return "unknown"


def send_resend(to: str, subject: str, body: str, key: str, sender: str) -> bool:
    payload = {"from": sender, "to": [to], "subject": subject, "text": body}
    reply_to = os.getenv("RESEND_REPLY_TO", "").strip()
    if reply_to:
        payload["reply_to"] = reply_to
    request = Request("https://api.resend.com/emails", data=json.dumps(payload).encode("utf-8"),
                      headers={"Authorization": "Bearer " + key, "Content-Type": "application/json",
                               "Accept": "application/json", "User-Agent": "WebshootPortal/1.0"}, method="POST")
    try:
        with urlopen(request, timeout=15) as response:
            return 200 <= response.status < 300
    except HTTPError as exc:
        logger.warning("Resend email request failed with HTTP status %s (category=%s)",
                       exc.code, resend_error_category(exc))
    except (URLError, OSError, ValueError):
        logger.warning("Resend email connection failed")
    return False


def send_mail(to: str, subject: str, body: str) -> bool:
    key = os.getenv("RESEND_API_KEY", "").strip()
    if key:
        sender = os.getenv("RESEND_FROM", "").strip()
        if not sender:
            logger.warning("Resend sender is not configured")
            return False
        return send_resend(to, subject, body, key, sender)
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
        logger.warning("SMTP email delivery failed")
        return False


def portal_base() -> str:
    configured = os.getenv("PUBLIC_PORTAL_URL")
    if configured:
        return configured.rstrip("/")
    render_url = os.getenv("RENDER_EXTERNAL_URL")
    return (render_url.rstrip("/") if render_url else "http://127.0.0.1:8000") + "/portal"
