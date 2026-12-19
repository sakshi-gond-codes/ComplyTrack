import shutil
import tempfile
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from . import services
from .lists import safe_cell
from .models import (
    ActivityLog, BadAni, CheckHistory, CheckKind, CheckStatus, Customer, CustomerTicket, Document, FusfForm, HoneypotCall,
    MediaIpReport, Notification, RegistryRecord, VendorTicket,
)

MEDIA = tempfile.mkdtemp()      # test uploads never touch the real media folder
PDF = b"%PDF-1.4 test"


def tearDownModule():
    shutil.rmtree(MEDIA, ignore_errors=True)


@override_settings(MEDIA_ROOT=MEDIA, PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.users = {role: User.objects.create_user(role, password="x", role=role) for role in ("admin", "analyst", "viewer")}
        cls.customer = Customer.objects.create(name="Alpha Voice LLC", frn="0099000001", usa_revenue=500)

    def login(self, role="analyst"):
        self.client.force_login(self.users[role])

    def register(self, *kinds, status=CheckStatus.OK, frn="0099000001"):
        for kind in kinds:
            RegistryRecord.objects.create(kind=kind, company_name="Alpha Voice LLC", frn=frn, reference="DEMO-1", status=status)


class RuleTests(Base):
    def test_live_customer_needs_more_than_one_dollar(self):
        Customer.objects.create(name="One Dollar", usa_revenue=1)
        Customer.objects.create(name="Abroad", usa_revenue=900, region="intl")
        Customer.objects.create(name="Gone", usa_revenue=900, removed=True)
        self.assertEqual([c.name for c in services.live_customers()], ["Alpha Voice LLC"])

    def test_fusf_needs_more_than_five_dollars(self):
        Customer.objects.create(name="Five Dollars", usa_revenue=5)
        self.assertEqual(services.fusf_customers().count(), 1)

    def test_overall_status(self):
        ok = dict.fromkeys(["fcc499", "rmd", "frn", "ipr"], "ok")
        self.assertEqual(services.overall_status(ok), services.COMPLIANT)
        self.assertEqual(services.overall_status({**ok, "ipr": "missing"}), services.NOT_COMPLIANT)
        self.assertEqual(services.overall_status({**ok, "rmd": "attention"}), services.REVIEW)
        self.assertEqual(services.overall_status({}), services.REVIEW)

    def test_extra_checks_do_not_change_the_overall_status(self):
        ok = dict.fromkeys(["fcc499", "rmd", "frn", "ipr"], "ok")
        self.assertEqual(services.overall_status({**ok, "dnc": "missing", "web": "missing"}), services.COMPLIANT)

    def test_company_names_match_exactly_after_cleaning(self):
        self.assertEqual(services.normalise("Bluefern Voice, L.L.C."), services.normalise("bluefern voice llc"))
        customer = Customer.objects.create(name="Alpha Voice Networks")
        self.register(CheckKind.RMD, frn="")
        self.assertIsNone(services.find_record(customer, CheckKind.RMD))

    def test_check_saves_history_and_notifies_only_on_a_later_change(self):
        self.register(CheckKind.RMD)
        services.run_check(self.customer, CheckKind.RMD)
        self.assertEqual((CheckHistory.objects.count(), Notification.objects.count()), (1, 0))
        services.run_check(self.customer, CheckKind.RMD)
        self.assertEqual(CheckHistory.objects.count(), 1)
        RegistryRecord.objects.all().delete()
        self.assertEqual(services.run_check(self.customer, CheckKind.RMD).status, CheckStatus.MISSING)
        self.assertEqual((CheckHistory.objects.count(), Notification.objects.count()), (2, 1))

    def ticket_pair(self, hours, b_party="12025550199"):
        now = timezone.now()
        CustomerTicket.objects.create(customer=self.customer, opened_at=now, a_party="12025550100", b_party="12025550199", issue="No audio", channel="E-mail")
        VendorTicket.objects.create(vendor="V", opened_at=now - timedelta(hours=hours), a_party="12025550100", b_party=b_party, issue="FAS", channel="Teams")
        return services.match_tickets()[0]

    def test_tickets_match_at_72_hours(self):
        self.assertIsNotNone(self.ticket_pair(72).vendor_ticket)

    def test_tickets_do_not_match_after_72_hours(self):
        ticket = self.ticket_pair(73)
        self.assertIsNone(ticket.vendor_ticket)
        self.assertTrue(ticket.needs_follow_up)

    def test_tickets_need_both_numbers(self):
        self.assertIsNone(self.ticket_pair(1, b_party="12025550111").vendor_ticket)

    def test_one_vendor_ticket_is_used_once(self):
        self.ticket_pair(1)
        CustomerTicket.objects.create(customer=self.customer, opened_at=timezone.now(), a_party="12025550100", b_party="12025550199", issue="No audio", channel="E-mail")
        self.assertEqual(sum(bool(t.vendor_ticket) for t in services.match_tickets()), 1)

    def test_media_ip_is_counted_once_with_its_newest_risk(self):
        today = timezone.localdate()
        MediaIpReport.objects.create(report_date=today, ip="192.0.2.1", isp="N", risk="High")
        MediaIpReport.objects.create(report_date=today - timedelta(days=3), ip="192.0.2.1", isp="N", risk="Critical High")
        self.assertEqual([r.risk for r in services.latest_media_ips()], ["High"])

    def test_reputation_score_is_the_sum_of_its_findings(self):
        self.register(CheckKind.RMD, status=CheckStatus.ATTENTION)
        for kind in (CheckKind.RMD, CheckKind.IPR):
            services.run_check(self.customer, kind)
        report = services.build_reputation(self.customer)
        self.assertEqual(report.score, 22)
        self.assertEqual(sum(f.points for f in report.findings.all()), 22)
        self.assertEqual(report.rating, "Medium")

    def test_csv_cells_cannot_run_as_formulas(self):
        self.assertEqual(safe_cell("=1+1"), "'=1+1")
        self.assertEqual(safe_cell("Alpha"), "Alpha")


class AccessTests(Base):
    def test_every_page_needs_a_sign_in(self):
        for name in ("dashboard", "live_usa", "honeypot", "tickets", "activity", "reports"):
            self.assertRedirects(self.client.get(reverse(name)), f"{reverse('login')}?next={reverse(name)}")

    def test_viewer_can_read_but_not_change(self):
        self.login("viewer")
        pk, year = self.customer.pk, timezone.localdate().year
        self.assertEqual(self.client.get(reverse("customer", args=[pk])).status_code, 200)
        for url in (reverse("run_checks", args=[pk]), reverse("recheck_all"), reverse("customer_add"), reverse("customer_edit", args=[pk]),
                    reverse("customer_import"), reverse("document_add", args=[pk]), reverse("customer_remove", args=[pk]),
                    reverse("removed_customers"), reverse("fusf_edit", args=[pk, year]), reverse("reputation_detail", args=[pk])):
            self.assertEqual(self.client.post(url).status_code, 403, url)
        self.assertNotContains(self.client.get(reverse("customer", args=[pk])), "Run all checks")

    def test_only_admin_can_remove_and_restore(self):
        url = reverse("customer_remove", args=[self.customer.pk])
        self.login("analyst")
        self.assertEqual(self.client.post(url).status_code, 403)
        self.login("admin")
        self.client.post(url)
        self.assertEqual(self.client.get(reverse("customer", args=[self.customer.pk])).status_code, 404)
        self.client.post(reverse("removed_customers"), {"id": self.customer.pk})
        self.assertEqual(self.client.get(reverse("customer", args=[self.customer.pk])).status_code, 200)

    def test_removed_customers_files_cannot_be_downloaded(self):
        document = Document.objects.create(customer=self.customer, title="T", file=SimpleUploadedFile("a.pdf", PDF))
        url = reverse("download", args=["document", document.pk])
        self.assertEqual(self.client.get(url).status_code, 302)
        self.login("viewer")
        self.assertEqual(b"".join(self.client.get(url).streaming_content), PDF)
        Customer.objects.update(removed=True)
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_changes_need_a_post(self):
        self.login("admin")
        self.assertEqual(self.client.get(reverse("recheck_all")).status_code, 405)
        self.assertEqual(self.client.get(reverse("run_checks", args=[self.customer.pk])).status_code, 405)


class FeatureTests(Base):
    def setUp(self):
        self.login()

    def test_run_one_check_and_all_checks(self):
        self.register(*CheckKind)
        url = reverse("run_checks", args=[self.customer.pk])
        self.client.post(url, {"kind": "rmd"})
        self.assertEqual(self.customer.checks.count(), 1)
        self.client.post(url)
        self.assertEqual(self.customer.checks.filter(status="ok").count(), 6)
        self.assertContains(self.client.get(reverse("customer", args=[self.customer.pk])), "Fully compliant")

    def test_recheck_all_does_not_redirect_to_another_site(self):
        self.assertRedirects(self.client.post(reverse("recheck_all"), {"next": "https://evil.example/"}), reverse("updates"))

    def test_add_customer_checks_the_frn_and_duplicates(self):
        data = {"name": "Beta Tel", "region": "usa", "country": "United States", "usa_revenue": "10"}
        self.assertContains(self.client.post(reverse("customer_add"), {**data, "frn": "123"}), "exactly 10 digits")
        self.assertContains(self.client.post(reverse("customer_add"), {**data, "name": "ALPHA voice llc"}), "already exists")
        self.client.post(reverse("customer_add"), {**data, "frn": "0099000002"})
        self.assertTrue(Customer.objects.filter(name="Beta Tel").exists())

    def test_import_previews_first_and_skips_bad_rows(self):
        text = "name,country,frn,usa_revenue\nGood Tel,United States,0099000003,20\nBad Tel,United States,12,20\nGood Tel,United States,,5\nFar Tel,Norway,,\n"
        url = reverse("customer_import")
        page = self.client.post(url, {"file": SimpleUploadedFile("c.csv", text.encode())})
        self.assertContains(page, "Import 2 customers")
        self.assertEqual(Customer.objects.count(), 1)
        self.client.post(url, {"confirm": "1"})
        self.assertEqual(set(Customer.objects.values_list("name", "region")), {("Alpha Voice LLC", "usa"), ("Good Tel", "usa"), ("Far Tel", "intl")})

    def test_upload_checks_the_real_content(self):
        url = reverse("document_add", args=[self.customer.pk])
        for name, content in (("a.exe", b"MZ"), ("a.pdf", b"<html>")):
            self.client.post(url, {"kind": "kyc", "title": "T", "file": SimpleUploadedFile(name, content)})
        self.assertEqual(Document.objects.count(), 0)
        self.client.post(url, {"kind": "kyc", "title": "T", "file": SimpleUploadedFile("a.pdf", PDF)})
        self.assertEqual(Document.objects.get().uploaded_by, self.users["analyst"])

    @override_settings(MAX_UPLOAD_MB=0)
    def test_upload_size_limit(self):
        self.client.post(reverse("document_add", args=[self.customer.pk]), {"kind": "kyc", "title": "T", "file": SimpleUploadedFile("a.pdf", PDF)})
        self.assertEqual(Document.objects.count(), 0)

    def test_fusf_reason_then_upload(self):
        year = timezone.localdate().year
        url = reverse("fusf_edit", args=[self.customer.pk, year])
        self.client.post(url, {"pending_reason": "Waiting for signature"})
        self.assertContains(self.client.get(reverse("fusf")), "Waiting for signature")
        self.client.post(url, {"file": SimpleUploadedFile("f.pdf", PDF)})
        form = FusfForm.objects.get()
        self.assertTrue(form.done)
        self.assertEqual(form.pending_reason, "")
        self.assertEqual(self.client.get(reverse("fusf_edit", args=[self.customer.pk, 2001])).status_code, 404)

    def test_notifications_are_read_per_user(self):
        Notification.objects.create(customer=self.customer, title="Changed")
        self.client.post(reverse("notifications"))
        self.assertEqual(Notification.objects.exclude(read_by=self.users["analyst"]).count(), 0)
        self.assertEqual(Notification.objects.exclude(read_by=self.users["viewer"]).count(), 1)

    def test_activity_is_recorded(self):
        self.client.post(reverse("run_checks", args=[self.customer.pk]))
        self.assertTrue(ActivityLog.objects.filter(user=self.users["analyst"], action="Ran a check").exists())

    def test_reputation_can_be_checked_again(self):
        self.client.post(reverse("reputation_detail", args=[self.customer.pk]))
        self.assertEqual(self.customer.reputation_reports.count(), 1)


class ListTests(Base):
    def setUp(self):
        self.login("viewer")
        today = timezone.localdate()
        for i in range(30):
            BadAni.objects.create(report_date=today - timedelta(days=i), ani=f"120255501{i:02d}", calls=i + 1, likelihood="Maybe" if i % 2 else "Probably")

    def get(self, **params):
        return self.client.get(reverse("bad_ani"), params).context

    def test_pages_filters_dates_and_search(self):
        self.assertEqual(len(self.get()["table"]), 25)
        self.assertEqual(len(self.get(page=2)["table"]), 5)
        self.assertEqual(self.get(likelihood="Maybe")["page"].paginator.count, 15)
        self.assertEqual(self.get(q="12025550107")["page"].paginator.count, 1)
        week = (timezone.localdate() - timedelta(days=6)).isoformat()
        self.assertEqual(self.get(**{"from": week})["page"].paginator.count, 7)

    def test_sorting_is_numeric(self):
        self.assertEqual(self.get(sort="-calls")["table"][0]["cells"][2]["raw"], 30)

    def test_bad_web_addresses_do_not_break_the_page(self):
        for params in ({"page": "abc"}, {"page": "999"}, {"sort": "nothing"}, {"from": "not-a-date"}, {"likelihood": "<script>"}):
            self.assertEqual(self.client.get(reverse("bad_ani"), params).status_code, 200)

    def test_csv_uses_the_filters(self):
        body = self.client.get(reverse("bad_ani"), {"export": "csv", "likelihood": "Maybe"}).content.decode("utf-8-sig")
        self.assertEqual(len(body.strip().splitlines()), 16)

    def test_html_in_data_is_escaped(self):
        Customer.objects.create(name="<script>alert(1)</script>", usa_revenue=50)
        self.assertNotContains(self.client.get(reverse("live_usa")), "<script>alert(1)")


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class DemoDataTests(TestCase):
    """Loads the full dummy data once and opens every page with it."""

    @classmethod
    def setUpTestData(cls):
        call_command("seed_demo", verbosity=0)

    def setUp(self):
        self.client.force_login(get_user_model().objects.get(username="admin"))

    def test_every_page_opens(self):
        pk, year = services.live_customers().first().pk, timezone.localdate().year
        names = ["dashboard", "live_usa", "international", "customer_add", "customer_import", "removed_customers", "check_fcc499", "check_rmd",
                 "check_frn", "check_ipr", "fusf", "sip_shield", "honeypot", "honeypot_analytics", "bad_ani", "media_ip", "stir_shaken", "tickets",
                 "reputation", "reports", "activity", "updates", "notifications", "disclaimer"]
        urls = [reverse(n) for n in names] + [reverse(n, args=[pk]) for n in ("customer", "customer_edit", "customer_remove", "reputation_detail")]
        urls += [reverse("tickets") + f"?tab={t}" for t in ("vendor", "matching", "analytics")] + [reverse("report_table", args=[k]) for k in ("revenue", "rmd")]
        urls += [reverse("report_customer") + f"?customer={pk}", reverse("fusf_edit", args=[pk, year]), reverse("admin:index")]
        for url in urls:
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 200)

    def test_sip_shield_and_media_ip_agree(self):
        media = {c["label"]: c["value"] for c in self.client.get(reverse("media_ip")).context["cards"]}
        shield = {c["label"]: c["value"] for c in self.client.get(reverse("sip_shield")).context["cards"]}
        self.assertEqual(media["Risky IPs"], shield["Media IPs"])

    def test_audio_is_a_playable_wav(self):
        call = HoneypotCall.objects.filter(has_audio=True).first()
        self.assertEqual(self.client.get(reverse("honeypot_audio", args=[call.pk])).content[:4], b"RIFF")

    def test_only_safe_dummy_contacts_are_used(self):
        self.assertFalse(Customer.objects.exclude(contact_email="").exclude(contact_email__endswith=".example").exists())

    def test_loading_twice_does_not_duplicate(self):
        before = Customer.objects.count()
        try:
            call_command("seed_demo", verbosity=0)
        except Exception:
            pass
        self.assertEqual(Customer.objects.count(), before)
