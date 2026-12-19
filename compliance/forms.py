from django import forms
from django.core.exceptions import ValidationError

from accounts.models import User
from companies.models import Company
from core.forms_mixins import BootstrapFormMixin, DateInput

from .models import (
    DOCUMENT_TYPE_CHOICES,
    ActivityType,
    ComplianceActivity,
    Document,
)
from .services import validate_activity_rules
from .validators import validate_document_file

DEADLINE_CHOICES = [
    ("", "Any deadline"),
    ("overdue", "Overdue"),
    ("due_today", "Due today"),
    ("upcoming", "Due in next 7 days"),
    ("open", "All open"),
    ("completed", "Completed / approved"),
    ("expired", "Expired"),
]


class ActivityTypeForm(BootstrapFormMixin, forms.ModelForm):
    required_document_types = forms.MultipleChoiceField(
        required=False,
        choices=DOCUMENT_TYPE_CHOICES,
        widget=forms.CheckboxSelectMultiple,
        help_text="Users are warned if these documents are missing when completing.",
    )

    class Meta:
        model = ActivityType
        fields = [
            "name", "category", "description", "default_frequency",
            "custom_frequency_days", "default_reminder_days",
            "required_document_types", "is_active",
        ]
        widgets = {"description": forms.Textarea(attrs={"rows": 3})}

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("default_frequency") == "custom" and not cleaned.get("custom_frequency_days"):
            self.add_error("custom_frequency_days", "Enter the number of days for a custom frequency.")
        return cleaned


class ActivityForm(BootstrapFormMixin, forms.ModelForm):
    """Full create/edit form - Admin only."""

    class Meta:
        model = ComplianceActivity
        fields = [
            "company", "activity_type", "assigned_to", "priority", "status",
            "start_date", "due_date", "completion_date", "frequency",
            "custom_frequency_days", "reminder_days", "notes",
        ]
        widgets = {
            "start_date": DateInput(),
            "due_date": DateInput(),
            "completion_date": DateInput(),
            "notes": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["company"].queryset = Company.objects.order_by("name")
        types = ActivityType.objects.filter(is_active=True)
        if self.instance.pk:
            types = ActivityType.objects.filter(pk=self.instance.activity_type_id) | types
        self.fields["activity_type"].queryset = types.distinct().order_by("name")
        self.fields["assigned_to"].queryset = User.objects.filter(
            is_active=True, role__in=["analyst", "admin"]
        )
        self.fields["assigned_to"].empty_label = "— Not assigned —"
        self.fields["frequency"].help_text = "Leave as the activity type default unless this company differs."

    def clean(self):
        cleaned = super().clean()
        company, activity_type, due_date = (
            cleaned.get("company"), cleaned.get("activity_type"), cleaned.get("due_date")
        )
        if company and activity_type and due_date:
            duplicate = ComplianceActivity.objects.filter(
                company=company, activity_type=activity_type, due_date=due_date
            )
            if self.instance.pk:
                duplicate = duplicate.exclude(pk=self.instance.pk)
            if duplicate.exists():
                raise ValidationError(
                    "This company already has this activity type due on the same date."
                )
        # Business rules (dates, completion date ...)
        probe = ComplianceActivity(
            start_date=cleaned.get("start_date"),
            due_date=cleaned.get("due_date"),
            completion_date=cleaned.get("completion_date"),
            status=cleaned.get("status") or "not_started",
            frequency=cleaned.get("frequency") or "one_time",
            custom_frequency_days=cleaned.get("custom_frequency_days"),
        )
        try:
            validate_activity_rules(probe)
        except ValidationError as error:
            for field, messages in error.message_dict.items():
                for message in messages:
                    self.add_error(field if field in self.fields else None, message)
        return cleaned


class ActivityProgressForm(BootstrapFormMixin, forms.ModelForm):
    """What a Compliance Analyst may change: progress only."""

    note = forms.CharField(
        required=False,
        label="Add a note (optional)",
        widget=forms.Textarea(attrs={"rows": 2, "placeholder": "What changed? e.g. Filing submitted on the portal."}),
    )
    create_next = forms.BooleanField(
        required=False, initial=True, label="Create the next recurring occurrence when completed",
    )

    class Meta:
        model = ComplianceActivity
        fields = ["status", "completion_date"]
        widgets = {"completion_date": DateInput()}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["completion_date"].help_text = "Required when status is Completed or Approved."
        if not self.instance.is_recurring:
            del self.fields["create_next"]

    def clean(self):
        cleaned = super().clean()
        probe = ComplianceActivity(
            start_date=self.instance.start_date,
            due_date=self.instance.due_date,
            completion_date=cleaned.get("completion_date"),
            status=cleaned.get("status") or self.instance.status,
            frequency=self.instance.frequency,
            custom_frequency_days=self.instance.custom_frequency_days,
        )
        try:
            validate_activity_rules(probe)
        except ValidationError as error:
            for field, messages in error.message_dict.items():
                for message in messages:
                    self.add_error(field if field in self.fields else None, message)
        return cleaned


class NoteForm(BootstrapFormMixin, forms.Form):
    text = forms.CharField(
        label="Note",
        max_length=2000,
        widget=forms.Textarea(attrs={"rows": 3, "placeholder": "Add a dated note..."}),
    )

    def clean_text(self):
        text = self.cleaned_data["text"].strip()
        if len(text) < 2:
            raise ValidationError("Note is too short.")
        return text


class DocumentForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = Document
        fields = ["name", "document_type", "company", "activity", "expiry_date", "file"]
        widgets = {"expiry_date": DateInput()}
        help_texts = {"file": "PDF, JPG, PNG, CSV or Excel. Maximum 10 MB."}

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        from accounts.permissions import visible_activities, visible_companies

        self.fields["company"].queryset = visible_companies(user, Company.objects.order_by("name"))
        activities = visible_activities(user, ComplianceActivity.objects.select_related("company", "activity_type"))
        self.fields["activity"].queryset = activities.order_by("company__name", "due_date")
        self.fields["activity"].required = False
        self.fields["activity"].empty_label = "— Not linked to an activity —"
        self.fields["file"].widget.attrs["accept"] = ".pdf,.jpg,.jpeg,.png,.csv,.xlsx,.xls"

    def clean_file(self):
        return validate_document_file(self.cleaned_data["file"])

    def clean(self):
        cleaned = super().clean()
        company, activity = cleaned.get("company"), cleaned.get("activity")
        if company and activity and activity.company_id != company.pk:
            self.add_error("activity", "The selected activity belongs to a different company.")
        return cleaned


class ActivityFilterForm(BootstrapFormMixin, forms.Form):
    q = forms.CharField(required=False, label="Search",
                        widget=forms.TextInput(attrs={"placeholder": "Activity, company, registration no..."}))
    company = forms.ModelChoiceField(required=False, queryset=Company.objects.none(), empty_label="All companies")
    category = forms.ChoiceField(required=False, choices=[("", "All categories")] + ActivityType.CATEGORY_CHOICES)
    status = forms.ChoiceField(required=False, choices=[("", "All statuses")] + ComplianceActivity.STATUS_CHOICES)
    priority = forms.ChoiceField(required=False, choices=[("", "All priorities")] + ComplianceActivity.PRIORITY_CHOICES)
    assigned_to = forms.ModelChoiceField(required=False, queryset=User.objects.none(), empty_label="All users")
    deadline = forms.ChoiceField(required=False, choices=DEADLINE_CHOICES)
    due_from = forms.DateField(required=False, label="Due from", widget=DateInput())
    due_to = forms.DateField(required=False, label="Due to", widget=DateInput())

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        from accounts.permissions import visible_companies

        self.fields["company"].queryset = visible_companies(user, Company.objects.order_by("name"))
        self.fields["assigned_to"].queryset = User.objects.filter(role__in=["analyst", "admin"], is_active=True)

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("due_from") and cleaned.get("due_to") and cleaned["due_from"] > cleaned["due_to"]:
            raise ValidationError("'Due from' date cannot be after 'Due to' date.")
        return cleaned


class ImportForm(BootstrapFormMixin, forms.Form):
    file = forms.FileField(help_text="CSV (.csv) or Excel (.xlsx). Maximum 5 MB.")

    def clean_file(self):
        uploaded = self.cleaned_data["file"]
        name = (uploaded.name or "").lower()
        if not (name.endswith(".csv") or name.endswith(".xlsx")):
            raise ValidationError("Please upload a .csv or .xlsx file.")
        if uploaded.size > 5 * 1024 * 1024:
            raise ValidationError("Import file cannot be more than 5 MB.")
        if uploaded.size == 0:
            raise ValidationError("The selected file is empty.")
        return uploaded
