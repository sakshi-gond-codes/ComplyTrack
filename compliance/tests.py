from datetime import date, timedelta

from django.core import mail
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction
from django.urls import reverse

from compliance.models import (
    ActivityNote,
    AuditLog,
    ComplianceActivity,
    Document,
    add_months,
    next_date,
    today,
)
from compliance.services import (
    RecurrenceError,
    create_next_occurrence,
    send_due_reminders,
    validate_activity_rules,
)
from core.demo_data import make_pdf, make_png
from core.testing import ComplyTrackTestCase


def activity_post_data(test, **overrides):
    t = today()
    data = {
        "company": test.company.pk, "activity_type": test.yearly_type.pk, "assigned_to": test.analyst.pk,
        "priority": "high", "status": "not_started", "start_date": t.isoformat(),
        "due_date": (t + timedelta(days=20)).isoformat(), "completion_date": "",
        "frequency": "yearly", "custom_frequency_days": "", "reminder_days": 30, "notes": "",
    }
    data.update(overrides)
    return data


# ---------------------------------------------------------------------------
# Deadline calculations
# ---------------------------------------------------------------------------

class DeadlineCalculationTests(ComplyTrackTestCase):
    def test_deadline_states(self):
        overdue = self.make_activity(due_in=-3, status="in_progress")
        due_today = self.make_activity(due_in=0, activity_type=self.monthly_type)
        upcoming = self.make_activity(due_in=5, company=self.other_company)
        later = self.make_activity(due_in=40, company=self.other_company, activity_type=self.monthly_type)
        self.assertEqual(overdue.deadline_state, "overdue")
        self.assertEqual(overdue.deadline_label, "Overdue by 3 days")
        self.assertEqual(due_today.deadline_state, "due_today")
        self.assertEqual(upcoming.deadline_state, "upcoming")
        self.assertEqual(later.deadline_state, "on_track")

    def test_completed_and_expired_are_never_overdue(self):
        done = self.make_activity(due_in=-10, status="completed", completion_date=today() - timedelta(days=12))
        expired = self.make_activity(due_in=-10, status="expired", activity_type=self.monthly_type)
        self.assertEqual(done.deadline_state, "completed")
        self.assertEqual(expired.deadline_state, "expired")
        self.assertNotIn(done, ComplianceActivity.objects.overdue())
        self.assertNotIn(expired, ComplianceActivity.objects.overdue())

    def test_queryset_groups(self):
        self.make_activity(due_in=-1)
        self.make_activity(due_in=0, activity_type=self.monthly_type)
        self.make_activity(due_in=7, company=self.other_company)
        self.make_activity(due_in=8, company=self.other_company, activity_type=self.monthly_type)
        qs = ComplianceActivity.objects
        self.assertEqual(qs.overdue().count(), 1)
        self.assertEqual(qs.due_today().count(), 1)
        self.assertEqual(qs.upcoming().count(), 1)  # 7 days included, 8 excluded

    def test_overdue_is_not_a_stored_status(self):
        statuses = [code for code, _ in ComplianceActivity.STATUS_CHOICES]
        self.assertNotIn("overdue", statuses)

    def test_add_months_clamps_day(self):
        self.assertEqual(add_months(date(2026, 1, 31), 1), date(2026, 2, 28))
        self.assertEqual(add_months(date(2028, 1, 31), 1), date(2028, 2, 29))
        self.assertEqual(add_months(date(2026, 11, 15), 3), date(2027, 2, 15))
        self.assertEqual(next_date(date(2026, 1, 1), "custom", 45), date(2026, 2, 15))
        self.assertIsNone(next_date(date(2026, 1, 1), "one_time"))


# ---------------------------------------------------------------------------
# Validation rules
# ---------------------------------------------------------------------------

class ValidationRuleTests(ComplyTrackTestCase):
    def test_due_date_before_start_date_rejected(self):
        activity = ComplianceActivity(start_date=today(), due_date=today() - timedelta(days=1))
        with self.assertRaises(ValidationError):
            validate_activity_rules(activity)

    def test_completed_requires_completion_date(self):
        activity = ComplianceActivity(start_date=today(), due_date=today(), status="completed")
        with self.assertRaises(ValidationError) as ctx:
            validate_activity_rules(activity)
        self.assertIn("completion_date", ctx.exception.message_dict)

    def test_database_check_constraint(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            ComplianceActivity.objects.create(
                company=self.company, activity_type=self.yearly_type,
                start_date=today(), due_date=today() - timedelta(days=5),
            )

    def test_form_rejects_bad_dates(self):
        self.login(self.admin)
        response = self.client.post(reverse("compliance:activity_create"), activity_post_data(
            self, due_date=(today() - timedelta(days=1)).isoformat()))
        self.assertContains(response, "Due date cannot be earlier than the start date")
        response = self.client.post(reverse("compliance:activity_create"), activity_post_data(self, status="completed"))
        self.assertContains(response, "Completion date is required")
        self.assertEqual(ComplianceActivity.objects.count(), 0)


# ---------------------------------------------------------------------------
# Activity CRUD + permissions
# ---------------------------------------------------------------------------

class ActivityCrudTests(ComplyTrackTestCase):
    def test_admin_creates_activity_with_audit(self):
        self.login(self.admin)
        response = self.client.post(reverse("compliance:activity_create"), activity_post_data(self))
        activity = ComplianceActivity.objects.get()
        self.assertRedirects(response, activity.get_absolute_url())
        self.assertEqual(activity.created_by, self.admin)
        self.assertTrue(AuditLog.objects.filter(activity=activity, action="created").exists())

    def test_duplicate_activity_rejected(self):
        existing = self.make_activity(due_in=20)
        self.login(self.admin)
        response = self.client.post(reverse("compliance:activity_create"), activity_post_data(
            self, due_date=existing.due_date.isoformat()))
        self.assertContains(response, "already has this activity type due on the same date")
        self.assertEqual(ComplianceActivity.objects.count(), 1)

    def test_admin_edit_writes_specific_audit_rows(self):
        activity = self.make_activity(due_in=20)
        self.login(self.admin)
        self.client.post(reverse("compliance:activity_edit", args=[activity.pk]), activity_post_data(
            self, assigned_to=self.other_analyst.pk, due_date=(today() + timedelta(days=25)).isoformat(),
            status="in_progress"))
        actions = set(AuditLog.objects.filter(activity=activity).values_list("action", flat=True))
        self.assertTrue({"assigned", "due_date_changed", "status_changed"} <= actions)

    def test_admin_deletes_activity(self):
        activity = self.make_activity()
        self.login(self.admin)
        self.client.post(reverse("compliance:activity_delete", args=[activity.pk]))
        self.assertFalse(ComplianceActivity.objects.filter(pk=activity.pk).exists())
        self.assertTrue(AuditLog.objects.filter(action="deleted", company=self.company).exists())

    def test_analyst_updates_own_activity(self):
        activity = self.make_activity()
        self.login(self.analyst)
        self.client.post(reverse("compliance:activity_progress", args=[activity.pk]),
                         {"status": "in_progress", "note": "Started collecting documents."})
        activity.refresh_from_db()
        self.assertEqual(activity.status, "in_progress")
        self.assertEqual(ActivityNote.objects.get(activity=activity).text, "Started collecting documents.")

    def test_analyst_cannot_touch_other_analysts_activity(self):
        activity = self.make_activity(company=self.other_company, assigned_to=self.other_analyst)
        self.login(self.analyst)
        self.assertEqual(self.client.get(activity.get_absolute_url()).status_code, 404)
        response = self.client.post(reverse("compliance:activity_progress", args=[activity.pk]), {"status": "completed"})
        self.assertEqual(response.status_code, 404)
        activity.refresh_from_db()
        self.assertEqual(activity.status, "not_started")

    def test_analyst_cannot_create_edit_or_delete(self):
        activity = self.make_activity()
        self.login(self.analyst)
        self.assertEqual(self.client.post(reverse("compliance:activity_create"), activity_post_data(self)).status_code, 403)
        self.assertEqual(self.client.post(reverse("compliance:activity_edit", args=[activity.pk]), {}).status_code, 403)
        self.assertEqual(self.client.post(reverse("compliance:activity_delete", args=[activity.pk])).status_code, 403)

    def test_filters(self):
        overdue = self.make_activity(due_in=-2)
        self.make_activity(due_in=30, activity_type=self.monthly_type, priority="low")
        self.login(self.admin)
        url = reverse("compliance:activity_list")
        self.assertEqual(list(self.client.get(url, {"deadline": "overdue"}).context["activities"]), [overdue])
        self.assertEqual(self.client.get(url, {"priority": "low"}).context["result_count"], 1)
        self.assertEqual(self.client.get(url, {"category": "tax"}).context["result_count"], 1)
        self.assertEqual(self.client.get(url, {"q": "REG-TEST-0001"}).context["result_count"], 2)
        self.assertEqual(self.client.get(url, {"assigned_to": self.other_analyst.pk}).context["result_count"], 0)
        due_from = (today() + timedelta(days=10)).isoformat()
        self.assertEqual(self.client.get(url, {"due_from": due_from}).context["result_count"], 1)


class ViewerReadOnlyTests(ComplyTrackTestCase):
    def test_viewer_can_read(self):
        activity = self.make_activity()
        self.login(self.viewer)
        for url in (reverse("core:dashboard"), reverse("compliance:activity_list"), activity.get_absolute_url(),
                    reverse("companies:list"), reverse("compliance:calendar"), reverse("core:reports"),
                    reverse("compliance:document_list")):
            self.assertEqual(self.client.get(url).status_code, 200, url)

    def test_viewer_cannot_write_anything(self):
        activity = self.make_activity()
        self.login(self.viewer)
        posts = [
            reverse("compliance:activity_progress", args=[activity.pk]),
            reverse("compliance:activity_add_note", args=[activity.pk]),
            reverse("compliance:activity_create_next", args=[activity.pk]),
            reverse("compliance:document_upload"),
            reverse("compliance:activity_create"),
            reverse("core:import_data", args=["companies"]),
            reverse("core:send_reminders"),
        ]
        for url in posts:
            self.assertEqual(self.client.post(url, {"status": "completed", "text": "hack"}).status_code, 403, url)
        self.assertEqual(self.client.get(reverse("core:export_activities")).status_code, 403)
        activity.refresh_from_db()
        self.assertEqual(activity.status, "not_started")
        self.assertFalse(ActivityNote.objects.exists())

    def test_viewer_page_hides_progress_form(self):
        activity = self.make_activity()
        self.login(self.viewer)
        response = self.client.get(activity.get_absolute_url())
        self.assertNotContains(response, "Save progress")
        self.assertContains(response, "read-only access")


# ---------------------------------------------------------------------------
# Recurring activities
# ---------------------------------------------------------------------------

class RecurringActivityTests(ComplyTrackTestCase):
    def complete(self, activity):
        activity.status = "completed"
        activity.completion_date = today()
        activity.save()
        return activity

    def test_completing_creates_next_occurrence_with_correct_date(self):
        activity = self.make_activity(activity_type=self.monthly_type, due_in=0)
        self.login(self.analyst)
        self.client.post(reverse("compliance:activity_progress", args=[activity.pk]), {
            "status": "completed", "completion_date": today().isoformat(), "create_next": "on"})
        activity.refresh_from_db()
        nxt = activity.next_occurrence
        self.assertEqual(nxt.due_date, add_months(activity.due_date, 1))
        self.assertEqual(nxt.due_date - nxt.start_date, activity.due_date - activity.start_date)
        self.assertEqual(nxt.status, "not_started")
        self.assertEqual(nxt.assigned_to, self.analyst)
        self.assertTrue(AuditLog.objects.filter(activity=nxt, action="recurring_created").exists())

    def test_each_frequency(self):
        cases = {"quarterly": 3, "half_yearly": 6, "yearly": 12}
        for offset, (frequency, months) in enumerate(cases.items()):
            activity = self.complete(self.make_activity(due_in=-offset - 1, frequency=frequency,
                                                        activity_type=self.monthly_type))
            nxt = create_next_occurrence(activity, self.admin)
            self.assertEqual(nxt.due_date, add_months(activity.due_date, months))

    def test_custom_frequency(self):
        activity = self.complete(self.make_activity(frequency="custom", custom_frequency_days=45))
        self.assertEqual(create_next_occurrence(activity, self.admin).due_date,
                         activity.due_date + timedelta(days=45))

    def test_duplicate_next_occurrence_prevented(self):
        activity = self.complete(self.make_activity(activity_type=self.monthly_type))
        create_next_occurrence(activity, self.admin)
        with self.assertRaises(RecurrenceError):
            create_next_occurrence(activity, self.admin)
        self.login(self.analyst)
        response = self.client.post(reverse("compliance:activity_create_next", args=[activity.pk]), follow=True)
        self.assertContains(response, "already been created")
        self.assertEqual(ComplianceActivity.objects.filter(activity_type=self.monthly_type).count(), 2)

    def test_existing_activity_on_next_date_blocks_creation(self):
        activity = self.complete(self.make_activity(activity_type=self.monthly_type, due_in=-1))
        ComplianceActivity.objects.create(
            company=self.company, activity_type=self.monthly_type, start_date=today(),
            due_date=activity.next_due_date,
        )
        with self.assertRaises(RecurrenceError):
            create_next_occurrence(activity, self.admin)

    def test_open_or_one_time_activity_cannot_recur(self):
        with self.assertRaises(RecurrenceError):
            create_next_occurrence(self.make_activity(), self.admin)  # not completed
        one_time = self.complete(self.make_activity(frequency="one_time", activity_type=self.monthly_type))
        with self.assertRaises(RecurrenceError):
            create_next_occurrence(one_time, self.admin)


# ---------------------------------------------------------------------------
# Documents
# ---------------------------------------------------------------------------

class DocumentTests(ComplyTrackTestCase):
    def upload(self, filename, content, content_type="application/pdf", activity=None, **extra):
        data = {"name": "Test document", "document_type": "filing_receipt", "company": self.company.pk,
                "activity": activity.pk if activity else "", "expiry_date": "",
                "file": SimpleUploadedFile(filename, content, content_type=content_type)}
        data.update(extra)
        return self.client.post(reverse("compliance:document_upload"), data, follow=True)

    def test_analyst_uploads_valid_pdf_and_audit_logged(self):
        activity = self.make_activity()
        self.login(self.analyst)
        self.upload("receipt.pdf", make_pdf("Receipt", ["demo"]), activity=activity)
        document = Document.objects.get()
        self.assertEqual(document.uploaded_by, self.analyst)
        self.assertEqual(document.original_filename, "receipt.pdf")
        self.assertTrue(AuditLog.objects.filter(activity=activity, action="document_uploaded").exists())
        self.assertEqual(activity.missing_required_documents, [])

    def test_all_allowed_types(self):
        self.login(self.admin)
        from core.demo_data import make_csv, make_xlsx

        files = [("a.png", make_png(), "image/png"), ("b.csv", make_csv([["a", "b"]]), "text/csv"),
                 ("c.xlsx", make_xlsx([["x"]]), "application/octet-stream"),
                 ("d.jpg", b"\xff\xd8\xff\xe0" + b"0" * 100, "image/jpeg")]
        for name, content, ctype in files:
            self.upload(name, content, ctype)
        self.assertEqual(Document.objects.count(), 4)

    def test_rejects_wrong_extension_fake_content_and_empty(self):
        self.login(self.admin)
        self.assertContains(self.upload("run.exe", b"MZ...", "application/octet-stream"), "Allowed file types")
        self.assertContains(self.upload("fake.pdf", b"just text"), "not a valid PDF")
        self.assertContains(self.upload("fake.png", b"not a png", "image/png"), "not a valid PNG")
        self.assertContains(self.upload("empty.pdf", b""), "empty")
        self.assertEqual(Document.objects.count(), 0)

    def test_rejects_oversized_file(self):
        self.login(self.admin)
        with self.settings(MAX_UPLOAD_SIZE_MB=1):
            response = self.upload("big.pdf", b"%PDF-1.4\n" + b"0" * (1024 * 1024 + 10))
        self.assertContains(response, "cannot be more than 1 MB")

    def test_activity_must_match_company(self):
        activity = self.make_activity(company=self.other_company, assigned_to=self.other_analyst)
        self.login(self.admin)
        response = self.upload("x.pdf", make_pdf("x", []), activity=activity)
        self.assertContains(response, "belongs to a different company")

    def test_download_permissions(self):
        self.login(self.admin)
        self.upload("x.pdf", make_pdf("x", []))
        document = Document.objects.get()
        url = reverse("compliance:document_download", args=[document.pk])
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertIn("attachment", response["Content-Disposition"])
        self.assertTrue(b"".join(response.streaming_content).startswith(b"%PDF"))
        self.login(self.other_analyst)  # not their company
        self.assertEqual(self.client.get(url).status_code, 404)
        self.login(self.viewer)  # read-only may download
        self.assertEqual(self.client.get(url).status_code, 200)

    def test_required_documents_warning_on_completion(self):
        activity = self.make_activity(due_in=0)
        self.login(self.analyst)
        response = self.client.post(reverse("compliance:activity_progress", args=[activity.pk]), {
            "status": "completed", "completion_date": today().isoformat(), "create_next": ""}, follow=True)
        self.assertContains(response, "required documents are missing: Filing receipt")


# ---------------------------------------------------------------------------
# Audit history + reminders
# ---------------------------------------------------------------------------

class AuditAndReminderTests(ComplyTrackTestCase):
    def test_audit_page_admin_only(self):
        self.make_activity()
        self.login(self.admin)
        self.assertEqual(self.client.get(reverse("compliance:audit_log")).status_code, 200)
        for user in (self.analyst, self.viewer):
            self.login(user)
            self.assertEqual(self.client.get(reverse("compliance:audit_log")).status_code, 403)

    def test_note_creates_audit_entry_with_actor(self):
        activity = self.make_activity()
        self.login(self.analyst)
        self.client.post(reverse("compliance:activity_add_note", args=[activity.pk]), {"text": "Called the client."})
        log = AuditLog.objects.get(activity=activity, action="note_added")
        self.assertEqual(log.actor, self.analyst)
        self.assertIn("Called the client.", log.message)

    def test_reminders_sent_once(self):
        self.make_activity(due_in=3)              # inside 30-day reminder window
        self.make_activity(due_in=-2, activity_type=self.monthly_type)  # overdue
        self.make_activity(due_in=200, company=self.other_company)      # too early
        self.assertEqual(send_due_reminders(), 2)
        self.assertEqual(len(mail.outbox), 2)
        self.assertIn("ComplyTrack", mail.outbox[0].subject)
        self.assertEqual(send_due_reminders(), 0)  # not sent twice
        self.assertEqual(AuditLog.objects.filter(action="reminder_sent").count(), 2)
