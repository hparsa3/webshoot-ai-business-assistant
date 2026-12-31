import json
import io
import os
import unittest
from unittest.mock import MagicMock, patch
from urllib.error import HTTPError

from app.mail import resend_error_category, safe_error_detail, send_mail


class MailTests(unittest.TestCase):
    def test_error_details_redact_private_values(self):
        detail = safe_error_detail("Denied for person@example.com https://example.com/#/activate/secret re_abcdef1234567890")
        self.assertNotIn("person@example.com", detail)
        self.assertNotIn("https://", detail)
        self.assertNotIn("re_abcdef", detail)
        edge_error = HTTPError("https://api.resend.com/emails", 403, "Forbidden", {}, io.BytesIO(b"<html>Cloudflare</html>"))
        self.assertEqual(resend_error_category(edge_error), "edge_response")

    def test_error_categories_do_not_return_private_response(self):
        edge_error = HTTPError("https://api.resend.com/emails", 403, "Forbidden", {}, io.BytesIO(b"error code: 1010"))
        self.assertEqual(resend_error_category(edge_error), "edge_client_signature")
        for message, expected in [("Domain example.com is not verified", "sender_domain"),
                                  ("API key is restricted to a domain", "domain_restriction"),
                                  ("You can only send testing emails", "testing_recipient"),
                                  ("secret-token", "unknown")]:
            response = io.BytesIO(json.dumps({"message": message}).encode())
            error = HTTPError("https://api.resend.com/emails", 403, "Forbidden", {}, response)
            self.assertEqual(resend_error_category(error), expected)

    def test_resend_https_payload(self):
        env = {"RESEND_API_KEY": "re_test", "RESEND_FROM": "Webshoot Inc. <portal@mail.webshootco.com>",
               "RESEND_REPLY_TO": "webshootco@gmail.com"}
        response = MagicMock()
        response.__enter__.return_value.status = 200
        with patch.dict(os.environ, env, clear=True), patch("app.mail.urlopen", return_value=response) as call:
            self.assertTrue(send_mail("client@example.com", "Invitation", "Private link"))
        request = call.call_args.args[0]
        self.assertEqual(request.full_url, "https://api.resend.com/emails")
        self.assertEqual(request.get_header("Authorization"), "Bearer re_test")
        self.assertEqual(request.get_header("User-agent"), "WebshootPortal/1.0")
        payload = json.loads(request.data)
        self.assertEqual(payload["to"], ["client@example.com"])
        self.assertEqual(payload["reply_to"], "webshootco@gmail.com")
        self.assertEqual(payload["text"], "Private link")

    def test_resend_failure_does_not_fall_back_to_smtp(self):
        with patch.dict(os.environ, {"RESEND_API_KEY": "re_test", "RESEND_FROM": "portal@mail.webshootco.com",
                                     "SMTP_HOST": "smtp.example.com", "SMTP_FROM": "a@example.com"}, clear=True), \
             patch("app.mail.urlopen", side_effect=HTTPError("https://api.resend.com/emails", 403, "Forbidden", {}, None)), \
             patch("app.mail.smtplib.SMTP") as smtp:
            self.assertFalse(send_mail("client@example.com", "Invitation", "Link"))
            smtp.assert_not_called()

    def test_missing_sender_does_not_send(self):
        with patch.dict(os.environ, {"RESEND_API_KEY": "re_test"}, clear=True), patch("app.mail.urlopen") as call:
            self.assertFalse(send_mail("client@example.com", "Subject", "Body"))
            call.assert_not_called()


if __name__ == "__main__":
    unittest.main()
