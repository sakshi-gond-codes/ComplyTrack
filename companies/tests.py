from django.urls import reverse

from companies.models import Company
from compliance.models import AuditLog
from core.testing import ComplyTrackTestCase

VALID = {
    "name": "Brand New Co Pvt Ltd", "registration_number": "reg-new-0099", "industry": "retail",
    "country": "India", "state": "Kerala", "contact_person": "A Person", "email": "a@new.example",
    "phone": "+91 1", "status": "active", "assigned_analyst": "",
}


class CompanyCrudTests(ComplyTrackTestCase):
    def test_admin_creates_company_and_audit_is_written(self):
        self.login(self.admin)
        response = self.client.post(reverse("companies:create"), VALID)
        company = Company.objects.get(name="Brand New Co Pvt Ltd")
        self.assertRedirects(response, company.get_absolute_url())
        self.assertEqual(company.registration_number, "REG-NEW-0099")  # normalised
        self.assertTrue(AuditLog.objects.filter(company=company, action="created").exists())

    def test_duplicate_registration_number_rejected(self):
        self.login(self.admin)
        data = dict(VALID, registration_number=" reg-test-0001 ")  # case/space variant
        response = self.client.post(reverse("companies:create"), data)
        self.assertContains(response, "Duplicate registration number")
        self.assertEqual(Company.objects.filter(registration_number="REG-TEST-0001").count(), 1)

    def test_admin_edits_company(self):
        self.login(self.admin)
        data = dict(VALID, name="Testwell Renamed", registration_number="REG-TEST-0001")
        self.client.post(reverse("companies:edit", args=[self.company.pk]), data)
        self.company.refresh_from_db()
        self.assertEqual(self.company.name, "Testwell Renamed")
        self.assertTrue(AuditLog.objects.filter(company=self.company, action="updated").exists())

    def test_admin_deletes_company_with_confirmation(self):
        self.make_activity()
        self.login(self.admin)
        url = reverse("companies:delete", args=[self.company.pk])
        self.assertContains(self.client.get(url), "Delete this company?")
        self.client.post(url)
        self.assertFalse(Company.objects.filter(pk=self.company.pk).exists())
        log = AuditLog.objects.get(action="deleted", object_repr="Testwell Analytics Pvt Ltd")
        self.assertIsNone(log.company)  # history kept after the record is gone

    def test_search_and_filters(self):
        self.login(self.admin)
        response = self.client.get(reverse("companies:list"), {"q": "reg-test-0002"})
        self.assertEqual([c.name for c in response.context["companies"]], ["Elsewhere Holdings Ltd"])
        response = self.client.get(reverse("companies:list"), {"industry": "technology"})
        self.assertEqual([c.name for c in response.context["companies"]], ["Testwell Analytics Pvt Ltd"])

    def test_analyst_sees_only_assigned_companies(self):
        self.login(self.analyst)
        response = self.client.get(reverse("companies:list"))
        self.assertEqual([c.name for c in response.context["companies"]], ["Testwell Analytics Pvt Ltd"])
        other = reverse("companies:detail", args=[self.other_company.pk])
        self.assertEqual(self.client.get(other).status_code, 404)

    def test_analyst_and_viewer_cannot_modify_companies(self):
        for user in (self.analyst, self.viewer):
            self.login(user)
            self.assertEqual(self.client.post(reverse("companies:create"), VALID).status_code, 403)
            self.assertEqual(self.client.post(reverse("companies:edit", args=[self.company.pk]), VALID).status_code, 403)
            self.assertEqual(self.client.post(reverse("companies:delete", args=[self.company.pk])).status_code, 403)
        self.assertTrue(Company.objects.filter(pk=self.company.pk).exists())
