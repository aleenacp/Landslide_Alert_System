"""Notification helpers for alert email and WhatsApp delivery."""

import html
import logging
import re
import time

from django.conf import settings
from django.core.mail import EmailMultiAlternatives

logger = logging.getLogger(__name__)


def normalize_phone_number(phone: str, default_country_code: str = "+91") -> str:
    """Normalize common Indian phone formats to E.164 for Twilio."""
    value = (phone or "").strip().replace(" ", "").replace("-", "")
    if not value:
        return ""
    if value.startswith("00"):
        value = "+" + value[2:]
    if value.startswith("+"):
        return value

    digits = re.sub(r"\D", "", value)
    if len(digits) == 10:
        return f"{default_country_code}{digits}"
    if len(digits) == 12 and digits.startswith("91"):
        return f"+{digits}"
    return f"+{digits}" if digits else ""


def _twilio_client():
    sid = getattr(settings, "TWILIO_ACCOUNT_SID", "")
    token = getattr(settings, "TWILIO_AUTH_TOKEN", "")
    if not sid or not token:
        return None, "Twilio account SID/auth token are missing."

    try:
        from twilio.rest import Client
    except Exception as exc:
        return None, f"Twilio package is not installed or cannot import: {exc}"

    return Client(sid, token), ""


def send_whatsapp_with_error(to_number: str, message: str) -> tuple[bool, str]:
    """Send one WhatsApp message through Twilio. Returns (success, error)."""
    client, error = _twilio_client()
    if error:
        return False, error

    recipient = normalize_phone_number(to_number)
    if not recipient:
        return False, f"Invalid WhatsApp recipient: {to_number}"

    from_whatsapp = getattr(settings, "TWILIO_WHATSAPP_FROM", "whatsapp:+14155238886")
    if not from_whatsapp.startswith("whatsapp:"):
        from_whatsapp = f"whatsapp:{normalize_phone_number(from_whatsapp)}"

    try:
        msg = client.messages.create(
            body=message[:1500],
            from_=from_whatsapp,
            to=f"whatsapp:{recipient}",
        )
        time.sleep(1)
        msg = msg.fetch()
        if msg.status in {"failed", "undelivered"}:
            if msg.error_code == 63015:
                error = (
                    "Twilio WhatsApp Sandbox error 63015: this recipient has not "
                    "joined the sandbox or their three-day membership expired. "
                    "Send the current 'join <sandbox code>' message to "
                    f"{from_whatsapp.removeprefix('whatsapp:')} and retry."
                )
            else:
                error = (
                    f"Twilio WhatsApp delivery failed with status {msg.status}"
                    f" (error {msg.error_code or 'unknown'})."
                )
            logger.error("WhatsApp failed for %s: %s", recipient, error)
            return False, error

        logger.info("WhatsApp accepted by Twilio for %s; sid=%s", recipient, msg.sid)
        return True, ""
    except Exception as exc:
        error = str(exc)
        logger.error("WhatsApp failed for %s: %s", recipient, error)
        return False, error


def send_sms_with_error(to_number: str, message: str) -> tuple[bool, str]:
    """Optional SMS fallback through Twilio. Returns (success, error)."""
    client, error = _twilio_client()
    if error:
        return False, error

    recipient = normalize_phone_number(to_number)
    from_number = normalize_phone_number(getattr(settings, "TWILIO_FROM_NUMBER", ""))
    messaging_service_sid = getattr(settings, "TWILIO_MESSAGING_SERVICE_SID", "")

    if not recipient:
        return False, f"Invalid SMS recipient: {to_number}"
    if not from_number and not messaging_service_sid:
        return False, "Twilio SMS sender is missing. Set TWILIO_FROM_NUMBER or TWILIO_MESSAGING_SERVICE_SID."

    try:
        payload = {"body": message[:1500], "to": recipient}
        if messaging_service_sid:
            payload["messaging_service_sid"] = messaging_service_sid
        else:
            payload["from_"] = from_number
        msg = client.messages.create(**payload)
        logger.info("SMS accepted by Twilio for %s; sid=%s", recipient, msg.sid)
        return True, ""
    except Exception as exc:
        error = str(exc)
        logger.error("SMS failed for %s: %s", recipient, error)
        return False, error


def send_alert_email(to_emails: list, subject: str, message: str, html_message: str = None) -> int:
    """Send one BCC email to all recipients to avoid per-subscriber SMTP delay."""
    recipients = sorted({email.strip().lower() for email in to_emails if email and "@" in email})
    if not recipients:
        logger.warning("No valid email recipients; email skipped")
        return 0

    from_email = getattr(settings, "DEFAULT_FROM_EMAIL", "") or getattr(settings, "EMAIL_HOST_USER", "")
    envelope_to = [from_email] if from_email else [recipients[0]]

    try:
        msg = EmailMultiAlternatives(
            subject=subject,
            body=message,
            from_email=from_email,
            to=envelope_to,
            bcc=recipients,
        )
        if html_message:
            msg.attach_alternative(html_message, "text/html")
        accepted = msg.send(fail_silently=False)
        logger.info("Alert email accepted by SMTP for %s recipients", len(recipients))
        return len(recipients) if accepted else 0
    except Exception as exc:
        logger.error("Bulk alert email failed: %s", exc)
        return 0


def build_alert_text(alert) -> str:
    """Create one accurate plain-text message for email and WhatsApp."""
    analysis = alert.analysis
    probability = analysis.landslide_probability or 0
    if probability <= 1:
        probability *= 100
    probability = round(probability, 1)
    location = alert.affected_district or analysis.location_name or "Kerala"
    risk_level = (analysis.risk_level or alert.severity or "unknown").upper()
    severity = (alert.severity or "alert").upper()

    return (
        f"LANDSLIDE {severity} ALERT\n"
        f"Location: {location}\n"
        f"Risk level: {risk_level}\n"
        f"Probability: {probability}%\n"
        f"Action: Follow official instructions and move to a designated safe shelter if advised.\n"
        f"Emergency numbers: 112, 1077, 108"
    )


def build_mobile_alert_text(alert) -> str:
    return build_alert_text(alert)[:1500]


def build_html_alert_email(alert) -> str:
    """Build the HTML body for an alert email."""
    severity_colors = {
        "watch": "#f59e0b",
        "warning": "#ef4444",
        "evacuate": "#8b5cf6",
        "all_clear": "#22c55e",
    }
    color = severity_colors.get(alert.severity, "#3b82f6")
    analysis = alert.analysis
    probability = analysis.landslide_probability or 0
    if probability <= 1:
        probability *= 100
    probability = round(probability, 1)
    sent_at = alert.sent_at.strftime("%d %b %Y, %I:%M %p") if alert.sent_at else "Now"
    risk_level = (analysis.risk_level or "unknown").upper()
    location = alert.affected_district or analysis.location_name or "Kerala"
    alert_message = html.escape(build_alert_text(alert)).replace("\n", "<br>")

    return f"""
<!DOCTYPE html>
<html>
<head><meta charset="UTF-8"></head>
<body style="margin:0;padding:0;background:#f6f8fa;font-family:Arial,sans-serif;color:#1f2937">
  <div style="max-width:620px;margin:0 auto;background:#ffffff;border:1px solid #d0d7de">
    <div style="background:{color};padding:24px;color:#ffffff;text-align:center">
      <div style="font-size:24px;font-weight:700">Landslide {(alert.severity or "alert").upper()} Alert</div>
      <div style="font-size:13px;margin-top:6px">LandslideAI Early Warning System</div>
    </div>
    <div style="padding:24px">
      <p><strong>Location:</strong> {html.escape(location)}</p>
      <p><strong>Risk level:</strong> {html.escape(risk_level)}</p>
      <p><strong>Probability:</strong> {probability}%</p>
      <p><strong>Alert time:</strong> {html.escape(sent_at)}</p>
      <div style="border-left:4px solid {color};padding:12px;background:#f6f8fa;line-height:1.6">
        {alert_message}
      </div>
      <p style="margin-top:20px"><strong>Emergency numbers:</strong> 112, 1077, 108</p>
    </div>
  </div>
</body>
</html>
"""


def get_registered_phones_for_district(district: str) -> list:
    """Return normalized WhatsApp/mobile recipients for a district."""
    phones = []

    try:
        from .models import AlertSubscriber

        qs = AlertSubscriber.objects.filter(
            is_active=True,
            receive_sms=True,
        ).exclude(phone="")
        if district:
            qs = qs.filter(district__icontains=district) | AlertSubscriber.objects.filter(
                is_active=True,
                receive_sms=True,
                district="",
            ).exclude(phone="")
        phones.extend(qs.values_list("phone", flat=True).distinct())
    except Exception as exc:
        logger.debug("Subscriber phone query failed: %s", exc)

    phones.extend(getattr(settings, "ALERT_TEST_PHONES", []))
    normalized = []
    for phone in phones:
        phone = normalize_phone_number(phone)
        if phone and phone not in normalized:
            normalized.append(phone)

    logger.info("Mobile recipients for district %r: %s", district, normalized)
    return normalized


def get_registered_emails_for_district(district: str) -> list:
    """Return email recipients for a district plus staff/admin fallbacks."""
    emails = []

    try:
        from .models import AlertSubscriber

        qs = AlertSubscriber.objects.filter(is_active=True, receive_email=True).exclude(email="")
        if district:
            qs = qs.filter(district__icontains=district) | AlertSubscriber.objects.filter(
                is_active=True,
                receive_email=True,
                district="",
            ).exclude(email="")
        emails.extend(qs.values_list("email", flat=True).distinct())
    except Exception as exc:
        logger.debug("Subscriber email query failed: %s", exc)

    try:
        from django.contrib.auth.models import User

        emails.extend(
            User.objects.filter(is_staff=True)
            .exclude(email="")
            .values_list("email", flat=True)
        )
    except Exception as exc:
        logger.debug("Staff email query failed: %s", exc)

    emails.extend(getattr(settings, "ALERT_ADMIN_EMAILS", []))
    normalized = []
    for email in emails:
        email = (email or "").strip().lower()
        if email and "@" in email and email not in normalized:
            normalized.append(email)

    logger.info("Email recipients for district %r: %s", district, normalized)
    return normalized
