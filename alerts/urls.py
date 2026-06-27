"""alerts/urls.py"""

from django.urls import path
from django.views.generic import TemplateView
from . import views


urlpatterns = [
    # ── Public APIs ──────────────────────────────────────────────────────────
    path('alerts/', views.PublicAlertListAPI.as_view(), name='alert-list'),
    path('alerts/area-map/', views.AreaWarningMapAPI.as_view(), name='area-warnings'),
    path('safety-instructions/', views.SafetyInstructionsAPI.as_view(), name='safety-instructions'),
    path('emergency-contacts/', views.EmergencyContactsAPI.as_view(), name='emergency-contacts'),
    path('shelters/', views.ShelterListAPI.as_view(), name='shelter-list'),
    path('shelters/<int:pk>/update/', views.ShelterUpdateAPI.as_view(), name='shelter-update'),

    # ── Subscriber registration ──────────────────────────────────────────────
    path('subscribe/', views.SubscribeAlertAPI.as_view(), name='alert-subscribe'),

    # ── Notification logs ────────────────────────────────────────────────────
    path('alerts/<int:pk>/logs/', views.NotificationLogAPI.as_view(), name='alert-logs'),

    # ── Test notifications ───────────────────────────────────────────────────
    path('test-notification/', views.TestNotificationAPI.as_view(), name='test-notification'),

    # ── Government HTML pages ────────────────────────────────────────────────
    path('govt/', views.government_dashboard, name='govt-dashboard'),
    path('govt/approve/<int:pk>/', views.approve_alert, name='approve-alert'),
    path('govt/reject/<int:pk>/', views.reject_alert, name='reject-alert'),

    # ── Public alert page ────────────────────────────────────────────────────
    path(
        'public-alerts/',
        TemplateView.as_view(template_name='alerts/public_alert.html'),
        name='public-alerts'
    ),
]