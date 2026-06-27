from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.contrib.auth.decorators import login_required
from django.urls import include, path
from django.views.generic import TemplateView

from alerts.views import (
    authority_login,
    forgot_password,
    government_register,
    reset_password_with_otp,
    verify_password_otp,
)

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/", include("predictions.urls")),
    path("api/", include("alerts.urls")),
    path("accounts/authority/login/", authority_login, name="authority-login"),
    path("accounts/authority/create/", government_register, name="authority-create"),
    path("accounts/register/", government_register, name="government-register"),
    path("accounts/forgot-password/", forgot_password, name="forgot-password"),
    path("accounts/verify-password-otp/", verify_password_otp, name="verify-password-otp"),
    path("accounts/reset-password-otp/", reset_password_with_otp, name="reset-password-with-otp"),
    path("accounts/", include("django.contrib.auth.urls")),
    path("", login_required(TemplateView.as_view(template_name="index.html")), name="home"),
] + static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
