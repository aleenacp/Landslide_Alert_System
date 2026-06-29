from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse


class AuthorityAuthTests(TestCase):
    def test_authority_login_authenticates_govt_credentials(self):
        response = self.client.post(
            reverse("authority-login"),
            {"username": "govt", "password": "govt1234"},
            follow=True,
        )

        self.assertRedirects(response, reverse("govt-dashboard"))
        self.assertTrue(response.wsgi_request.user.is_authenticated)
        self.assertEqual(response.wsgi_request.user.username, "govt")

    def test_government_login_only_accepts_default_credentials(self):
        invalid_response = self.client.post(
            reverse("authority-login"),
            {"username": "demo_authority", "password": "StrongPass123!"},
            follow=True,
        )

        self.assertContains(invalid_response, "Only the government login credentials are allowed for this portal.")
        self.assertFalse(invalid_response.wsgi_request.user.is_authenticated)

        valid_response = self.client.post(
            reverse("authority-login"),
            {"username": "govt", "password": "govt1234"},
            follow=True,
        )

        self.assertRedirects(valid_response, reverse("govt-dashboard"))
        self.assertTrue(valid_response.wsgi_request.user.is_authenticated)
        self.assertEqual(valid_response.wsgi_request.user.username, "govt")

    def test_authority_registration_form_renders_required_fields(self):
        response = self.client.get(reverse("government-register"))

        self.assertContains(response, 'name="full_name"')
        self.assertContains(response, 'name="email"')
        self.assertContains(response, 'name="authority_code"')
