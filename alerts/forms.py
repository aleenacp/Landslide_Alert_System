from django import forms
from django.conf import settings
from django.contrib.auth.forms import AuthenticationForm, SetPasswordForm, UserCreationForm
from django.contrib.auth.models import User


class GovernmentRegistrationForm(UserCreationForm):
    full_name = forms.CharField(max_length=150)
    email = forms.EmailField()
    authority_code = forms.CharField(
        max_length=100,
        required=False,
        widget=forms.PasswordInput,
        help_text="Required only when GOVERNMENT_REGISTRATION_CODE is set.",
    )

    class Meta:
        model = User
        fields = ("username", "full_name", "email", "password1", "password2", "authority_code")

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("An account with this email already exists.")
        return email

    def clean_authority_code(self):
        code = self.cleaned_data.get("authority_code", "")
        required_code = getattr(settings, "GOVERNMENT_REGISTRATION_CODE", "")
        if required_code and code != required_code:
            raise forms.ValidationError("Invalid government registration code.")
        return code

    def save(self, commit=True):
        user = super().save(commit=False)
        full_name = self.cleaned_data["full_name"].strip()
        first_name, _, last_name = full_name.partition(" ")
        user.first_name = first_name
        user.last_name = last_name
        user.email = self.cleaned_data["email"]
        user.is_staff = True
        user.is_active = True
        if commit:
            user.save()
        return user


class GovernmentAuthorityAuthenticationForm(AuthenticationForm):
    error_messages = {
        **AuthenticationForm.error_messages,
        "not_authority": "This login is only for registered government authority accounts.",
        "invalid_govt_credentials": "Only the government login credentials are allowed for this portal.",
    }

    def clean(self):
        username = self.cleaned_data.get("username")
        password = self.cleaned_data.get("password")

        if not username or not password:
            return super().clean()

        normalized_username = username.strip().lower()
        if normalized_username == "govt":
            if password == "govt1234":
                user, created = User.objects.get_or_create(
                    username="govt",
                    defaults={"is_staff": True, "is_active": True},
                )
                if created or not user.check_password("govt1234"):
                    user.set_password("govt1234")
                    user.save(update_fields=["password", "is_staff", "is_active"])
                self.user_cache = user
                self.confirm_login_allowed(user)
                return self.cleaned_data

            raise forms.ValidationError(
                self.error_messages["invalid_govt_credentials"],
                code="invalid_govt_credentials",
            )

        raise forms.ValidationError(
            self.error_messages["invalid_govt_credentials"],
            code="invalid_govt_credentials",
        )

    def confirm_login_allowed(self, user):
        super().confirm_login_allowed(user)
        if not (user.is_staff or user.is_superuser):
            raise forms.ValidationError(
                self.error_messages["not_authority"],
                code="not_authority",
            )


class PasswordRecoveryRequestForm(forms.Form):
    email = forms.EmailField(label="Authority email")

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        user = User.objects.filter(email__iexact=email, is_active=True).first()
        if not user:
            raise forms.ValidationError("No active authority account was found with this email.")
        if not (user.is_staff or user.is_superuser):
            raise forms.ValidationError("Password recovery is available only for authority accounts.")
        self.user = user
        return email


class PasswordRecoveryOTPForm(forms.Form):
    otp = forms.CharField(
        label="OTP",
        min_length=6,
        max_length=6,
        widget=forms.TextInput(attrs={"autocomplete": "one-time-code", "inputmode": "numeric"}),
    )

    def clean_otp(self):
        otp = self.cleaned_data["otp"].strip()
        if not otp.isdigit():
            raise forms.ValidationError("Enter the 6 digit OTP.")
        return otp


class PasswordRecoverySetPasswordForm(SetPasswordForm):
    pass
