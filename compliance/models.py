import calendar
from datetime import date, timedelta
from pathlib import Path

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.urls import reverse
from django.utils import timezone

# ---------------------------------------------------------------------------
# Shared choices
# ---------------------------------------------------------------------------

FREQUENCY_ONE_TIME = "one_time"
FREQUENCY_MONTHLY = "monthly"
FREQUENCY_QUARTERLY = "quarterly"
FREQUENCY_HALF_YEARLY = "half_yearly"
FREQUENCY_YEARLY = "yearly"
FREQUENCY_CUSTOM = "custom"

FREQUENCY_CHOICES = [
    (FREQUENCY_ONE_TIME, "One time"),
    (FREQUENCY_MONTHLY, "Monthly"),
    (FREQUENCY_QUARTERLY, "Quarterly"),
    (FREQUENCY_HALF_YEARLY, "Half-yearly"),
    (FREQUENCY_YEARLY, "Yearly"),
    (FREQUENCY_CUSTOM, "Custom (days)"),
]

FREQUENCY_MONTHS = {
    FREQUENCY_MONTHLY: 1,
    FREQUENCY_QUARTERLY: 3,
    FREQUENCY_HALF_YEARLY: 6,
    FREQUENCY_YEARLY: 12,
}

DOCUMENT_TYPE_CHOICES = [
    ("certificate", "Registration certificate"),
    ("licence", "Licence"),
    ("filing_receipt", "Filing receipt"),
    ("kyc", "KYC document"),
    ("tax", "Tax document"),
    ("report", "Report"),
    ("financials", "Financial statements"),
    ("agreement", "Agreement"),
    ("other", "Other"),
]
DOCUMENT_TYPE_LABELS = dict(DOCUMENT_TYPE_CHOICES)


def today():
    return timezone.localdate()


def add_months(start, months):
    """Add calendar months, clamping the day (31 Jan + 1 month -> 28/29 Feb)."""
    month_index = start.month - 1 + months
    year = start.year + month_index // 12
    month = month_index % 12 + 1
    day = min(start.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


def next_date(start, frequency, custom_days=None):
    if frequency in FREQUENCY_MONTHS:
        return add_months(start, FREQUENCY_MONTHS[frequency])
    if frequency == FREQUENCY_CUSTOM and custom_days:
        return start + timedelta(days=int(custom_days))
    return None


# ---------------------------------------------------------------------------
# Activity types
# ---------------------------------------------------------------------------

class ActivityType(models.Model):
    CATEGORY_CHOICES = [
        ("registration", "Registration"),
        ("filing", "Statutory Filing"),
        ("licensing", "Licensing"),
        ("kyc", "KYC & Due Diligence"),
        ("tax", "Tax"),
        ("regulatory", "Regulatory Reporting"),
        ("verification", "Verification"),
        ("internal", "Internal Review"),
    ]

    name = models.CharField(max_length=150, unique=True)
    category = models.CharField(max_length=30, choices=CATEGORY_CHOICES)
    description = models.TextField(blank=True)
    default_frequency = models.CharField(
        max_length=20, choices=FREQUENCY_CHOICES, default=FREQUENCY_YEARLY
    )
    custom_frequency_days = models.PositiveIntegerField(
        null=True, blank=True, help_text="Only used when frequency is Custom."
    )
    default_reminder_days = models.PositiveIntegerField(
        default=7, help_text="Start reminding this many days before the due date."
    )
    required_document_types = models.JSONField(default=list, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name

    @property
    def required_document_labels(self):
        return [DOCUMENT_TYPE_LABELS.get(code, code) for code in self.required_document_types or []]


# ---------------------------------------------------------------------------
# Compliance activities
# ---------------------------------------------------------------------------

class ActivityQuerySet(models.QuerySet):
    """Deadline groups are *calculated* from dates - never stored as a status."""

    def open(self):
        return self.exclude(status__in=ComplianceActivity.CLOSED_STATUSES + [ComplianceActivity.STATUS_EXPIRED])

    def closed(self):
        return self.filter(status__in=ComplianceActivity.CLOSED_STATUSES)

    def overdue(self, on=None):
        return self.open().filter(due_date__lt=on or today())

    def due_today(self, on=None):
        return self.open().filter(due_date=on or today())

    def upcoming(self, days=None, on=None):
        on = on or today()
        days = settings.UPCOMING_DAYS if days is None else days
        return self.open().filter(due_date__gt=on, due_date__lte=on + timedelta(days=days))

    def expired(self):
        return self.filter(status=ComplianceActivity.STATUS_EXPIRED)

    def completed_between(self, start, end):
        return self.closed().filter(completion_date__gte=start, completion_date__lte=end)


class ComplianceActivity(models.Model):
    PRIORITY_CHOICES = [
        ("low", "Low"),
        ("medium", "Medium"),
        ("high", "High"),
        ("critical", "Critical"),
    ]
    PRIORITY_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3}

    STATUS_NOT_STARTED = "not_started"
    STATUS_IN_PROGRESS = "in_progress"
    STATUS_SUBMITTED = "submitted"
    STATUS_APPROVED = "approved"
    STATUS_REJECTED = "rejected"
    STATUS_EXPIRED = "expired"
    STATUS_COMPLETED = "completed"

    STATUS_CHOICES = [
        (STATUS_NOT_STARTED, "Not Started"),
        (STATUS_IN_PROGRESS, "In Progress"),
        (STATUS_SUBMITTED, "Submitted"),
        (STATUS_APPROVED, "Approved"),
        (STATUS_REJECTED, "Rejected"),
        (STATUS_EXPIRED, "Expired"),
        (STATUS_COMPLETED, "Completed"),
    ]
    CLOSED_STATUSES = [STATUS_COMPLETED, STATUS_APPROVED]

    REMINDER_CHOICES = [
        ("not_due", "Not due yet"),
        ("pending", "Reminder pending"),
        ("sent", "Reminder sent"),
        ("not_required", "Not required"),
    ]

    company = models.ForeignKey(
        "companies.Company", on_delete=models.CASCADE, related_name="activities"
    )
    activity_type = models.ForeignKey(
        ActivityType, on_delete=models.PROTECT, related_name="activities"
    )
    assigned_to = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="assigned_activities",
    )
    start_date = models.DateField()
    due_date = models.DateField()
    completion_date = models.DateField(null=True, blank=True)
    priority = models.CharField(max_length=10, choices=PRIORITY_CHOICES, default="medium")
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_NOT_STARTED)
    frequency = models.CharField(max_length=20, choices=FREQUENCY_CHOICES, default=FREQUENCY_ONE_TIME)
    custom_frequency_days = models.PositiveIntegerField(null=True, blank=True)
    reminder_days = models.PositiveIntegerField(default=7)
    reminder_status = models.CharField(max_length=20, choices=REMINDER_CHOICES, default="not_due")
    reminder_sent_at = models.DateTimeField(null=True, blank=True)
    notes = models.TextField("Summary notes", blank=True)
    previous_occurrence = models.OneToOneField(
        "self",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="next_occurrence",
        help_text="The completed activity this recurring occurrence was created from.",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_activities",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = ActivityQuerySet.as_manager()

    class Meta:
        ordering = ["due_date", "company__name"]
        verbose_name_plural = "compliance activities"
        constraints = [
            # One activity of a given type per company per due date:
            # blocks duplicate imports and duplicate recurring occurrences.
            models.UniqueConstraint(
                fields=["company", "activity_type", "due_date"],
                name="unique_activity_per_company_type_due_date",
            ),
            models.CheckConstraint(
                condition=Q(due_date__gte=models.F("start_date")),
                name="activity_due_after_start",
            ),
        ]
        indexes = [
            models.Index(fields=["status", "due_date"]),
            models.Index(fields=["due_date"]),
        ]

    def __str__(self):
        return f"{self.activity_type.name} - {self.company.name}"

    def get_absolute_url(self):
        return reverse("compliance:activity_detail", args=[self.pk])

    @property
    def title(self):
        return self.activity_type.name

    # Deadline calculations -----------------------------------------------

    @property
    def is_closed(self):
        return self.status in self.CLOSED_STATUSES

    @property
    def days_until_due(self):
        return (self.due_date - today()).days

    @property
    def deadline_state(self):
        """completed / expired / overdue / due_today / upcoming / on_track"""
        if self.is_closed:
            return "completed"
        if self.status == self.STATUS_EXPIRED:
            return "expired"
        days = self.days_until_due
        if days < 0:
            return "overdue"
        if days == 0:
            return "due_today"
        if days <= settings.UPCOMING_DAYS:
            return "upcoming"
        return "on_track"

    @property
    def deadline_label(self):
        days = self.days_until_due
        return {
            "completed": "Completed",
            "expired": "Expired",
            "overdue": f"Overdue by {-days} day{'s' if days != -1 else ''}",
            "due_today": "Due today",
            "upcoming": f"Due in {days} day{'s' if days != 1 else ''}",
            "on_track": f"Due in {days} days",
        }[self.deadline_state]

    @property
    def deadline_badge(self):
        return {
            "completed": "success",
            "expired": "dark",
            "overdue": "danger",
            "due_today": "warning",
            "upcoming": "info",
            "on_track": "secondary",
        }[self.deadline_state]

    @property
    def status_badge(self):
        return {
            "not_started": "secondary",
            "in_progress": "primary",
            "submitted": "info",
            "approved": "success",
            "rejected": "danger",
            "expired": "dark",
            "completed": "success",
        }[self.status]

    @property
    def priority_badge(self):
        return {"low": "secondary", "medium": "info", "high": "warning", "critical": "danger"}[self.priority]

    @property
    def is_recurring(self):
        return self.frequency != FREQUENCY_ONE_TIME

    @property
    def has_next_occurrence(self):
        try:
            return self.next_occurrence is not None
        except ComplianceActivity.DoesNotExist:
            return False

    @property
    def next_due_date(self):
        return next_date(self.due_date, self.frequency, self.custom_frequency_days)

    def calculated_reminder_status(self, on=None):
        on = on or today()
        if self.is_closed or self.status == self.STATUS_EXPIRED:
            return "not_required"
        if self.reminder_status == "sent":
            return "sent"
        if (self.due_date - on).days <= self.reminder_days:
            return "pending"
        return "not_due"

    @property
    def missing_required_documents(self):
        required = list(self.activity_type.required_document_types or [])
        if not required:
            return []
        uploaded = set(self.documents.values_list("document_type", flat=True))
        return [DOCUMENT_TYPE_LABELS.get(code, code) for code in required if code not in uploaded]


class ActivityNote(models.Model):
    activity = models.ForeignKey(ComplianceActivity, on_delete=models.CASCADE, related_name="activity_notes")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    text = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Note on {self.activity}"


# ---------------------------------------------------------------------------
# Documents
# ---------------------------------------------------------------------------

def document_upload_path(instance, filename):
    company_part = instance.company_id or "general"
    return f"documents/company_{company_part}/{timezone.now():%Y/%m}/{filename}"


class DocumentQuerySet(models.QuerySet):
    def expiring_soon(self, days=None, on=None):
        on = on or today()
        days = settings.EXPIRY_WARNING_DAYS if days is None else days
        return self.filter(expiry_date__gte=on, expiry_date__lte=on + timedelta(days=days))

    def expired(self, on=None):
        return self.filter(expiry_date__lt=on or today())


class Document(models.Model):
    name = models.CharField(max_length=200)
    document_type = models.CharField(max_length=30, choices=DOCUMENT_TYPE_CHOICES, default="other")
    file = models.FileField(upload_to=document_upload_path, max_length=255)
    original_filename = models.CharField(max_length=255, blank=True)
    file_size = models.PositiveIntegerField(default=0)
    company = models.ForeignKey("companies.Company", on_delete=models.CASCADE, related_name="documents")
    activity = models.ForeignKey(
        ComplianceActivity, on_delete=models.SET_NULL, null=True, blank=True, related_name="documents"
    )
    expiry_date = models.DateField(null=True, blank=True)
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    uploaded_at = models.DateTimeField(auto_now_add=True)

    objects = DocumentQuerySet.as_manager()

    class Meta:
        ordering = ["-uploaded_at"]

    def __str__(self):
        return self.name

    @property
    def extension(self):
        return Path(self.original_filename or self.file.name).suffix.lower().lstrip(".")

    @property
    def icon(self):
        return {
            "pdf": "bi-file-earmark-pdf text-danger",
            "png": "bi-file-earmark-image text-primary",
            "jpg": "bi-file-earmark-image text-primary",
            "jpeg": "bi-file-earmark-image text-primary",
            "csv": "bi-filetype-csv text-success",
            "xlsx": "bi-file-earmark-excel text-success",
            "xls": "bi-file-earmark-excel text-success",
        }.get(self.extension, "bi-file-earmark")

    @property
    def expiry_state(self):
        if not self.expiry_date:
            return ""
        days = (self.expiry_date - today()).days
        if days < 0:
            return "expired"
        if days <= settings.EXPIRY_WARNING_DAYS:
            return "expiring"
        return "valid"

    @property
    def file_exists(self):
        try:
            return bool(self.file) and self.file.storage.exists(self.file.name)
        except Exception:
            return False


# ---------------------------------------------------------------------------
# Audit history
# ---------------------------------------------------------------------------

class AuditLog(models.Model):
    ACTION_CHOICES = [
        ("created", "Created"),
        ("updated", "Updated"),
        ("assigned", "Assigned user changed"),
        ("status_changed", "Status changed"),
        ("due_date_changed", "Due date changed"),
        ("note_added", "Note added"),
        ("document_uploaded", "Document uploaded"),
        ("document_deleted", "Document deleted"),
        ("completed", "Activity completed"),
        ("recurring_created", "Next occurrence created"),
        ("reminder_sent", "Reminder sent"),
        ("imported", "Imported"),
        ("deleted", "Record deleted"),
    ]
    ACTION_ICONS = {
        "created": "bi-plus-circle text-success",
        "updated": "bi-pencil text-primary",
        "assigned": "bi-person-check text-primary",
        "status_changed": "bi-arrow-repeat text-info",
        "due_date_changed": "bi-calendar-event text-warning",
        "note_added": "bi-chat-left-text text-secondary",
        "document_uploaded": "bi-paperclip text-primary",
        "document_deleted": "bi-file-earmark-x text-danger",
        "completed": "bi-check2-circle text-success",
        "recurring_created": "bi-arrow-clockwise text-success",
        "reminder_sent": "bi-bell text-warning",
        "imported": "bi-upload text-info",
        "deleted": "bi-trash text-danger",
    }

    action = models.CharField(max_length=30, choices=ACTION_CHOICES)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    company = models.ForeignKey(
        "companies.Company", on_delete=models.SET_NULL, null=True, blank=True, related_name="audit_logs"
    )
    activity = models.ForeignKey(
        ComplianceActivity, on_delete=models.SET_NULL, null=True, blank=True, related_name="audit_logs"
    )
    object_type = models.CharField(max_length=50)
    object_repr = models.CharField(max_length=255)
    message = models.TextField(blank=True)
    changes = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        ordering = ["-created_at", "-id"]

    def __str__(self):
        return f"{self.get_action_display()}: {self.object_repr}"

    @property
    def icon(self):
        return self.ACTION_ICONS.get(self.action, "bi-dot")
