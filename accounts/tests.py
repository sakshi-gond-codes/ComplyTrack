from django.urls import reverse

from core.testing import PASSWORD, ComplyTrackTestCase


class AuthenticationTests(ComplyTrackTestCase):
    def test_login_page_renders(self):
        response = self.client.get(reverse("login"))
        self.assertContains(response, "Sign in")

    def test_login_with_correct_password(self):
        response = self.client.post(reverse("login"), {"username": "t_analyst", "password": PASSWORD})
        self.assertRedirects(response, reverse("core:dashboard"))

    def test_login_with_wrong_password_shows_error(self):
        response = self.client.post(reverse("login"), {"username": "t_analyst", "password": "wrong"})
        self.assertContains(response, "Incorrect username or password")

    def test_passwords_are_hashed(self):
        self.assertNotEqual(self.analyst.password, PASSWORD)
        self.assertTrue(self.analyst.password.startswith(("pbkdf2_", "argon2", "bcrypt", "scrypt")))

    def test_anonymous_redirected_to_login(self):
        response = self.client.get(reverse("core:dashboard"))
        self.assertRedirects(response, reverse("login") + "?next=/")

    def test_logout(self):
        self.login(self.analyst)
        response = self.client.post(reverse("logout"))
        self.assertRedirects(response, reverse("login"))

    def test_inactive_user_cannot_log_in(self):
        self.viewer.is_active = False
        self.viewer.save()
        response = self.client.post(reverse("login"), {"username": "t_viewer", "password": PASSWORD})
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_profile_update_and_password_change(self):
        self.login(self.analyst)
        response = self.client.post(reverse("accounts:profile"), {
            "form": "profile", "first_name": "Updated", "last_name": "Name",
            "email": "new@test.example", "job_title": "Analyst", "phone": "123",
        }, follow=True)
        self.assertContains(response, "Your profile was updated")
        self.analyst.refresh_from_db()
        self.assertEqual(self.analyst.first_name, "Updated")

        response = self.client.post(reverse("accounts:profile"), {
            "form": "password", "old_password": PASSWORD,
            "new_password1": "Another@Pass987", "new_password2": "Another@Pass987",
        }, follow=True)
        self.assertContains(response, "Your password was changed")
        self.analyst.refresh_from_db()
        self.assertTrue(self.analyst.check_password("Another@Pass987"))


class UserManagementTests(ComplyTrackTestCase):
    def test_admin_creates_user(self):
        self.login(self.admin)
        response = self.client.post(reverse("accounts:user_create"), {
            "username": "newanalyst", "first_name": "New", "last_name": "Analyst",
            "email": "new@test.example", "role": "analyst", "is_active": "on",
            "password1": "Strong@Pass123", "password2": "Strong@Pass123",
        })
        self.assertRedirects(response, reverse("accounts:user_list"))

    def test_analyst_and_viewer_cannot_manage_users(self):
        for user in (self.analyst, self.viewer):
            self.login(user)
            self.assertEqual(self.client.get(reverse("accounts:user_list")).status_code, 403)
            self.assertEqual(self.client.post(reverse("accounts:user_create"), {}).status_code, 403)

    def test_admin_cannot_demote_self(self):
        self.login(self.admin)
        self.client.post(reverse("accounts:user_edit", args=[self.admin.pk]), {
            "first_name": "Test", "last_name": "Admin", "email": "", "role": "viewer", "is_active": "",
        })
        self.admin.refresh_from_db()
        self.assertEqual(self.admin.role, "admin")
        self.assertTrue(self.admin.is_active)

    def test_friendly_403_page(self):
        self.login(self.viewer)
        response = self.client.get(reverse("accounts:user_list"))
        self.assertContains(response, "Access denied", status_code=403)
        self.assertContains(response, "Only Admin users", status_code=403)
