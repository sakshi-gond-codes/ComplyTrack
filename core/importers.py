"""
CSV / Excel import with row-level validation.

How it works:
  1. Read every row (CSV or XLSX).
  2. Validate ALL rows first and collect errors per row.
  3. If any row has an error -> nothing is saved, errors are shown.
  4. Otherwise save every row inside ONE database transaction, so a
     failure half-way rolls everything back (no partial imports).
"""

from dataclasses import dataclass, field
from datetime import date, datetime

from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import transaction

from accounts.models import User
from companies.models import Company, normalize_registration_number
from compliance.models import FREQUENCY_CHOICES, ActivityType, ComplianceActivity, today
from compliance.services import log_action, refresh_reminder_status, validate_activity_rules
from compliance.validators import read_tabular_upload

COMPANY_COLUMNS = [
    "name", "registration_number", "industry", "country", "state",
    "contact_person", "email", "phone", "status", "assigned_analyst_username",
]
COMPANY_REQUIRED = ["name", "registration_number", "country"]

ACTIVITY_COLUMNS = [
    "company_registration_number", "activity_type", "assigned_to_username",
    "start_date", "due_date", "priority", "status", "completion_date", "frequency", "notes",
]
ACTIVITY_REQUIRED = ["company_registration_number", "activity_type", "start_date", "due_date"]

DATE_FORMATS = ["%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%Y/%m/%d", "%d %b %Y", "%d-%b-%Y"]


@dataclass
class ImportResult:
    kind: str
    total_rows: int = 0
    created: int = 0
    errors: list = field(default_factory=list)  # (row_number, column, message)
    missing_columns: list = field(default_factory=list)

    @property
    def ok(self):
        return not self.errors and not self.missing_columns and self.created > 0


def _text(value):
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return " ".join(str(value).split())


def parse_date(value):
    if value in (None, ""):
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = _text(value)
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"'{text}' is not a valid date (use YYYY-MM-DD).")


def _choice(value, choices, label):
    """Accept either the stored code or the human label (case-insensitive)."""
    text = _text(value).lower()
    for code, display in choices:
        if text in (code.lower(), display.lower(), display.lower().replace(" ", "_")):
            return code
    allowed = ", ".join(display for _, display in choices)
    raise ValueError(f"Invalid {label} '{_text(value)}'. Allowed: {allowed}.")


def _check_columns(headers, required, result):
    result.missing_columns = [c for c in required if c not in headers]
    return not result.missing_columns


# ---------------------------------------------------------------------------
# Companies
# ---------------------------------------------------------------------------

def import_companies(uploaded_file, actor):
    result = ImportResult(kind="companies")
    try:
        headers, rows = read_tabular_upload(uploaded_file)
    except ValidationError as error:
        result.errors.append((0, "file", " ".join(error.messages)))
        return result

    result.total_rows = len(rows)
    if not _check_columns(headers, COMPANY_REQUIRED, result):
        return result
    if not rows:
        result.errors.append((0, "file", "The file has a header row but no data rows."))
        return result

    analysts = {u.username.lower(): u for u in User.objects.filter(role="analyst", is_active=True)}
    existing = set(Company.objects.values_list("registration_number", flat=True))
    existing = {r.upper() for r in existing}
    seen_in_file = {}
    to_create = []

    for row_number, row in rows:
        errors = []
        name = _text(row.get("name"))
        reg = normalize_registration_number(_text(row.get("registration_number")))
        country = _text(row.get("country"))

        for column, value in (("name", name), ("registration_number", reg), ("country", country)):
            if not value:
                errors.append((column, "This field is required."))

        if reg:
            if reg in existing:
                errors.append(("registration_number", f"Duplicate: '{reg}' already exists in ComplyTrack."))
            elif reg in seen_in_file:
                errors.append(("registration_number",
                               f"Duplicate: '{reg}' also appears on row {seen_in_file[reg]}."))
            else:
                seen_in_file[reg] = row_number

        industry, status, analyst = "other", "active", None
        try:
            if _text(row.get("industry")):
                industry = _choice(row.get("industry"), Company.INDUSTRY_CHOICES, "industry")
        except ValueError as error:
            errors.append(("industry", str(error)))
        try:
            if _text(row.get("status")):
                status = _choice(row.get("status"), Company.STATUS_CHOICES, "status")
        except ValueError as error:
            errors.append(("status", str(error)))

        email = _text(row.get("email"))
        if email:
            try:
                validate_email(email)
            except ValidationError:
                errors.append(("email", f"'{email}' is not a valid email address."))

        username = _text(row.get("assigned_analyst_username")).lower()
        if username:
            analyst = analysts.get(username)
            if not analyst:
                errors.append(("assigned_analyst_username", f"No active analyst with username '{username}'."))

        if errors:
            result.errors.extend((row_number, column, message) for column, message in errors)
            continue

        to_create.append(Company(
            name=name[:200], registration_number=reg, industry=industry, country=country[:100],
            state=_text(row.get("state"))[:100], contact_person=_text(row.get("contact_person"))[:150],
            email=email, phone=_text(row.get("phone"))[:30], status=status,
            assigned_analyst=analyst, created_by=actor,
        ))

    if result.errors:
        return result

    with transaction.atomic():
        for company in to_create:
            company.save()
            log_action("imported", actor, company=company, message="Company imported from file.")
    result.created = len(to_create)
    return result


# ---------------------------------------------------------------------------
# Compliance activities
# ---------------------------------------------------------------------------

def import_activities(uploaded_file, actor):
    result = ImportResult(kind="activities")
    try:
        headers, rows = read_tabular_upload(uploaded_file)
    except ValidationError as error:
        result.errors.append((0, "file", " ".join(error.messages)))
        return result

    result.total_rows = len(rows)
    if not _check_columns(headers, ACTIVITY_REQUIRED, result):
        return result
    if not rows:
        result.errors.append((0, "file", "The file has a header row but no data rows."))
        return result

    companies = {c.registration_number.upper(): c for c in Company.objects.all()}
    types = {t.name.lower(): t for t in ActivityType.objects.all()}
    users = {u.username.lower(): u for u in User.objects.filter(is_active=True, role__in=["analyst", "admin"])}
    existing = set(ComplianceActivity.objects.values_list("company_id", "activity_type_id", "due_date"))
    seen_in_file = {}
    to_create = []

    for row_number, row in rows:
        errors = []
        reg = normalize_registration_number(_text(row.get("company_registration_number")))
        type_name = _text(row.get("activity_type"))

        company = companies.get(reg) if reg else None
        if not reg:
            errors.append(("company_registration_number", "This field is required."))
        elif not company:
            errors.append(("company_registration_number", f"No company with registration number '{reg}'."))

        activity_type = types.get(type_name.lower()) if type_name else None
        if not type_name:
            errors.append(("activity_type", "This field is required."))
        elif not activity_type:
            errors.append(("activity_type", f"Unknown activity type '{type_name}'."))
        elif not activity_type.is_active:
            errors.append(("activity_type", f"Activity type '{type_name}' is inactive."))

        dates = {}
        for column in ("start_date", "due_date", "completion_date"):
            try:
                dates[column] = parse_date(row.get(column))
            except ValueError as error:
                errors.append((column, str(error)))
                dates[column] = None
        for column in ("start_date", "due_date"):
            if not _text(row.get(column)) and not dates.get(column):
                errors.append((column, "This field is required."))

        assigned = None
        username = _text(row.get("assigned_to_username")).lower()
        if username:
            assigned = users.get(username)
            if not assigned:
                errors.append(("assigned_to_username", f"No active analyst/admin with username '{username}'."))

        priority, status = "medium", "not_started"
        frequency = activity_type.default_frequency if activity_type else "one_time"
        for column, choices, default_label in (
            ("priority", ComplianceActivity.PRIORITY_CHOICES, "priority"),
            ("status", ComplianceActivity.STATUS_CHOICES, "status"),
            ("frequency", FREQUENCY_CHOICES, "frequency"),
        ):
            if _text(row.get(column)):
                try:
                    value = _choice(row.get(column), choices, default_label)
                    if column == "priority":
                        priority = value
                    elif column == "status":
                        status = value
                    else:
                        frequency = value
                except ValueError as error:
                    errors.append((column, str(error)))
        if frequency == "custom":
            errors.append(("frequency", "Custom frequency cannot be imported; set it in the app."))

        activity = ComplianceActivity(
            company=company, activity_type=activity_type, assigned_to=assigned,
            start_date=dates.get("start_date"), due_date=dates.get("due_date"),
            completion_date=dates.get("completion_date"), priority=priority, status=status,
            frequency=frequency, notes=_text(row.get("notes"))[:2000],
            reminder_days=activity_type.default_reminder_days if activity_type else 7,
            created_by=actor,
        )
        if activity.start_date and activity.due_date:
            try:
                validate_activity_rules(activity)
            except ValidationError as error:
                for column, messages in error.message_dict.items():
                    errors.extend((column, m) for m in messages)

        if company and activity_type and activity.due_date:
            key = (company.pk, activity_type.pk, activity.due_date)
            if key in existing:
                errors.append(("due_date", "Duplicate: this company already has this activity on that due date."))
            elif key in seen_in_file:
                errors.append(("due_date", f"Duplicate of row {seen_in_file[key]} in this file."))
            else:
                seen_in_file[key] = row_number

        if errors:
            result.errors.extend((row_number, column, message) for column, message in errors)
            continue
        to_create.append(activity)

    if result.errors:
        return result

    with transaction.atomic():
        for activity in to_create:
            refresh_reminder_status(activity)
            activity.save()
            log_action("imported", actor, activity, message="Activity imported from file.")
    result.created = len(to_create)
    return result


def template_rows(kind):
    """Header + two fictional example rows for the downloadable templates."""
    t = today()
    if kind == "companies":
        return COMPANY_COLUMNS, [
            ["Sample Horizon Traders Pvt Ltd", "REG-IN-2024-9001", "Retail & E-commerce", "India",
             "Maharashtra", "Kiran Demo", "compliance@horizon-demo.example.com", "+91 22 5550 9001",
             "Active", "analyst1"],
            ["Sample Northwind Labs LLP", "REG-IN-2024-9002", "technology", "India",
             "Karnataka", "Arun Demo", "legal@northwind-demo.example.com", "+91 80 5550 9002",
             "active", ""],
        ]
    return ACTIVITY_COLUMNS, [
        ["REG-IN-2019-0101", "Annual Return Filing", "analyst1", t.isoformat(),
         (t.replace(day=1)).replace(year=t.year + 1).isoformat(), "High", "Not Started", "", "Yearly",
         "Imported sample activity"],
        ["REG-IN-2019-0101", "GST Return Filing", "analyst1", t.isoformat(),
         t.replace(day=1).replace(year=t.year + 1).isoformat(), "medium", "in_progress", "", "monthly", ""],
    ]
