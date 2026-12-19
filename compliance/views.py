import calendar as pycalendar
from datetime import date, timedelta

from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db.models import Q
from django.db.models.deletion import ProtectedError
from django.http import FileResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from accounts.models import User
from accounts.permissions import (
    admin_required,
    can_update_activity,
    check_can_update_activity,
    editor_required,
    login_required_any,
    visible_activities,
    visible_documents,
)
from core.utils import querystring_without_page

from .forms import (
    ActivityFilterForm,
    ActivityForm,
    ActivityProgressForm,
    ActivityTypeForm,
    DocumentForm,
    NoteForm,
)
from .models import ActivityType, AuditLog, ComplianceActivity, Document, today
from .services import (
    RecurrenceError,
    add_note,
    create_activity,
    create_next_occurrence,
    log_action,
    save_activity_changes,
    snapshot,
)


# ---------------------------------------------------------------------------
# Activity types (Admin)
# ---------------------------------------------------------------------------

@admin_required
def type_list(request):
    types = ActivityType.objects.all()
    return render(request, "compliance/type_list.html", {"types": types})


@admin_required
def type_create(request):
    form = ActivityTypeForm(request.POST or None, initial={"is_active": True, "default_reminder_days": 7})
    if request.method == "POST":
        if form.is_valid():
            activity_type = form.save()
            messages.success(request, f"Activity type '{activity_type.name}' created.")
            return redirect("compliance:type_list")
        messages.error(request, "Please correct the errors below.")
    return render(request, "core/form_page.html", {
        "form": form, "title": "Add activity type", "icon": "bi-tags",
        "cancel_url": "compliance:type_list", "submit_label": "Create type",
    })


@admin_required
def type_edit(request, pk):
    activity_type = get_object_or_404(ActivityType, pk=pk)
    form = ActivityTypeForm(request.POST or None, instance=activity_type)
    if request.method == "POST":
        if form.is_valid():
            form.save()
            messages.success(request, f"Activity type '{activity_type.name}' updated.")
            return redirect("compliance:type_list")
        messages.error(request, "Please correct the errors below.")
    return render(request, "core/form_page.html", {
        "form": form, "title": f"Edit activity type: {activity_type.name}", "icon": "bi-tags",
        "cancel_url": "compliance:type_list", "submit_label": "Save changes",
    })


@admin_required
def type_delete(request, pk):
    activity_type = get_object_or_404(ActivityType, pk=pk)
    in_use = activity_type.activities.count()
    if request.method == "POST":
        try:
            activity_type.delete()
            messages.success(request, f"Activity type '{activity_type.name}' deleted.")
        except ProtectedError:
            messages.error(request, "This type is used by activities. Mark it inactive instead of deleting it.")
        return redirect("compliance:type_list")
    return render(request, "core/confirm_delete.html", {
        "object": activity_type, "object_type": "activity type",
        "details": (f"It is used by {in_use} activities, so it cannot be deleted. Mark it inactive instead."
                    if in_use else "This type is not used by any activity."),
        "blocked": bool(in_use),
        "cancel_url": "/activity-types/",
    })


# ---------------------------------------------------------------------------
# Compliance activities
# ---------------------------------------------------------------------------

def filtered_activities(request):
    """Shared by the list page and the export, so exports keep the filters."""
    activities = visible_activities(
        request.user,
        ComplianceActivity.objects.select_related("company", "activity_type", "assigned_to"),
    )
    form = ActivityFilterForm(request.GET or None, user=request.user)
    if form.is_bound and not form.is_valid():
        for error in form.non_field_errors():
            messages.warning(request, error)
    if form.is_bound and form.is_valid():
        data = form.cleaned_data
        if data["q"]:
            q = data["q"]
            activities = activities.filter(
                Q(activity_type__name__icontains=q) | Q(company__name__icontains=q)
                | Q(company__registration_number__icontains=q) | Q(notes__icontains=q)
            )
        if data["company"]:
            activities = activities.filter(company=data["company"])
        if data["category"]:
            activities = activities.filter(activity_type__category=data["category"])
        if data["status"]:
            activities = activities.filter(status=data["status"])
        if data["priority"]:
            activities = activities.filter(priority=data["priority"])
        if data["assigned_to"]:
            activities = activities.filter(assigned_to=data["assigned_to"])
        if data["due_from"]:
            activities = activities.filter(due_date__gte=data["due_from"])
        if data["due_to"]:
            activities = activities.filter(due_date__lte=data["due_to"])
        deadline = data["deadline"]
        if deadline == "overdue":
            activities = activities.overdue()
        elif deadline == "due_today":
            activities = activities.due_today()
        elif deadline == "upcoming":
            activities = activities.upcoming()
        elif deadline == "open":
            activities = activities.open()
        elif deadline == "completed":
            activities = activities.closed()
        elif deadline == "expired":
            activities = activities.expired()
    return form, activities.order_by("due_date", "company__name")


@login_required_any
def activity_list(request):
    form, activities = filtered_activities(request)
    page = Paginator(activities, 20).get_page(request.GET.get("page"))
    return render(request, "compliance/activity_list.html", {
        "form": form, "page_obj": page, "activities": page.object_list,
        "result_count": page.paginator.count,
        "querystring": querystring_without_page(request),
        "filters_active": any(v for k, v in request.GET.items() if k != "page"),
    })


def _get_visible_activity(request, pk):
    queryset = visible_activities(
        request.user,
        ComplianceActivity.objects.select_related("company", "activity_type", "assigned_to", "created_by"),
    )
    return get_object_or_404(queryset, pk=pk)


@login_required_any
def activity_detail(request, pk):
    activity = _get_visible_activity(request, pk)
    can_update = can_update_activity(request.user, activity)
    progress_form = ActivityProgressForm(instance=activity) if can_update else None
    return render(request, "compliance/activity_detail.html", {
        "activity": activity,
        "can_update": can_update,
        "progress_form": progress_form,
        "note_form": NoteForm() if can_update else None,
        "notes": activity.activity_notes.select_related("author"),
        "documents": activity.documents.select_related("uploaded_by"),
        "history": activity.audit_logs.select_related("actor"),
        "missing_documents": activity.missing_required_documents,
        "next_occurrence": activity.next_occurrence if activity.has_next_occurrence else None,
    })


@admin_required
def activity_create(request):
    initial = {"start_date": today(), "priority": "medium", "status": "not_started"}
    if request.GET.get("company"):
        initial["company"] = request.GET["company"]
    form = ActivityForm(request.POST or None, initial=initial)

    if request.method == "POST":
        if form.is_valid():
            activity = form.save(commit=False)
            try:
                create_activity(activity, request.user)
            except ValidationError as error:
                form.add_error(None, error)
            else:
                messages.success(request, f"Activity '{activity}' created and assigned.")
                return redirect(activity)
        messages.error(request, "Please correct the errors below.")

    type_defaults = {
        t.pk: {"frequency": t.default_frequency, "reminder": t.default_reminder_days,
               "custom": t.custom_frequency_days or ""}
        for t in ActivityType.objects.filter(is_active=True)
    }
    return render(request, "compliance/activity_form.html", {
        "form": form, "title": "Assign compliance activity", "type_defaults": type_defaults,
    })


@admin_required
def activity_edit(request, pk):
    activity = get_object_or_404(ComplianceActivity, pk=pk)
    before = snapshot(activity)
    form = ActivityForm(request.POST or None, instance=activity)
    if request.method == "POST":
        if form.is_valid():
            activity = form.save(commit=False)
            try:
                save_activity_changes(activity, before, request.user)
            except ValidationError as error:
                form.add_error(None, error)
            else:
                messages.success(request, "Activity updated.")
                return redirect(activity)
        messages.error(request, "Please correct the errors below.")
    return render(request, "compliance/activity_form.html", {
        "form": form, "title": f"Edit activity: {activity}", "activity": activity, "type_defaults": {},
    })


@editor_required
@require_POST
def activity_update_progress(request, pk):
    activity = _get_visible_activity(request, pk)
    check_can_update_activity(request.user, activity)

    before = snapshot(activity)
    form = ActivityProgressForm(request.POST, instance=activity)
    if not form.is_valid():
        for field, errors in form.errors.items():
            for error in errors:
                messages.error(request, f"{form.fields[field].label if field in form.fields else 'Error'}: {error}"
                               if field != "__all__" else error)
        return redirect(activity)

    activity = form.save(commit=False)
    if not activity.is_closed:
        activity.completion_date = None  # only closed activities keep a completion date
    save_activity_changes(activity, before, request.user)

    note = form.cleaned_data.get("note")
    if note:
        add_note(activity, request.user, note)

    if activity.is_closed:
        missing = activity.missing_required_documents
        if missing:
            messages.warning(request, "Completed, but required documents are missing: " + ", ".join(missing) + ".")
        else:
            messages.success(request, f"Activity marked as {activity.get_status_display()}.")
        if activity.is_recurring and form.cleaned_data.get("create_next") and not activity.has_next_occurrence:
            try:
                new_activity = create_next_occurrence(activity, request.user)
                messages.success(request, f"Next occurrence created, due {new_activity.due_date:%d %b %Y}.")
            except RecurrenceError as error:
                messages.warning(request, str(error))
    else:
        messages.success(request, f"Status updated to {activity.get_status_display()}.")
    return redirect(activity)


@editor_required
@require_POST
def activity_add_note(request, pk):
    activity = _get_visible_activity(request, pk)
    check_can_update_activity(request.user, activity)
    form = NoteForm(request.POST)
    if form.is_valid():
        add_note(activity, request.user, form.cleaned_data["text"])
        messages.success(request, "Note added.")
    else:
        messages.error(request, "Note could not be added: " + "; ".join(form.errors.get("text", [])))
    return redirect(f"{activity.get_absolute_url()}#notes")


@editor_required
@require_POST
def activity_create_next(request, pk):
    activity = _get_visible_activity(request, pk)
    check_can_update_activity(request.user, activity)
    try:
        new_activity = create_next_occurrence(activity, request.user)
    except RecurrenceError as error:
        messages.warning(request, str(error))
        return redirect(activity)
    messages.success(request, f"Next occurrence created, due {new_activity.due_date:%d %b %Y}.")
    return redirect(new_activity)


@admin_required
def activity_delete(request, pk):
    activity = get_object_or_404(ComplianceActivity.objects.select_related("company", "activity_type"), pk=pk)
    if request.method == "POST":
        label = str(activity)
        log_action("deleted", request.user, company=activity.company, obj=activity,
                   message=f"Activity '{label}' (due {activity.due_date:%d %b %Y}) deleted.")
        company = activity.company
        activity.delete()
        messages.success(request, f"Activity '{label}' was deleted.")
        return redirect(company)
    return render(request, "core/confirm_delete.html", {
        "object": activity, "object_type": "compliance activity",
        "details": "Notes are deleted. Linked documents are kept on the company record.",
        "cancel_url": activity.get_absolute_url(),
    })


# ---------------------------------------------------------------------------
# Calendar and upcoming deadlines
# ---------------------------------------------------------------------------

@login_required_any
def calendar_view(request):
    current = today()
    try:
        year = int(request.GET.get("year", current.year))
        month = int(request.GET.get("month", current.month))
        first_day = date(year, month, 1)
    except (TypeError, ValueError):
        first_day = date(current.year, current.month, 1)
    last_day = date(first_day.year, first_day.month, pycalendar.monthrange(first_day.year, first_day.month)[1])

    form, activities = filtered_activities(request)
    month_activities = activities.filter(due_date__gte=first_day, due_date__lte=last_day)

    by_day = {}
    for activity in month_activities:
        by_day.setdefault(activity.due_date, []).append(activity)

    weeks = []
    for week in pycalendar.Calendar(firstweekday=0).monthdatescalendar(first_day.year, first_day.month):
        weeks.append([
            {"date": d, "in_month": d.month == first_day.month, "is_today": d == current,
             "activities": sorted(by_day.get(d, []), key=lambda a: ComplianceActivity.PRIORITY_ORDER[a.priority])}
            for d in week
        ])

    prev_month = first_day - timedelta(days=1)
    next_month = last_day + timedelta(days=1)
    query = request.GET.copy()
    for key in ("year", "month"):
        query.pop(key, None)
    return render(request, "compliance/calendar.html", {
        "form": form, "weeks": weeks, "month_start": first_day,
        "prev": {"year": prev_month.year, "month": prev_month.month},
        "next": {"year": next_month.year, "month": next_month.month},
        "filter_query": query.urlencode(),
        "month_total": month_activities.count(),
        "weekdays": ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"],
    })


@login_required_any
def upcoming_view(request):
    try:
        days = max(1, min(int(request.GET.get("days", 30)), 365))
    except ValueError:
        days = 30
    base = visible_activities(
        request.user, ComplianceActivity.objects.select_related("company", "activity_type", "assigned_to")
    )
    groups = [
        ("Overdue", "danger", base.overdue().order_by("due_date")),
        ("Due today", "warning", base.due_today().order_by("priority")),
        (f"Next {days} days", "info", base.upcoming(days=days).order_by("due_date")),
    ]
    return render(request, "compliance/upcoming.html", {"groups": groups, "days": days})


# ---------------------------------------------------------------------------
# Documents
# ---------------------------------------------------------------------------

@login_required_any
def document_list(request):
    documents = visible_documents(
        request.user, Document.objects.select_related("company", "activity__activity_type", "uploaded_by")
    )
    q = request.GET.get("q", "").strip()
    doc_type = request.GET.get("type", "")
    expiry = request.GET.get("expiry", "")
    if q:
        documents = documents.filter(Q(name__icontains=q) | Q(company__name__icontains=q)
                                     | Q(original_filename__icontains=q))
    if doc_type:
        documents = documents.filter(document_type=doc_type)
    if expiry == "expiring":
        documents = documents.expiring_soon()
    elif expiry == "expired":
        documents = documents.expired()
    page = Paginator(documents, 20).get_page(request.GET.get("page"))
    from .models import DOCUMENT_TYPE_CHOICES

    return render(request, "compliance/document_list.html", {
        "page_obj": page, "documents": page.object_list, "q": q, "doc_type": doc_type,
        "expiry": expiry, "type_choices": DOCUMENT_TYPE_CHOICES,
        "querystring": querystring_without_page(request),
    })


@editor_required
def document_upload(request):
    initial = {}
    activity = None
    if request.GET.get("activity"):
        activity = _get_visible_activity(request, request.GET["activity"])
        check_can_update_activity(request.user, activity)
        initial = {"activity": activity.pk, "company": activity.company_id,
                   "name": f"{activity.title} - {activity.company.name}"}
    elif request.GET.get("company"):
        initial = {"company": request.GET["company"]}

    form = DocumentForm(request.POST or None, request.FILES or None, user=request.user, initial=initial)
    if request.method == "POST":
        if form.is_valid():
            document = form.save(commit=False)
            if document.activity and not can_update_activity(request.user, document.activity):
                raise PermissionDenied("You cannot upload documents to this activity.")
            if request.user.is_analyst_role and document.company.assigned_analyst_id != request.user.pk \
                    and not document.activity:
                raise PermissionDenied("You can only upload documents for your assigned companies.")
            uploaded = request.FILES["file"]
            document.original_filename = uploaded.name[:255]
            document.file_size = uploaded.size
            document.uploaded_by = request.user
            document.save()
            log_action("document_uploaded", request.user, activity=document.activity,
                       company=document.company, obj=document,
                       message=f"Uploaded '{document.name}' ({document.get_document_type_display()}).")
            messages.success(request, f"Document '{document.name}' uploaded.")
            if document.activity:
                return redirect(f"{document.activity.get_absolute_url()}#documents")
            return redirect("compliance:document_list")
        messages.error(request, "Please correct the errors below.")
    return render(request, "compliance/document_form.html", {"form": form, "activity": activity})


@login_required_any
def document_download(request, pk):
    document = get_object_or_404(visible_documents(request.user), pk=pk)
    if not document.file_exists:
        messages.error(request, "Sorry, this file is missing from storage.")
        return redirect("compliance:document_list")
    filename = document.original_filename or document.file.name.rsplit("/", 1)[-1]
    return FileResponse(document.file.open("rb"), as_attachment=True, filename=filename)


@admin_required
def document_delete(request, pk):
    document = get_object_or_404(Document.objects.select_related("company", "activity"), pk=pk)
    if request.method == "POST":
        name = document.name
        log_action("document_deleted", request.user, activity=document.activity, company=document.company,
                   obj=document, message=f"Document '{name}' deleted.")
        document.file.delete(save=False)
        document.delete()
        messages.success(request, f"Document '{name}' deleted.")
        return redirect("compliance:document_list")
    return render(request, "core/confirm_delete.html", {
        "object": document, "object_type": "document",
        "details": "The stored file is deleted permanently.",
        "cancel_url": "/documents/",
    })


# ---------------------------------------------------------------------------
# Audit history (Admin)
# ---------------------------------------------------------------------------

@admin_required
def audit_log(request):
    logs = AuditLog.objects.select_related("actor", "company", "activity__activity_type")
    action = request.GET.get("action", "")
    actor = request.GET.get("actor", "")
    q = request.GET.get("q", "").strip()
    if action:
        logs = logs.filter(action=action)
    if actor:
        logs = logs.filter(actor_id=actor)
    if q:
        logs = logs.filter(Q(object_repr__icontains=q) | Q(message__icontains=q) | Q(company__name__icontains=q))
    page = Paginator(logs, 30).get_page(request.GET.get("page"))
    return render(request, "compliance/audit_log.html", {
        "page_obj": page, "logs": page.object_list,
        "action": action, "actor": actor, "q": q,
        "action_choices": AuditLog.ACTION_CHOICES,
        "actors": User.objects.filter(is_active=True),
        "querystring": querystring_without_page(request),
    })

