import csv
import io

from django import forms
from django.conf import settings

from .models import Customer, Document, FusfForm

SIGNATURES = {".pdf": b"%PDF-", ".png": b"\x89PNG\r\n\x1a\n", ".jpg": b"\xff\xd8\xff", ".jpeg": b"\xff\xd8\xff"}


def check_upload(upload):
    """Allow only real PDF and image files. The content is checked, not only the file name."""
    dot = upload.name.rfind(".")
    ending = upload.name[dot:].lower() if dot >= 0 else ""
    if ending not in SIGNATURES:
        raise forms.ValidationError("Please upload a PDF, PNG or JPG file.")
    if upload.size > settings.MAX_UPLOAD_MB * 1024 * 1024:
        raise forms.ValidationError(f"The file is larger than {settings.MAX_UPLOAD_MB} MB.")
    start = upload.read(16)
    upload.seek(0)
    if not start.startswith(SIGNATURES[ending]):
        raise forms.ValidationError("This file's content does not match its type.")
    return upload


class CustomerForm(forms.ModelForm):
    website = forms.URLField(required=False, assume_scheme="https")

    class Meta:
        model = Customer
        fields = ["name", "region", "country", "contact_name", "contact_email", "contact_phone", "website", "frn", "usa_revenue"]

    def clean_frn(self):
        frn = self.cleaned_data["frn"].strip()
        if frn and not (frn.isascii() and frn.isdigit() and len(frn) == 10):
            raise forms.ValidationError("An FRN has exactly 10 digits.")
        if frn and Customer.objects.filter(frn=frn).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("Another customer already has this FRN.")
        return frn

    def clean_name(self):
        name = " ".join(self.cleaned_data["name"].split())
        if Customer.objects.filter(name__iexact=name).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("This customer already exists. It may be in the removed list.")
        return name


class DocumentForm(forms.ModelForm):
    class Meta:
        model = Document
        fields = ["kind", "title", "file"]

    def clean_file(self):
        return check_upload(self.cleaned_data["file"])


class FusfUploadForm(forms.Form):
    file = forms.FileField(required=False)
    pending_reason = forms.CharField(max_length=FusfForm._meta.get_field("pending_reason").max_length, required=False)

    def clean_file(self):
        upload = self.cleaned_data.get("file")
        return check_upload(upload) if upload else None


IMPORT_COLUMNS = ["name", "country", "contact_name", "contact_email", "contact_phone", "website", "frn", "usa_revenue"]


def read_customer_csv(upload):
    """Check every row first. Returns (rows, error). Nothing is saved here."""
    if upload.size > 1024 * 1024:
        return [], "The file is larger than 1 MB."
    try:
        text = upload.read().decode("utf-8-sig")
    except UnicodeDecodeError:
        return [], "The file is not a UTF-8 CSV file."
    reader = csv.DictReader(io.StringIO(text))
    heads = [(h or "").strip().lower() for h in (reader.fieldnames or [])]
    if "name" not in heads:
        return [], "The first line must contain column names, including “name”."
    reader.fieldnames = heads
    rows, names, frns = [], set(), set()
    for line, raw in enumerate(reader, start=2):
        data = {k: (raw.get(k) or "").strip() for k in IMPORT_COLUMNS}
        if not any(data.values()):
            continue
        if len(rows) >= 500:
            return [], "Please import at most 500 customers at a time."
        data["usa_revenue"] = data["usa_revenue"] or "0"
        data["country"] = data["country"] or "United States"
        data["region"] = "usa" if data["country"].lower() in ("united states", "usa", "us") else "intl"
        form = CustomerForm(data)
        errors = [f"{form.fields[key].label}: {error}" for key, items in form.errors.items() for error in items]
        if data["name"].lower() in names or (data["frn"] and data["frn"] in frns):
            errors.append("This customer is in the file twice.")
        names.add(data["name"].lower())
        frns.add(data["frn"])
        rows.append({"line": line, "data": data, "errors": errors})
    return rows, "" if rows else "The file has no customers."
