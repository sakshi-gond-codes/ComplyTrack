import io
from datetime import timedelta

from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from openpyxl import load_workbook

from companies.models import Company
from compliance.models import AuditLog, ComplianceActivity, Document, today
from core.demo_data import make_csv, make_pdf, make_xlsx
from core.testing import ComplyTrackTestCase

COMPANY_HEADER = ["name", "registration_number", "industry", "country", "state", "contact_person",
                  "email", "phone", "status", "assigned_analyst_username"]
ACTIVITY_HEADER = ["company_registration_number", "activity_type", "assigned_to_username", "start_date",
                   "due_date", "priority", "status", "completion_date", "frequency", "notes"]


def csv_file(rows, name="data.csv"):
    return SimpleUploadedFile(name, make_csv(rows), content_type="text/csv")


class ImportTests(ComplyTrackTestCase):
    def setUp(self):
        self.login(self.admin)

    def post(self, kind, upload):
        return self.client.post(reverse("core:import_data", args=[kind]), {"file": upload}, follow=True)

    def test_import_companies_success(self):
        response = self.post("companies", csv_file([
            COMPANY_HEADER,
            ["Import One Ltd", "reg-imp-001", "Retail & E-commerce", "India", "Goa", "", "a@one.example", "", "Active", "t_analyst"],
            ["Import Two Ltd", "REG-IMP-002", "logistics", "India", "", "", "", "", "", ""],
        ]))
        self.assertContains(response, "Imported 2 companies successfully")
        self.assertEqual(Company.objects.get(registration_number="REG-IMP-001").assigned_analyst, self.analyst)
        self.assertEqual(AuditLog.objects.filter(action="imported").count(), 2)

    def test_import_companies_row_errors_and_nothing_saved(self):
        response = self.post("companies", csv_file([
            COMPANY_HEADER,
            ["Good Row Ltd", "REG-IMP-100", "retail", "India", "", "", "", "", "active", ""],
            ["Dup Existing", "REG-TEST-0001", "retail", "India", "", "", "", "", "active", ""],
            ["", "REG-IMP-101", "space", "", "", "", "bad-email", "", "sleeping", "ghost"],
            ["Dup In File", "REG-IMP-100", "retail", "India", "", "", "", "", "active", ""],
        ]))
        self.assertContains(response, "Nothing was imported")
        result = response.context["result"]
        rows = {row for row, _, _ in result.errors}
        self.assertEqual(rows, {3, 4, 5})
        messages = " ".join(m for _, _, m in result.errors)
        for text in ("already exists", "required", "Invalid industry", "not a valid email",
                     "Invalid status", "No active analyst", "also appears on row 2"):
            self.assertIn(text, messages)
        self.assertFalse(Company.objects.filter(registration_number="REG-IMP-100").exists())

    def test_missing_required_column(self):
        response = self.post("companies", csv_file([["name", "country"], ["X", "India"]]))
        self.assertEqual(response.context["result"].missing_columns, ["registration_number"])

    def test_import_activities_success_from_xlsx(self):
        due = (today() + timedelta(days=30)).isoformat()
        content = make_xlsx([
            ACTIVITY_HEADER,
            ["REG-TEST-0001", "Annual Return Filing", "t_analyst", today().isoformat(), due, "High", "Not Started", "", "Yearly", "x"],
        ])
        response = self.post("activities", SimpleUploadedFile("acts.xlsx", content))
        self.assertContains(response, "Imported 1 compliance activities successfully")
        activity = ComplianceActivity.objects.get()
        self.assertEqual((activity.priority, activity.frequency), ("high", "yearly"))

    def test_import_activities_validation(self):
        t = today()
        existing = self.make_activity(due_in=30)
        response = self.post("activities", csv_file([
            ACTIVITY_HEADER,
            ["REG-NOPE", "Annual Return Filing", "", t.isoformat(), t.isoformat(), "", "", "", "", ""],
            ["REG-TEST-0001", "Unknown Type", "", t.isoformat(), t.isoformat(), "", "", "", "", ""],
            ["REG-TEST-0001", "GST Return Filing", "nobody", "2026-13-45", t.isoformat(), "urgent", "", "", "", ""],
            ["REG-TEST-0001", "GST Return Filing", "", t.isoformat(), (t - timedelta(days=1)).isoformat(), "", "completed", "", "", ""],
            ["REG-TEST-0001", "Annual Return Filing", "", t.isoformat(), existing.due_date.isoformat(), "", "", "", "", ""],
        ]))
        messages = " ".join(m for _, _, m in response.context["result"].errors)
        for text in ("No company", "Unknown activity type", "No active analyst", "not a valid date",
                     "Invalid priority", "Due date cannot be earlier", "Completion date is required", "Duplicate"):
            self.assertIn(text, messages)
        self.assertEqual(ComplianceActivity.objects.count(), 1)

    def test_rejects_non_csv(self):
        response = self.post("companies", SimpleUploadedFile("x.pdf", make_pdf("x", [])))
        self.assertContains(response, "Please upload a .csv or .xlsx file")

    def test_template_download(self):
        response = self.client.get(reverse("core:import_template", args=["activities"]))
        self.assertIn("company_registration_number", response.content.decode("utf-8-sig"))

    def test_import_admin_only(self):
        self.login(self.analyst)
        self.assertEqual(self.client.get(reverse("core:import_data", args=["companies"])).status_code, 403)


class ExportTests(ComplyTrackTestCase):
    def setUp(self):
        self.login(self.admin)
        self.overdue = self.make_activity(due_in=-5)
        self.make_activity(due_in=20, activity_type=self.monthly_type)

    def test_export_activities_csv_keeps_filters(self):
        response = self.client.get(reverse("core:export_activities"), {"deadline": "overdue", "format": "csv"})
        self.assertEqual(response["Content-Type"], "text/csv; charset=utf-8")
        lines = response.content.decode("utf-8-sig").strip().splitlines()
        self.assertEqual(len(lines), 2)  # header + the one overdue activity
        self.assertIn("Overdue by 5 days", lines[1])

    def test_export_companies_xlsx(self):
        response = self.client.get(reverse("core:export_companies"), {"format": "xlsx", "q": "Testwell"})
        sheet = load_workbook(io.BytesIO(response.content)).active
        self.assertEqual(sheet["A1"].value, "Name")
        self.assertEqual(sheet["A2"].value, "Testwell Analytics Pvt Ltd")
        self.assertEqual(sheet.max_row, 2)

    def test_report_export_workbook(self):
        response = self.client.get(reverse("core:report_export"))
        workbook = load_workbook(io.BytesIO(response.content))
        self.assertEqual(workbook.sheetnames[:3], ["Summary", "By analyst", "By company"])

    def test_export_permissions(self):
        self.login(self.analyst)
        self.assertEqual(self.client.get(reverse("core:export_activities")).status_code, 403)
        self.assertEqual(self.client.get(reverse("core:report_export")).status_code, 200)
        self.login(self.viewer)
        self.assertEqual(self.client.get(reverse("core:report_export")).status_code, 403)


class DashboardReportTests(ComplyTrackTestCase):
    def test_dashboard_cards(self):
        self.make_activity(due_in=-1)
        self.make_activity(due_in=0, activity_type=self.monthly_type)
        self.make_activity(due_in=3, company=self.other_company)
        self.make_activity(due_in=-3, company=self.other_company, activity_type=self.monthly_type,
                           status="completed", completion_date=today())
        self.login(self.admin)
        cards = self.client.get(reverse("core:dashboard")).context["cards"]
        self.assertEqual((cards["overdue"], cards["due_today"], cards["due_week"], cards["completed_month"]),
                         (1, 1, 1, 1))
        self.assertEqual(cards["companies"], 2)

    def test_analyst_dashboard_scoped(self):
        self.make_activity(due_in=-1)
        self.make_activity(due_in=-1, company=self.other_company, assigned_to=self.other_analyst)
        self.login(self.analyst)
        cards = self.client.get(reverse("core:dashboard")).context["cards"]
        self.assertEqual((cards["overdue"], cards["companies"]), (1, 1))

    def test_notification_counts_in_navbar(self):
        self.make_activity(due_in=-1)
        self.make_activity(due_in=0, activity_type=self.monthly_type)
        self.login(self.analyst)
        response = self.client.get(reverse("core:notifications"))
        self.assertEqual(response.context["notifications"]["total"], 2)

    def test_reports_page(self):
        self.make_activity(due_in=-10, status="completed", completion_date=today() - timedelta(days=12))
        self.make_activity(due_in=-5, activity_type=self.monthly_type)
        self.login(self.admin)
        data = self.client.get(reverse("core:reports")).context
        self.assertEqual(data["summary"]["completion_rate"], 50.0)
        self.assertEqual(data["summary"]["on_time_rate"], 100.0)
        self.assertEqual(data["summary"]["overdue_now"], 1)
        analyst_row = next(a for a in data["analysts"] if a["name"] == str(self.analyst))
        self.assertEqual((analyst_row["assigned"], analyst_row["completed"]), (2, 1))

    def test_calendar_and_upcoming(self):
        activity = self.make_activity(due_in=1)
        self.login(self.admin)
        due = activity.due_date
        response = self.client.get(reverse("compliance:calendar"), {"year": due.year, "month": due.month})
        self.assertContains(response, activity.get_absolute_url())
        self.assertContains(self.client.get(reverse("compliance:upcoming")), activity.get_absolute_url())

    def test_custom_404(self):
        self.login(self.admin)
        response = self.client.get("/does-not-exist/")
        self.assertEqual(response.status_code, 404)


class CompleteWorkflowTests(ComplyTrackTestCase):
    """Company creation -> assignment -> reminder -> document -> notes -> status -> completion -> next -> report."""

    def test_full_workflow(self):
        t = today()

        # 1. Admin creates a company
        self.login(self.admin)
        self.client.post(reverse("companies:create"), {
            "name": "Workflow Demo Pvt Ltd", "registration_number": "REG-WF-0001", "industry": "fintech",
            "country": "India", "state": "Delhi", "contact_person": "", "email": "", "phone": "",
            "status": "active", "assigned_analyst": self.analyst.pk,
        })
        company = Company.objects.get(registration_number="REG-WF-0001")

        # 2. Admin assigns a monthly activity due in 3 days
        self.client.post(reverse("compliance:activity_create"), {
            "company": company.pk, "activity_type": self.monthly_type.pk, "assigned_to": self.analyst.pk,
            "priority": "critical", "status": "not_started", "start_date": t.isoformat(),
            "due_date": (t + timedelta(days=3)).isoformat(), "completion_date": "", "frequency": "monthly",
            "custom_frequency_days": "", "reminder_days": 5, "notes": "",
        })
        activity = ComplianceActivity.objects.get(company=company)
        self.assertEqual(activity.deadline_state, "upcoming")
        self.assertEqual(activity.reminder_status, "pending")

        # 3. Deadline reminder appears for the analyst and is emailed
        self.login(self.analyst)
        self.assertEqual(self.client.get(reverse("core:notifications")).context["notifications"]["due_week"], 1)
        self.login(self.admin)
        self.client.post(reverse("core:send_reminders"))
        activity.refresh_from_db()
        self.assertEqual(activity.reminder_status, "sent")

        # 4. Analyst uploads a supporting document
        self.login(self.analyst)
        self.client.post(reverse("compliance:document_upload"), {
            "name": "GST receipt", "document_type": "filing_receipt", "company": company.pk,
            "activity": activity.pk, "expiry_date": "",
            "file": SimpleUploadedFile("gst.pdf", make_pdf("GST receipt", ["demo"])),
        })
        self.assertEqual(Document.objects.filter(activity=activity).count(), 1)

        # 5. Analyst adds a note
        self.client.post(reverse("compliance:activity_add_note", args=[activity.pk]), {"text": "Return filed on portal."})

        # 6. Status update -> Submitted
        self.client.post(reverse("compliance:activity_progress", args=[activity.pk]), {"status": "submitted"})
        activity.refresh_from_db()
        self.assertEqual(activity.status, "submitted")

        # 7. Completion + automatic next occurrence
        response = self.client.post(reverse("compliance:activity_progress", args=[activity.pk]), {
            "status": "completed", "completion_date": t.isoformat(), "create_next": "on"}, follow=True)
        self.assertContains(response, "Next occurrence created")
        activity.refresh_from_db()
        self.assertEqual(activity.deadline_state, "completed")
        self.assertEqual(activity.next_occurrence.due_date.month, (activity.due_date.month % 12) + 1)

        # 8. Full audit trail exists
        actions = set(AuditLog.objects.filter(activity=activity).values_list("action", flat=True))
        for expected in ("created", "reminder_sent", "document_uploaded", "note_added",
                         "status_changed", "completed", "recurring_created"):
            self.assertIn(expected, actions)

        # 9. Reporting reflects the completion
        report = self.client.get(reverse("core:reports")).context
        self.assertGreaterEqual(report["summary"]["completed"], 1)
        self.assertEqual(report["summary"]["on_time_rate"], 100.0)
