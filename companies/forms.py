from django import forms

from accounts.models import User
from core.forms_mixins import BootstrapFormMixin

from .models import Company, normalize_registration_number


class CompanyForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = Company
        fields = [
            "name", "registration_number", "industry", "country", "state",
            "contact_person", "email", "phone", "status", "assigned_analyst",
        ]
        widgets = {
            "name": forms.TextInput(attrs={"placeholder": "e.g. Bluepeak Logistics Pvt Ltd"}),
            "registration_number": forms.TextInput(attrs={"placeholder": "e.g. REG-IN-2019-0101"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["assigned_analyst"].queryset = User.objects.filter(role="analyst", is_active=True)
        self.fields["assigned_analyst"].empty_label = "— Not assigned —"

    def clean_name(self):
        return " ".join(self.cleaned_data["name"].split())

    def clean_registration_number(self):
        value = normalize_registration_number(self.cleaned_data["registration_number"])
        if len(value) < 3:
            raise forms.ValidationError("Registration number looks too short.")
        duplicate = Company.objects.filter(registration_number__iexact=value)
        if self.instance.pk:
            duplicate = duplicate.exclude(pk=self.instance.pk)
        existing = duplicate.first()
        if existing:
            raise forms.ValidationError(
                f"Duplicate registration number: already used by '{existing.name}'."
            )
        return value


class CompanyFilterForm(BootstrapFormMixin, forms.Form):
    q = forms.CharField(required=False, label="Search",
                        widget=forms.TextInput(attrs={"placeholder": "Name, registration no., contact..."}))
    industry = forms.ChoiceField(required=False, choices=[("", "All industries")] + Company.INDUSTRY_CHOICES)
    status = forms.ChoiceField(required=False, choices=[("", "All statuses")] + Company.STATUS_CHOICES)
    country = forms.CharField(required=False, widget=forms.TextInput(attrs={"placeholder": "Country"}))
    analyst = forms.ModelChoiceField(required=False, queryset=User.objects.none(), empty_label="All analysts")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["analyst"].queryset = User.objects.filter(role="analyst")
