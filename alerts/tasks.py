"""Safe notification task for approved public alerts."""

import logging

from django.db import transaction

from .models import AlertNotificationLog, PublicAlert
from .notifications import (
    build_alert_text,
    build_html_alert_email,
    get_registered_emails_for_district,
    get_registered_phones_for_district,
    send_alert_email,
    send_whatsapp_with_error,
)

logger = logging.getLogger(__name__)

try:
    from celery import shared_task
except ImportError:
    def shared_task(func):
        return func


@shared_task
def send_alert_notifications(alert_id):
    """Attempt alert delivery without requiring Celery, Redis, Twilio, or SMTP."""
    try:
        alert = PublicAlert.objects.select_related("analysis").get(pk=alert_id)
    except PublicAlert.DoesNotExist:
        return {"status": "skipped", "error": f"Alert {alert_id} was not found."}
    except Exception as exc:
        logger.exception("Could not load alert %s", alert_id)
        return {"status": "failed", "error": str(exc)}

    result = {"status": "completed", "email_sent": 0, "whatsapp_sent": 0, "failed": 0}

    try:
        message = build_alert_text(alert)
        district = alert.affected_district

        email_recipients = get_registered_emails_for_district(district)
        if email_recipients:
            sent_count = send_alert_email(
                email_recipients,
                f"Landslide {alert.severity.title()} Alert",
                message,
                build_html_alert_email(alert),
            )
            email_status = "sent" if sent_count else "failed"
            email_error = "" if sent_count else "Email backend unavailable or rejected the message."
            AlertNotificationLog.objects.bulk_create([
                AlertNotificationLog(
                    alert=alert,
                    channel="email",
                    recipient=email,
                    status=email_status,
                    error_msg=email_error,
                )
                for email in email_recipients
            ])
            result["email_sent"] = sent_count
            result["failed"] += max(0, len(email_recipients) - sent_count)

        phones = get_registered_phones_for_district(district)
        for phone in phones:
            sent, error = send_whatsapp_with_error(phone, message)
            AlertNotificationLog.objects.create(
                alert=alert,
                channel="whatsapp",
                recipient=phone,
                status="sent" if sent else "failed",
                error_msg=error,
            )
            result["whatsapp_sent"] += int(sent)
            result["failed"] += int(not sent)

        with transaction.atomic():
            alert.sms_sent_count = result["whatsapp_sent"]
            alert.email_sent_count = result["email_sent"]
            alert.save(update_fields=["sms_sent_count", "email_sent_count"])
    except Exception as exc:
        logger.exception("Notification delivery failed for alert %s", alert_id)
        result["status"] = "failed"
        result["error"] = str(exc)

    return result
