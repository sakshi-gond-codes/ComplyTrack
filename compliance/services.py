"""
Business logic for compliance activities.

Views stay thin: they validate forms and call these functions, which handle
audit history, completion rules, recurring occurrences and reminders.
"""

import logging

from django.core.exceptions import ValidationError
from django.core.mail import send_mail
from django.db import IntegrityError, transaction
from django.utils import timezone

from .models import (
    ActivityNote,
    AuditLog,
    ComplianceActivity,
    today,
)

logger = logging.getLogger("complytrack")

TRACKED_FIELDS = {
    "assigned_to": "Assigned to",
    "status": "Status",
    "due_date": "Due date",
    "start_date": "Start date",
    "priority": "Priority",
    "completion_date": "Completion date",
    "frequency": "Frequency",
    "activity_type": "Activity type",
    "company": "Company",
}


# ---------------------------------------------------------------------------
# Audit history
# ---------------------------------------------------------------------------

def log_action(action, actor=None, activity=None, company=None, obj=None, message="", changes=None):
    obj = obj or activity or company
    if activity is not None and company is None:
        company = activity.company
    return AuditLog.objects.create(
        action=action,
        actor=actor if getattr(actor, "is_authenticated", False) else None,
        activity=activity if activity is not None and activity.pk else None,
        company=company if company is not None and company.pk else None,
        object_type=obj._meta.verbose_name.title() if obj is not None else "",
        object_repr=str(obj)[:255] if obj is not None else "",
        message=message,
        changes=changes or {},
    )


def _display(instance, field):
    value = getattr(instance, field)
    if value is None or value == "":
        return "—"
    display = getattr(instance, f"get_{field}_display", None)
    if display:
        return display()
    if hasattr(value, "isoformat"):
        return value.strftime("%d %b %Y")
    return str(value)


def snapshot(activity):
    return {field: _display(activity, field) for field in TRACKED_FIELDS}


def log_activity_changes(activity, before, actor):
    """Compare a snapshot taken before the edit and write specific audit rows."""
    after = snapshot(activity)
    changes = {
        TRACKED_FIELDS[f]: [before[f], after[f]] for f in TRACKED_FIELDS if before[f] != after[f]
    }
    if not changes:
        return

    if before["assigned_to"] != after["assigned_to"]:
        log_action("assigned", actor, activity,
                   message=f"Assigned user changed from {before['assigned_to']} to {after['assigned_to']}.",
                   changes={"Assigned to": changes.pop("Assigned to")})
    if before["due_date"] != after["due_date"]:
        log_action("due_date_changed", actor, activity,
                   message=f"Due date changed from {before['due_date']} to {after['due_date']}.",
                   changes={"Due date": changes.pop("Due date")})
    if before["status"] != after["status"]:
        action = "completed" if activity.is_closed else "status_changed"
        status_changes = {"Status": changes.pop("Status")}
        message = f"Status changed from {before['status']} to {after['status']}."
        if "Completion date" in changes:  # report it in the same entry
            status_changes["Completion date"] = changes.pop("Completion date")
            if activity.completion_date:
                message += f" Completed on {after['completion_date']}."
        log_action(action, actor, activity, message=message, changes=status_changes)
    if changes:
        log_action("updated", actor, activity,
                   message="Updated " + ", ".join(changes.keys()) + ".", changes=changes)


# ---------------------------------------------------------------------------
# Activity lifecycle
# ---------------------------------------------------------------------------

def validate_activity_rules(activity):
    """Server-side business rules shared by forms, imports and services."""
    errors = {}
    if activity.start_date and activity.due_date and activity.due_date < activity.start_date:
        errors["due_date"] = "Due date cannot be earlier than the start date."
    if activity.status in ComplianceActivity.CLOSED_STATUSES and not activity.completion_date:
        errors["completion_date"] = "Completion date is required when the activity is Completed or Approved."
    if activity.completion_date:
        if activity.completion_date > today():
            errors["completion_date"] = "Completion date cannot be in the future."
        elif activity.start_date and activity.completion_date < activity.start_date:
            errors["completion_date"] = "Completion date cannot be earlier than the start date."
    if activity.frequency == "custom" and not activity.custom_frequency_days:
        errors["custom_frequency_days"] = "Enter the number of days for a custom frequency."
    if errors:
        raise ValidationError(errors)


def refresh_reminder_status(activity):
    activity.reminder_status = activity.calculated_reminder_status()


def create_activity(activity, actor):
    validate_activity_rules(activity)
    refresh_reminder_status(activity)
    activity.created_by = actor
    activity.save()
    log_action("created", actor, activity,
               message=f"Activity created and assigned to {activity.assigned_to or 'nobody'}; due {activity.due_date:%d %b %Y}.")
    return activity


def save_activity_changes(activity, before, actor):
    """Persist an edited activity (form already applied) and write audit rows."""
    validate_activity_rules(activity)
    if not activity.is_closed and activity.status != activity.STATUS_EXPIRED:
        if before["due_date"] != _display(activity, "due_date") and activity.reminder_status == "sent":
            activity.reminder_status = "not_due"  # new deadline -> new reminder
    refresh_reminder_status(activity)
    activity.save()
    log_activity_changes(activity, before, actor)
    return activity


def add_note(activity, author, text):
    note = ActivityNote.objects.create(activity=activity, author=author, text=text.strip())
    log_action("note_added", author, activity, message=text.strip()[:500])
    return note


class RecurrenceError(Exception):
    pass


@transaction.atomic
def create_next_occurrence(activity, actor):
    """
    Create the next occurrence of a completed recurring activity.

    Duplicate protection (three layers):
      1. row lock (select_for_update) so two clicks can't race,
      2. previous_occurrence is a OneToOne field -> only one "next" per activity,
      3. unique (company, activity_type, due_date) constraint in the database.
    """
    activity = ComplianceActivity.objects.select_for_update().get(pk=activity.pk)

    if not activity.is_recurring:
        raise RecurrenceError("This activity is not recurring.")
    if not activity.is_closed:
        raise RecurrenceError("Complete the activity before creating the next occurrence.")
    if activity.has_next_occurrence:
        raise RecurrenceError("The next occurrence has already been created.")

    next_due = activity.next_due_date
    if next_due is None:
        raise RecurrenceError("Could not calculate the next due date.")
    duration = activity.due_date - activity.start_date
    next_start = next_due - duration

    if ComplianceActivity.objects.filter(
        company=activity.company, activity_type=activity.activity_type, due_date=next_due
    ).exists():
        raise RecurrenceError(
            f"An activity of this type is already scheduled for {next_due:%d %b %Y}."
        )

    new_activity = ComplianceActivity(
        company=activity.company,
        activity_type=activity.activity_type,
        assigned_to=activity.assigned_to,
        start_date=next_start,
        due_date=next_due,
        priority=activity.priority,
        status=ComplianceActivity.STATUS_NOT_STARTED,
        frequency=activity.frequency,
        custom_frequency_days=activity.custom_frequency_days,
        reminder_days=activity.reminder_days,
        previous_occurrence=activity,
        created_by=actor,
    )
    refresh_reminder_status(new_activity)
    try:
        with transaction.atomic():
            new_activity.save()
    except IntegrityError as error:
        raise RecurrenceError("The next occurrence already exists.") from error

    log_action("recurring_created", actor, new_activity,
               message=f"Created from completed activity #{activity.pk}; next due {next_due:%d %b %Y}.")
    log_action("recurring_created", actor, activity,
               message=f"Next occurrence #{new_activity.pk} created for {next_due:%d %b %Y}.")
    return new_activity


# ---------------------------------------------------------------------------
# Reminders (console email backend in the demo)
# ---------------------------------------------------------------------------

def activities_needing_reminder(on=None):
    on = on or today()
    candidates = ComplianceActivity.objects.open().select_related("company", "activity_type", "assigned_to")
    return [
        a for a in candidates
        if a.assigned_to and a.assigned_to.email
        and a.reminder_status != "sent"
        and (a.due_date - on).days <= a.reminder_days
    ]


def send_due_reminders(actor=None, on=None):
    """Email each assigned user about upcoming/overdue work. Returns count sent."""
    sent = 0
    for activity in activities_needing_reminder(on):
        subject = f"[ComplyTrack] {activity.deadline_label}: {activity.title} - {activity.company.name}"
        body = (
            f"Hello {activity.assigned_to},\n\n"
            f"Compliance activity: {activity.title}\n"
            f"Company: {activity.company.name}\n"
            f"Due date: {activity.due_date:%d %b %Y} ({activity.deadline_label})\n"
            f"Priority: {activity.get_priority_display()}\n"
            f"Status: {activity.get_status_display()}\n\n"
            "Please update the activity in ComplyTrack.\n"
            "(Demo email - fictional data)"
        )
        send_mail(subject, body, None, [activity.assigned_to.email], fail_silently=True)
        activity.reminder_status = "sent"
        activity.reminder_sent_at = timezone.now()
        activity.save(update_fields=["reminder_status", "reminder_sent_at", "updated_at"])
        log_action("reminder_sent", actor, activity,
                   message=f"Reminder emailed to {activity.assigned_to.email}.")
        sent += 1
    logger.info("Sent %s reminder(s)", sent)
    return sent


def refresh_all_reminder_statuses():
    """Recalculate not_due/pending flags (used by the seed and reminder command)."""
    updated = 0
    for activity in ComplianceActivity.objects.all():
        new_status = activity.calculated_reminder_status()
        if new_status != activity.reminder_status:
            activity.reminder_status = new_status
            activity.save(update_fields=["reminder_status"])
            updated += 1
    return updated
