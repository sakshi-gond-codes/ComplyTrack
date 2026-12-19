from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    """One business role per user. Roles are checked on the server for every action."""

    class Role(models.TextChoices):
        ADMIN = "admin", "Admin"
        ANALYST = "analyst", "Compliance Analyst"
        VIEWER = "viewer", "Viewer"

    role = models.CharField(max_length=20, choices=Role.choices, default=Role.VIEWER)

    @property
    def is_admin_role(self):
        return self.is_superuser or self.role == self.Role.ADMIN

    @property
    def can_edit(self):
        return self.is_admin_role or self.role == self.Role.ANALYST

    @property
    def display_name(self):
        return self.get_full_name() or self.username
