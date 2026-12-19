from django.conf import settings
from django.db import models
from django.urls import reverse


class Company(models.Model):
    STATUS_ACTIVE = "active"
    STATUS_INACTIVE = "inactive"
    STATUS_SUSPENDED = "suspended"

    STATUS_CHOICES = [
        (STATUS_ACTIVE, "Active"),
        (STATUS_INACTIVE, "Inactive"),
        (STATUS_SUSPENDED, "Suspended"),
    ]

    INDUSTRY_CHOICES = [
        ("banking", "Banking & Finance"),
        ("fintech", "Fintech"),
        ("healthcare", "Healthcare"),
        ("logistics", "Logistics"),
        ("manufacturing", "Manufacturing"),
        ("retail", "Retail & E-commerce"),
        ("technology", "Technology"),
        ("telecom", "Telecom"),
        ("energy", "Energy"),
        ("education", "Education"),
        ("other", "Other"),
    ]

    name = models.CharField(max_length=200)
    registration_number = models.CharField(
        max_length=50,
        unique=True,
        help_text="Unique registration / incorporation number.",
    )
    industry = models.CharField(max_length=30, choices=INDUSTRY_CHOICES, default="other")
    country = models.CharField(max_length=100)
    state = models.CharField("State / region", max_length=100, blank=True)
    contact_person = models.CharField(max_length=150, blank=True)
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=30, blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_ACTIVE)
    assigned_analyst = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="assigned_companies",
        limit_choices_to={"role": "analyst", "is_active": True},
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_companies",
    )
    is_demo = models.BooleanField(default=False, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "companies"
        indexes = [
            models.Index(fields=["status"]),
            models.Index(fields=["industry"]),
        ]

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        self.registration_number = normalize_registration_number(self.registration_number)
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse("companies:detail", args=[self.pk])

    @property
    def status_badge(self):
        return {"active": "success", "inactive": "secondary", "suspended": "danger"}[self.status]


def normalize_registration_number(value):
    """'  abc-123 ' -> 'ABC-123' so duplicates are detected reliably."""
    return " ".join((value or "").split()).upper()
