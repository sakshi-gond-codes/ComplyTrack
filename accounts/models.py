from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    """Custom user with a single business role."""

    ROLE_ADMIN = "admin"
    ROLE_ANALYST = "analyst"
    ROLE_VIEWER = "viewer"

    ROLE_CHOICES = [
        (ROLE_ADMIN, "Admin"),
        (ROLE_ANALYST, "Compliance Analyst"),
        (ROLE_VIEWER, "Viewer"),
    ]

    role = models.CharField(max_length=20, choices=ROLE_CHOICES, default=ROLE_VIEWER)
    job_title = models.CharField(max_length=100, blank=True)
    phone = models.CharField(max_length=30, blank=True)

    class Meta:
        ordering = ["first_name", "last_name", "username"]

    def __str__(self):
        return self.get_full_name() or self.username

    # Role helpers ---------------------------------------------------------

    @property
    def is_admin_role(self):
        return self.is_active and (self.is_superuser or self.role == self.ROLE_ADMIN)

    @property
    def is_analyst_role(self):
        return self.is_active and self.role == self.ROLE_ANALYST and not self.is_superuser

    @property
    def is_viewer_role(self):
        return self.is_active and not self.is_admin_role and not self.is_analyst_role

    @property
    def role_label(self):
        return "Admin" if self.is_admin_role else self.get_role_display()

    @property
    def role_badge(self):
        return {"Admin": "danger", "Compliance Analyst": "primary"}.get(self.role_label, "secondary")

    @property
    def initials(self):
        name = self.get_full_name() or self.username
        parts = [p for p in name.split() if p]
        return "".join(p[0] for p in parts[:2]).upper() or "?"
