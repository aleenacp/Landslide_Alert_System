"""Create pending public alerts when a prediction is risky enough."""

from django.db.models.signals import post_save
from django.dispatch import receiver

from predictions.models import LandslideAnalysis
from .models import PublicAlert


SEVERITY_MAP = {
    "moderate": "watch",
    "high": "warning",
    "critical": "evacuate",
}


@receiver(post_save, sender=LandslideAnalysis)
def create_alert_on_high_risk(sender, instance, created, **kwargs):
    """Auto-generate one pending PublicAlert for moderate/high/critical predictions."""
    if instance.status != "completed":
        return
    if instance.risk_level not in SEVERITY_MAP:
        return
    if PublicAlert.objects.filter(analysis=instance).exists():
        return

    severity = SEVERITY_MAP[instance.risk_level]
    probability = instance.landslide_probability or 0
    if probability <= 1:
        probability *= 100
    probability = round(probability, 1)
    location = instance.location_name or "Unknown location"
    risk_level = instance.risk_level.upper()

    msg_en = (
        f"LANDSLIDE {severity.upper()} ALERT\n"
        f"Location: {location}\n"
        f"Risk level: {risk_level}\n"
        f"Probability: {probability}%\n"
        f"Action: Follow official safety instructions and move to a designated shelter if advised.\n"
        f"Emergency numbers: 112, 1077, 108"
    )

    PublicAlert.objects.create(
        analysis=instance,
        severity=severity,
        status="pending",
        affected_district=location,
        message_english=msg_en,
        message_malayalam="",
    )
