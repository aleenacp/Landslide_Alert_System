"""Views for public alerts, subscriptions, and government approval."""

import random
from datetime import datetime, timedelta

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import logout
from django.contrib.auth.hashers import check_password, make_password
from django.contrib.auth.decorators import login_required, user_passes_test
from django.contrib.auth.models import User
from django.core.mail import send_mail
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse_lazy
from django.utils import timezone
from django.contrib.auth.views import LoginView
from django.views.decorators.http import require_POST

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView
from django.contrib.auth import login as auth_login

from .models import (
    AlertNotificationLog,
    AlertSubscriber,
    EmergencyContact,
    GovernmentApproval,
    PublicAlert,
    SafetyInstruction,
    Shelter,
)
from .forms import (
    GovernmentAuthorityAuthenticationForm,
    GovernmentRegistrationForm,
    PasswordRecoveryOTPForm,
    PasswordRecoveryRequestForm,
    PasswordRecoverySetPasswordForm,
)
from .tasks import send_alert_notifications


OTP_SESSION_KEY = "password_recovery_otp"
OTP_TTL_SECONDS = 10 * 60


def is_officer(user):
    """Allow staff/superuser access to government dashboard."""
    return user.is_staff or user.is_superuser


def _as_bool(value, default=False):
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


class GovernmentAuthorityLoginView(LoginView):
    """Dedicated login for government authority accounts."""

    authentication_form = GovernmentAuthorityAuthenticationForm
    template_name = "registration/authority_login.html"
    next_page = reverse_lazy("govt-dashboard")

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            if is_officer(request.user):
                return redirect(self.get_success_url())
            messages.error(request, "Please use a government authority account for this login.")
            logout(request)
        return super().dispatch(request, *args, **kwargs)


authority_login = GovernmentAuthorityLoginView.as_view()


def government_register(request):
    """Register a government authority account and send them to login."""
    if request.user.is_authenticated:
        if is_officer(request.user):
            return redirect("govt-dashboard")
        logout(request)

    if request.method == "POST":
        form = GovernmentRegistrationForm(request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, "Authority account created. Login with your username and password.")
            return redirect("authority-login")
    else:
        form = GovernmentRegistrationForm()

    return render(request, "registration/auth_register.html", {"form": form})


def forgot_password(request):
    """Send a one-time password to an authority account email."""
    if request.method == "POST":
        form = PasswordRecoveryRequestForm(request.POST)
        if form.is_valid():
            user = form.user
            otp = f"{random.randint(0, 999999):06d}"
            request.session[OTP_SESSION_KEY] = {
                "user_id": user.id,
                "otp_hash": make_password(otp),
                "expires_at": (timezone.now() + timedelta(seconds=OTP_TTL_SECONDS)).isoformat(),
                "verified": False,
            }
            request.session.modified = True

            email_sent = _send_password_recovery_otp(user.email, otp)
            if email_sent:
                messages.success(request, "OTP sent to the authority email.")
            else:
                messages.warning(request, f"Email is not configured. Demo OTP: {otp}")
            return redirect("verify-password-otp")
    else:
        form = PasswordRecoveryRequestForm()

    return render(request, "registration/forgot_password.html", {"form": form})


def verify_password_otp(request):
    """Verify the OTP before allowing password reset."""
    otp_state = request.session.get(OTP_SESSION_KEY)
    if not _otp_state_is_valid(otp_state):
        messages.error(request, "OTP expired or missing. Please request a new OTP.")
        request.session.pop(OTP_SESSION_KEY, None)
        return redirect("forgot-password")

    if request.method == "POST":
        form = PasswordRecoveryOTPForm(request.POST)
        if form.is_valid():
            if check_password(form.cleaned_data["otp"], otp_state["otp_hash"]):
                otp_state["verified"] = True
                request.session[OTP_SESSION_KEY] = otp_state
                request.session.modified = True
                return redirect("reset-password-with-otp")
            form.add_error("otp", "Invalid OTP.")
    else:
        form = PasswordRecoveryOTPForm()

    return render(request, "registration/verify_password_otp.html", {"form": form})


def reset_password_with_otp(request):
    """Set a new password after OTP verification."""
    otp_state = request.session.get(OTP_SESSION_KEY)
    if not _otp_state_is_valid(otp_state) or not otp_state.get("verified"):
        messages.error(request, "Please verify the OTP before changing your password.")
        return redirect("forgot-password")

    user = get_object_or_404(User, pk=otp_state["user_id"], is_active=True)
    if request.method == "POST":
        form = PasswordRecoverySetPasswordForm(user, request.POST)
        if form.is_valid():
            form.save()
            request.session.pop(OTP_SESSION_KEY, None)
            messages.success(request, "Password changed successfully. Please login.")
            return redirect("authority-login")
    else:
        form = PasswordRecoverySetPasswordForm(user)

    return render(request, "registration/reset_password_with_otp.html", {"form": form})


def _send_password_recovery_otp(email, otp):
    if not getattr(settings, "EMAIL_HOST_USER", ""):
        return False

    try:
        sent = send_mail(
            "LandslideAI password recovery OTP",
            f"Your LandslideAI password recovery OTP is {otp}. It expires in 10 minutes.",
            getattr(settings, "DEFAULT_FROM_EMAIL", None),
            [email],
            fail_silently=True,
        )
        return sent > 0
    except Exception:
        return False


def _otp_state_is_valid(otp_state):
    if not otp_state:
        return False
    expires_at = otp_state.get("expires_at")
    if not expires_at:
        return False
    try:
        expires = datetime.fromisoformat(expires_at)
    except ValueError:
        return False
    return timezone.now() <= expires


class PublicAlertListAPI(APIView):
    """GET /api/alerts/"""

    def get(self, request):
        alerts = PublicAlert.objects.filter(status="approved").order_by("-created_at")[:20]
        data = []

        for alert in alerts:
            analysis = alert.analysis
            data.append({
                "id": alert.id,
                "severity": alert.severity,
                "affected_district": alert.affected_district,
                "affected_ward": alert.affected_ward,
                "message_english": alert.message_english,
                "message_malayalam": alert.message_malayalam,
                "sent_at": alert.sent_at.isoformat() if alert.sent_at else None,
                "probability": analysis.landslide_probability if analysis else None,
                "risk_level": analysis.risk_level if analysis else None,
                "latitude": analysis.latitude if analysis else None,
                "longitude": analysis.longitude if analysis else None,
            })

        return Response(data)


class AreaWarningMapAPI(APIView):
    """GET /api/alerts/area-map/"""

    def get(self, request):
        from predictions.models import LandslideAnalysis

        analyses = LandslideAnalysis.objects.filter(
            status="completed",
            latitude__isnull=False,
            longitude__isnull=False,
        ).order_by("-created_at")[:50]

        features = []
        for analysis in analyses:
            has_alert = hasattr(analysis, "public_alert")
            features.append({
                "type": "Feature",
                "geometry": {
                    "type": "Point",
                    "coordinates": [analysis.longitude, analysis.latitude],
                },
                "properties": {
                    "id": analysis.id,
                    "location": analysis.location_name,
                    "risk_level": analysis.risk_level,
                    "probability": analysis.landslide_probability,
                    "date": analysis.created_at.strftime("%Y-%m-%d %H:%M"),
                    "has_alert": has_alert,
                    "alert_status": analysis.public_alert.status if has_alert else None,
                },
            })

        return Response({"type": "FeatureCollection", "features": features})


class SafetyInstructionsAPI(APIView):
    """GET /api/safety-instructions/?severity=high"""

    def get(self, request):
        severity = request.query_params.get("severity", "all")
        severity_order = ["all", "moderate", "high", "critical"]

        if severity in severity_order:
            relevant_severities = severity_order[:severity_order.index(severity) + 1]
        else:
            relevant_severities = severity_order

        instructions = SafetyInstruction.objects.filter(
            is_active=True,
            severity__in=relevant_severities,
        )

        return Response([
            {
                "id": item.id,
                "icon": item.icon,
                "category": item.category,
                "title_en": item.title_en,
                "title_ml": item.title_ml,
                "body_en": item.body_en,
                "body_ml": item.body_ml,
            }
            for item in instructions
        ])


class EmergencyContactsAPI(APIView):
    """GET /api/emergency-contacts/?district=Wayanad"""

    def get(self, request):
        district = request.query_params.get("district", "")
        contacts = EmergencyContact.objects.filter(is_active=True)

        if district:
            district_contacts = contacts.filter(district__icontains=district)
            general_contacts = contacts.filter(district="")
            contacts = district_contacts | general_contacts

        return Response([
            {
                "id": contact.id,
                "name": contact.name,
                "category": contact.category,
                "phone": contact.phone,
                "alt_phone": contact.alt_phone,
                "email": contact.email,
                "district": contact.district,
            }
            for contact in contacts.distinct()
        ])


class ShelterListAPI(APIView):
    """GET /api/shelters/"""

    def get(self, request):
        return Response([
            {
                "id": shelter.id,
                "name": shelter.name,
                "address": shelter.address,
                "district": shelter.district,
                "latitude": shelter.latitude,
                "longitude": shelter.longitude,
                "capacity": shelter.capacity,
                "current_occupancy": shelter.current_occupancy,
                "available_capacity": shelter.available_capacity,
                "occupancy_percent": shelter.occupancy_percent,
                "has_food": shelter.has_food,
                "has_medical": shelter.has_medical,
                "contact_name": shelter.contact_name,
                "contact_phone": shelter.contact_phone,
            }
            for shelter in Shelter.objects.filter(is_open=True)
        ])


class ShelterUpdateAPI(APIView):
    """POST /api/shelters/<pk>/update/"""

    def post(self, request, pk):
        shelter = get_object_or_404(Shelter, pk=pk)
        occupancy = request.data.get("current_occupancy")
        is_open = request.data.get("is_open")

        if occupancy is not None:
            shelter.current_occupancy = int(occupancy)

        if is_open is not None:
            if isinstance(is_open, bool):
                shelter.is_open = is_open
            else:
                shelter.is_open = str(is_open).lower() in ["true", "1", "yes", "open"]

        shelter.save()
        return Response({
            "status": "updated",
            "id": shelter.id,
            "current_occupancy": shelter.current_occupancy,
            "is_open": shelter.is_open,
        })


class SubscribeAlertAPI(APIView):
    """GET/POST /api/subscribe/"""

    def get(self, request):
        return Response({
            "status": "success",
            "message": "Subscribe Alert API is working.",
            "subscriber_count": AlertSubscriber.objects.filter(is_active=True).count(),
            "required_post_fields": {
                "name": "Your name",
                "email": "your@email.com",
                "phone": "+919876543210",
                "district": "Wayanad",
                "receive_email": True,
                "receive_sms": True,
            },
        })

    def post(self, request):
        name = str(request.data.get("name", "")).strip()
        email = str(request.data.get("email", "")).strip().lower()
        phone = str(request.data.get("phone", "")).strip()
        district = str(request.data.get("district", "")).strip()
        receive_email = _as_bool(request.data.get("receive_email"), default=bool(email))
        receive_sms = _as_bool(request.data.get("receive_sms"), default=bool(phone))
        if phone:
            from .notifications import normalize_phone_number
            phone = normalize_phone_number(phone)

        error = self._validate_subscription(name, email, phone, receive_email, receive_sms)
        if error:
            return Response({"status": "error", "message": error}, status=status.HTTP_400_BAD_REQUEST)

        lookup = {"email": email} if email else {"phone": phone}
        subscriber, created = AlertSubscriber.objects.update_or_create(
            **lookup,
            defaults={
                "name": name,
                "email": email,
                "phone": phone,
                "district": district,
                "receive_email": receive_email,
                "receive_sms": receive_sms,
                "is_active": True,
            },
        )

        return Response({
            "status": "created" if created else "updated",
            "message": "Alert subscription saved successfully.",
            "subscriber": {
                "id": subscriber.id,
                "name": subscriber.name,
                "email": subscriber.email,
                "phone": subscriber.phone,
                "district": subscriber.district,
                "receive_email": subscriber.receive_email,
                "receive_sms": subscriber.receive_sms,
                "is_active": subscriber.is_active,
                "subscribed_at": subscriber.subscribed_at.isoformat(),
            },
            "subscriber_count": AlertSubscriber.objects.filter(is_active=True).count(),
        }, status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)

    def _validate_subscription(self, name, email, phone, receive_email, receive_sms):
        if not name:
            return "Name is required."
        if not email and not phone:
            return "Enter an email address or phone number."
        if receive_email and not email:
            return "Email address is required for email alerts."
        if receive_sms and not phone:
            return "Phone number is required for WhatsApp alerts."
        if email:
            try:
                validate_email(email)
            except ValidationError:
                return "Enter a valid email address."
        if phone and (not phone.startswith("+") or len(phone) < 11):
            return "Enter a valid mobile number, for example 9876543210 or +919876543210."
        return ""


class NotificationLogAPI(APIView):
    """GET /api/alerts/<pk>/logs/"""

    def get(self, request, pk):
        alert = get_object_or_404(PublicAlert, pk=pk)
        logs = AlertNotificationLog.objects.filter(alert=alert).order_by("-sent_at")

        return Response({
            "status": "success",
            "alert_id": alert.id,
            "logs": [
                {
                    "id": log.id,
                    "channel": log.channel,
                    "recipient": log.recipient,
                    "status": log.status,
                    "error_msg": log.error_msg,
                    "sent_at": log.sent_at.isoformat(),
                }
                for log in logs
            ],
            "summary": {
                "sms_sent": logs.filter(channel="sms", status="sent").count(),
                "sms_failed": logs.filter(channel="sms", status="failed").count(),
                "whatsapp_sent": logs.filter(channel="whatsapp", status="sent").count(),
                "whatsapp_failed": logs.filter(channel="whatsapp", status="failed").count(),
                "email_sent": logs.filter(channel="email", status="sent").count(),
                "email_failed": logs.filter(channel="email", status="failed").count(),
            },
        })


class TestNotificationAPI(APIView):
    """GET/POST /api/test-notification/"""

    def get(self, request):
        return Response({"status": "success", "message": "Test notification API is working."})

    def post(self, request):
        alert_id = request.data.get("alert_id")

        if not alert_id:
            email = str(request.data.get("email", "")).strip()
            phone = str(request.data.get("phone", "")).strip()
            if not email and not phone:
                return Response({
                    "status": "error",
                    "message": "Provide email or phone for a test notification, or provide alert_id.",
                }, status=status.HTTP_400_BAD_REQUEST)
            return Response({
                "status": "success",
                "message": "Test endpoint is available. Create or approve an alert to send notifications.",
                "result": {
                    "email": email,
                    "phone": phone,
                    "sent": False,
                },
            })

        alert = get_object_or_404(PublicAlert, pk=alert_id)
        result = send_alert_notifications(alert.id)
        return Response({
            "status": "success",
            "message": "Notification send attempted.",
            "alert_id": alert.id,
            "result": result,
        })


def authority_login(request):
    """Hardcoded authority login: ONLY Govt / Govt123 is accepted."""
    if request.user.is_authenticated and is_officer(request.user):
        return redirect("govt-dashboard")

    error = None
    if request.method == "POST":
        username = request.POST.get("username", "")
        password = request.POST.get("password", "")

        if username == "Govt" and password == "Govt123":
            user, _ = User.objects.get_or_create(
                username="Govt",
                defaults={"is_staff": True},
            )
            if not user.is_staff:
                user.is_staff = True
                user.save()
            auth_login(request, user)
            return redirect("govt-dashboard")   # ← this is the actual redirect
        else:
            error = True

    return render(request, "registration/authority_login.html", {"form_errors": error})


@login_required(login_url="authority-login")
@user_passes_test(is_officer, login_url="authority-login")
def government_dashboard(request):
    pending_alerts = PublicAlert.objects.filter(status="pending").order_by("-created_at")
    approved_alerts = PublicAlert.objects.filter(status="approved").order_by("-created_at")[:10]
    rejected_alerts = PublicAlert.objects.filter(status="rejected").order_by("-created_at")[:5]

    return render(request, "alerts/govt_dashboard.html", {
        "pending_alerts": pending_alerts,
        "approved_alerts": approved_alerts,
        "rejected_alerts": rejected_alerts,
        "total_shelters": Shelter.objects.count(),
        "open_shelters": Shelter.objects.filter(is_open=True).count(),
    })


@login_required(login_url="authority-login")
@user_passes_test(is_officer, login_url="authority-login")
@require_POST
def approve_alert(request, pk):
    alert = get_object_or_404(PublicAlert, pk=pk)
    notes = request.POST.get("notes", "")

    GovernmentApproval.objects.create(
        alert=alert,
        officer=request.user,
        action="approved",
        notes=notes,
    )

    alert.status = "approved"
    alert.sent_at = timezone.now()
    alert.save()

    send_alert_notifications(alert.id)
    return redirect("govt-dashboard")


@login_required(login_url="authority-login")
@user_passes_test(is_officer, login_url="authority-login")
@require_POST
def reject_alert(request, pk):
    alert = get_object_or_404(PublicAlert, pk=pk)
    notes = request.POST.get("notes", "")

    GovernmentApproval.objects.create(
        alert=alert,
        officer=request.user,
        action="rejected",
        notes=notes,
    )

    alert.status = "rejected"
    alert.save()
    return redirect("govt-dashboard")
