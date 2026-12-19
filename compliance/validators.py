"""Upload validation: extension, size and *real* file content."""

import csv
import io
import zipfile
from pathlib import Path

from django.conf import settings
from django.core.exceptions import ValidationError

ALLOWED_DOCUMENT_EXTENSIONS = [".pdf", ".jpg", ".jpeg", ".png", ".csv", ".xlsx", ".xls"]


def _max_bytes():
    return getattr(settings, "MAX_UPLOAD_SIZE_MB", 10) * 1024 * 1024


def validate_document_file(uploaded_file):
    name = uploaded_file.name or ""
    extension = Path(name).suffix.lower()

    if extension not in ALLOWED_DOCUMENT_EXTENSIONS:
        raise ValidationError("Allowed file types: PDF, JPG, PNG, CSV and Excel (.xlsx, .xls).")
    if uploaded_file.size == 0:
        raise ValidationError("The selected file is empty.")
    if uploaded_file.size > _max_bytes():
        raise ValidationError(f"File size cannot be more than {settings.MAX_UPLOAD_SIZE_MB} MB.")

    uploaded_file.seek(0)
    head = uploaded_file.read(8)
    uploaded_file.seek(0)

    if extension == ".pdf" and not head.startswith(b"%PDF"):
        raise ValidationError("This file has a .pdf extension but is not a valid PDF.")
    if extension in (".jpg", ".jpeg") and not head.startswith(b"\xff\xd8\xff"):
        raise ValidationError("This file is not a valid JPG image.")
    if extension == ".png" and not head.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValidationError("This file is not a valid PNG image.")
    if extension == ".xlsx":
        try:
            with zipfile.ZipFile(uploaded_file) as archive:
                if "[Content_Types].xml" not in archive.namelist():
                    raise ValidationError("This file is not a valid Excel workbook.")
        except zipfile.BadZipFile:
            raise ValidationError("This file is not a valid Excel workbook.")
        finally:
            uploaded_file.seek(0)
    if extension == ".xls" and not head.startswith(b"\xd0\xcf\x11\xe0"):
        raise ValidationError("This file is not a valid Excel (.xls) workbook.")
    if extension == ".csv":
        sample = uploaded_file.read(4096)
        uploaded_file.seek(0)
        if b"\x00" in sample:
            raise ValidationError("This CSV file looks like a binary file.")
        try:
            sample.decode("utf-8-sig")
        except UnicodeDecodeError:
            try:
                sample.decode("latin-1")
            except UnicodeDecodeError:
                raise ValidationError("CSV file must be plain text (UTF-8).")
    return uploaded_file


def read_tabular_upload(uploaded_file):
    """
    Read a CSV or XLSX upload into (headers, rows) where rows are
    (row_number, {header: value}). Header names are normalised.
    """
    extension = Path(uploaded_file.name or "").suffix.lower()
    if extension == ".csv":
        raw = uploaded_file.read()
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = raw.decode("latin-1")
        reader = csv.reader(io.StringIO(text))
        all_rows = [row for row in reader]
    elif extension == ".xlsx":
        from openpyxl import load_workbook

        try:
            workbook = load_workbook(uploaded_file, read_only=True, data_only=True)
        except Exception as error:
            raise ValidationError("Could not read the Excel file.") from error
        sheet = workbook.active
        all_rows = []
        for row in sheet.iter_rows(values_only=True):
            all_rows.append(["" if v is None else v for v in row])
        workbook.close()
    else:
        raise ValidationError("Import files must be .csv or .xlsx.")

    if not all_rows:
        raise ValidationError("The file is empty.")

    headers = [str(h).strip().lower().replace(" ", "_") for h in all_rows[0]]
    rows = []
    for index, values in enumerate(all_rows[1:], start=2):
        if not any(str(v).strip() for v in values):
            continue  # skip blank lines
        padded = list(values) + [""] * (len(headers) - len(values))
        rows.append((index, {h: padded[i] for i, h in enumerate(headers) if h}))
    return headers, rows
