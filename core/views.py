from datetime import date, timedelta

from django.conf import settings
from django.contrib import messages
from django.db.models import Q
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from accounts.permissions import (
    admin_required,
    login_required_any,
    role_required,
    visible_activities,
    visible_documents,
)
from companies.views import filtered_companies
from compliance.forms import ImportForm
from compliance.models import ComplianceActivity, today
from compliance.services import send_due_reminders
from compliance.views import filtered_activities

from . import exports
from .importers import import_activities, import_companies, template_rows
from .reporting import dashboard_data, report_data


@login_required_any
def dashboard(request):
    return render(request, "core/dashboard.html", dashboard_data(request.user))


@login_required_any
def notifications(request):
    user = request.user
    activities = visible_activities(
        user, ComplianceActivity.objects.select_related("company", "activity_type", "assigned_to")
    )
    if user.is_analyst_role:
        activities = activities.filter(
            Q(assigned_to=user) | Q(assigned_to__isnull=True, company__assigned_analyst=user)
        )
    documents = visible_documents(user).select_related("company")
    sections = [
        ("Overdue", "danger", "bi-exclamation-octagon", activities.overdue().order_by("due_date"), "activity"),
        ("Due today", "warning", "bi-alarm", activities.due_today(), "activity"),
        (f"Due within {settings.UPCOMING_DAYS} days", "info", "bi-calendar-week",
         activities.upcoming().order_by("due_date"), "activity"),
        (f"Documents / licences expiring within {settings.EXPIRY_WARNING_DAYS} days", "secondary",
         "bi-file-earmark-break", documents.expiring_soon().order_by("expiry_date"), "document"),
    ]
    return render(request, "core/notifications.html", {"sections": sections})


@admin_required
@require_POST
def send_reminders(request):
    count = send_due_reminders(actor=request.user)
    if count:
        messages.success(request, f"{count} reminder email(s) sent. (Demo: emails are printed in the server console.)")
    else:
        messages.info(request, "No new reminders to send - everyone has already been reminded.")
    return redirect(request.POST.get("next") or "core:dashboard")


# ---------------------------------------------------------------------------
# Reports
# ---------------------------------------------------------------------------

def _report_range(request):
    t = today()
    default_from = date(t.year, t.month, 1) - timedelta(days=150)
    default_from = date(default_from.year, default_from.month, 1)
    default_to = t + timedelta(days=30)
    try:
        date_from = date.fromisoformat(request.GET.get("from", "")) if request.GET.get("from") else default_from
        date_to = date.fromisoformat(request.GET.get("to", "")) if request.GET.get("to") else default_to
    except ValueError:
        messages.warning(request, "Invalid date in report filter - showing the default range.")
        date_from, date_to = default_from, default_to
    if date_from > date_to:
        messages.warning(request, "'From' date was after 'To' date - dates were swapped.")
        date_from, date_to = date_to, date_from
    return date_from, date_to


@login_required_any
def reports(request):
    date_from, date_to = _report_range(request)
    data = report_data(request.user, date_from, date_to)
    data.update({"date_from": date_from, "date_to": date_to})
    return render(request, "core/reports.html", data)


@role_required("analyst", message="Viewer accounts cannot export reports.")
def report_export(request):
    date_from, date_to = _report_range(request)
    data = report_data(request.user, date_from, date_to)
    s = data["summary"]
    summary_rows = [
        ["Report period", f"{date_from:%d %b %Y} to {date_to:%d %b %Y}"],
        ["Activities due in period", s["total"]],
        ["Completed / approved", s["completed"]],
        ["Completion rate (%)", s["completion_rate"]],
        ["On-time completion rate (%)", s["on_time_rate"]],
        ["Overdue right now", s["overdue_now"]],
        ["Expired in period", s["expired"]],
        ["Due in next 30 days", s["upcoming_30"]],
    ]
    analyst_rows = [[a["name"], a["assigned"], a["completed"], a["on_time"], a["overdue_now"], a["completion_rate"]]
                    for a in data["analysts"]]
    company_rows = [[c["name"], c["registration_number"], c["total"], c["open"], c["overdue"], c["completed"]]
                    for c in data["companies"]]
    trend_rows = list(zip(data["trend"]["labels"], data["trend"]["due"], data["trend"]["completed"]))
    category_rows = [[c["name"], c["total"], c["completed"]] for c in data["categories"]]
    upcoming_rows = list(exports.activity_rows(data["upcoming"]))

    if request.GET.get("format") == "csv":
        headers = ["Analyst", "Assigned", "Completed", "On time", "Overdue now", "Completion %"]
        return exports.table_response("complytrack_analyst_report", headers, analyst_rows, "csv")

    return exports.workbook_response("complytrack_report", [
        ("Summary", ["Metric", "Value"], summary_rows),
        ("By analyst", ["Analyst", "Assigned", "Completed", "On time", "Overdue now", "Completion %"], analyst_rows),
        ("By company", ["Company", "Registration no.", "Activities", "Open", "Overdue", "Completed"], company_rows),
        ("By category", ["Category", "Activities", "Completed"], category_rows),
        ("Monthly trend", ["Month", "Due", "Completed"], trend_rows),
        ("Upcoming 30 days", exports.ACTIVITY_EXPORT_HEADERS, upcoming_rows),
    ])


# ---------------------------------------------------------------------------
# Data export (Admin) - uses the same filters as the list pages
# ---------------------------------------------------------------------------

@admin_required
def export_companies(request):
    _, companies = filtered_companies(request)
    return exports.table_response(
        "complytrack_companies", exports.COMPANY_EXPORT_HEADERS,
        exports.company_rows(companies), request.GET.get("format", "csv"), "Companies",
    )


@admin_required
def export_activities(request):
    _, activities = filtered_activities(request)
    return exports.table_response(
        "complytrack_activities", exports.ACTIVITY_EXPORT_HEADERS,
        exports.activity_rows(activities), request.GET.get("format", "csv"), "Activities",
    )


# ---------------------------------------------------------------------------
# Import (Admin)
# ---------------------------------------------------------------------------

IMPORTERS = {
    "companies": (import_companies, "Companies"),
    "activities": (import_activities, "Compliance activities"),
}


@admin_required
def import_data(request, kind):
    if kind not in IMPORTERS:
        return redirect("core:import_data", kind="companies")
    importer, label = IMPORTERS[kind]
    result = None
    form = ImportForm(request.POST or None, request.FILES or None)
    if request.method == "POST":
        if form.is_valid():
            result = importer(form.cleaned_data["file"], request.user)
            if result.ok:
                messages.success(request, f"Imported {result.created} {label.lower()} successfully.")
                return redirect("companies:list" if kind == "companies" else "compliance:activity_list")
            messages.error(request, "Nothing was imported. Fix the errors below and upload the file again.")
        else:
            messages.error(request, "Please choose a valid .csv or .xlsx file.")
    columns, examples = template_rows(kind)
    return render(request, "core/import.html", {
        "form": form, "kind": kind, "label": label, "result": result,
        "columns": columns, "examples": examples,
    })


@admin_required
def import_template(request, kind):
    if kind not in IMPORTERS:
        kind = "companies"
    columns, examples = template_rows(kind)
    return exports.table_response(f"complytrack_{kind}_import_template", columns, examples,
                                  request.GET.get("format", "csv"), "Template")


# ---------------------------------------------------------------------------
# Error pages
# ---------------------------------------------------------------------------

def error_403(request, exception=None):
    reason = str(exception) if exception and str(exception) else "You do not have permission to view this page."
    return render(request, "403.html", {"reason": reason}, status=403)


def error_404(request, exception=None):
    return render(request, "404.html", status=404)


def error_500(request):
    return render(request, "500.html", status=500)
