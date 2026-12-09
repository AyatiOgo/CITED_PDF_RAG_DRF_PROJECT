from rest_framework.test import APITestCase

from accounts.models import User

PASSWORD = "a-Strong-pass-123"


class AuthApiTests(APITestCase):
    def register(self, **overrides):
        data = {"username": "ada", "email": "ada@example.com", "password": PASSWORD}
        data.update(overrides)
        return self.client.post("/api/auth/register/", data, format="json")

    def test_register_creates_user_and_returns_tokens(self):
        response = self.register(email="Ada@Example.com")

        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data["user"]["username"], "ada")
        self.assertEqual(response.data["user"]["email"], "ada@example.com")
        self.assertIn("access", response.data["tokens"])
        self.assertIn("refresh", response.data["tokens"])
        self.assertNotIn("password", response.data["user"])
        self.assertTrue(User.objects.get(username="ada").check_password(PASSWORD))

    def test_register_rejects_duplicate_email_and_weak_password(self):
        self.register()
        duplicate = self.register(username="other", email="ADA@example.com")
        weak = self.register(username="bob", email="bob@example.com", password="123")

        self.assertEqual(duplicate.status_code, 400)
        self.assertIn("email", duplicate.data)
        self.assertEqual(weak.status_code, 400)

    def test_login_with_username_or_email(self):
        self.register()

        by_username = self.client.post(
            "/api/auth/login/", {"username": "ada", "password": PASSWORD}, format="json"
        )
        by_email = self.client.post(
            "/api/auth/login/",
            {"username": "ADA@example.com", "password": PASSWORD},
            format="json",
        )

        self.assertEqual(by_username.status_code, 200, by_username.data)
        self.assertEqual(by_email.status_code, 200, by_email.data)
        self.assertIn("access", by_email.data["tokens"])

    def test_login_rejects_wrong_password(self):
        self.register()
        response = self.client.post(
            "/api/auth/login/", {"username": "ada", "password": "wrong"}, format="json"
        )
        self.assertEqual(response.status_code, 400)

    def test_me_requires_token(self):
        tokens = self.register().data["tokens"]

        self.assertEqual(self.client.get("/api/auth/me/").status_code, 401)

        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {tokens['access']}")
        response = self.client.get("/api/auth/me/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["username"], "ada")

    def test_refresh_then_logout_revokes_refresh_token(self):
        tokens = self.register().data["tokens"]

        refreshed = self.client.post(
            "/api/auth/token/refresh/", {"refresh": tokens["refresh"]}, format="json"
        )
        self.assertEqual(refreshed.status_code, 200, refreshed.data)
        new_refresh = refreshed.data["refresh"]

        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {refreshed.data['access']}")
        logout = self.client.post(
            "/api/auth/logout/", {"refresh": new_refresh}, format="json"
        )
        self.assertEqual(logout.status_code, 204)

        reuse = self.client.post(
            "/api/auth/token/refresh/", {"refresh": new_refresh}, format="json"
        )
        self.assertEqual(reuse.status_code, 401)
