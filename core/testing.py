"""Shared helpers for the automated tests."""

import shutil
import tempfile
from datetime import timedelta

from django.test import TestCase, override_settings

from accounts.models import User
from companies.models import Company
from compliance.models import ActivityType, ComplianceActivity, today

TEMP_MEDIA = tempfile.mkdtemp(prefix="complytrack_test_media_")
PASSWORD = "TestPass@12345"


@override_settings(MEDIA_ROOT=TEMP_MEDIA, EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class ComplyTrackTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_user("t_admin", "admin@test.example", PASSWORD, role="admin",
                                             first_name="Test", last_name="Admin")
        cls.analyst = User.objects.create_user("t_analyst", "analyst@test.example", PASSWORD, role="analyst",
                                               first_name="Ana", last_name="Lyst")
        cls.other_analyst = User.objects.create_user("t_analyst2", "analyst2@test.example", PASSWORD,
                                                     role="analyst", first_name="Other", last_name="Analyst")
        cls.viewer = User.objects.create_user("t_viewer", "viewer@test.example", PASSWORD, role="viewer")

        cls.company = Company.objects.create(
            name="Testwell Analytics Pvt Ltd", registration_number="REG-TEST-0001",
            industry="technology", country="India", assigned_analyst=cls.analyst,
        )
        cls.other_company = Company.objects.create(
            name="Elsewhere Holdings Ltd", registration_number="REG-TEST-0002",
            industry="banking", country="India", assigned_analyst=cls.other_analyst,
        )
        cls.yearly_type = ActivityType.objects.create(
            name="Annual Return Filing", category="filing", default_frequency="yearly",
            default_reminder_days=30, required_document_types=["filing_receipt"],
        )
        cls.monthly_type = ActivityType.objects.create(
            name="GST Return Filing", category="tax", default_frequency="monthly", default_reminder_days=5,
        )

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(TEMP_MEDIA, ignore_errors=True)

    def make_activity(self, company=None, activity_type=None, due_in=10, status="not_started",
                      assigned_to=None, frequency=None, **kwargs):
        activity_type = activity_type or self.yearly_type
        due = today() + timedelta(days=due_in)
        return ComplianceActivity.objects.create(
            company=company or self.company,
            activity_type=activity_type,
            assigned_to=assigned_to if assigned_to is not None else self.analyst,
            start_date=kwargs.pop("start_date", due - timedelta(days=30)),
            due_date=due,
            status=status,
            frequency=frequency or activity_type.default_frequency,
            **kwargs,
        )

    def login(self, user):
        self.client.force_login(user)
