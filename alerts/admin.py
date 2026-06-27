"""alerts/admin.py — complete replacement"""
from django.contrib import admin
from django.utils.html import format_html
from .models import (PublicAlert, GovernmentApproval, SafetyInstruction,
                     EmergencyContact, Shelter, AlertSubscriber,
                     AlertNotificationLog)


@admin.register(PublicAlert)
class PublicAlertAdmin(admin.ModelAdmin):
    list_display  = ['id', 'severity_badge', 'status', 'affected_district',
                     'sms_sent_count', 'email_sent_count', 'created_at']
    list_filter   = ['severity', 'status']
    search_fields = ['affected_district', 'affected_ward']
    readonly_fields = ['created_at', 'sent_at', 'sms_sent_count',
                       'email_sent_count', 'push_sent_count']

    def severity_badge(self, obj):
        colors = {'watch':'#f59e0b','warning':'#ef4444',
                  'evacuate':'#8b5cf6','all_clear':'#22c55e'}
        c = colors.get(obj.severity, '#6b7280')
        return format_html(
            '<span style="background:{};color:#fff;padding:2px 8px;'
            'border-radius:10px;font-size:11px;font-weight:600">{}</span>',
            c, obj.severity.upper()
        )
    severity_badge.short_description = 'Severity'


@admin.register(GovernmentApproval)
class GovernmentApprovalAdmin(admin.ModelAdmin):
    list_display = ['id', 'alert', 'officer', 'action', 'notes', 'timestamp']
    list_filter  = ['action']
    readonly_fields = ['timestamp']


@admin.register(SafetyInstruction)
class SafetyInstructionAdmin(admin.ModelAdmin):
    list_display  = ['title_en', 'icon', 'severity', 'category', 'is_active', 'order']
    list_filter   = ['severity', 'category', 'is_active']
    list_editable = ['order', 'is_active']
    search_fields = ['title_en', 'title_ml']


@admin.register(EmergencyContact)
class EmergencyContactAdmin(admin.ModelAdmin):
    list_display  = ['name', 'category', 'phone', 'alt_phone', 'district', 'is_active']
    list_filter   = ['category', 'district', 'is_active']
    list_editable = ['is_active']
    search_fields = ['name', 'phone', 'district']


@admin.register(Shelter)
class ShelterAdmin(admin.ModelAdmin):
    list_display  = ['name', 'district', 'capacity', 'current_occupancy',
                     'available_capacity_display', 'is_open', 'has_food',
                     'has_medical', 'last_updated']
    list_filter   = ['district', 'is_open', 'has_food', 'has_medical']
    list_editable = ['is_open', 'current_occupancy']
    search_fields = ['name', 'district', 'address']

    def available_capacity_display(self, obj):
        pct = obj.occupancy_percent
        color = '#ef4444' if pct > 80 else '#22c55e'
        return format_html(
            '<span style="color:{}">{} free ({}%)</span>',
            color, obj.available_capacity, pct
        )
    available_capacity_display.short_description = 'Available'


@admin.register(AlertSubscriber)
class AlertSubscriberAdmin(admin.ModelAdmin):
    list_display  = ['name', 'email', 'phone', 'district',
                     'receive_email', 'receive_sms', 'is_active', 'subscribed_at']
    list_filter   = ['district', 'receive_email', 'receive_sms', 'is_active']
    list_editable = ['is_active', 'receive_email', 'receive_sms']
    search_fields = ['name', 'email', 'phone', 'district']
    readonly_fields = ['subscribed_at']


@admin.register(AlertNotificationLog)
class AlertNotificationLogAdmin(admin.ModelAdmin):
    list_display = ['alert', 'channel', 'recipient', 'status_badge', 'sent_at']
    list_filter  = ['channel', 'status']
    search_fields = ['recipient']
    readonly_fields = ['alert', 'channel', 'recipient', 'status', 'error_msg', 'sent_at']

    def status_badge(self, obj):
        color = '#22c55e' if obj.status == 'sent' else '#ef4444'
        return format_html(
            '<span style="color:{};font-weight:600">{}</span>',
            color, obj.status.upper()
        )
    status_badge.short_description = 'Status'

    def has_add_permission(self, request):
        return False