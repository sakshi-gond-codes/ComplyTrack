"""Create the dummy data. Nothing here comes from a real company.

Safe by design: web addresses use .example, phone numbers use the fictional 555-01xx range,
IP addresses use the ranges reserved for documentation, and register numbers start with DEMO.
"""
import random
from datetime import datetime, time, timedelta

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from portal import services
from portal.models import *  # noqa: F403

USA = """Bluefern Voice|Copperleaf Telecom|Quillstone Networks|Marlowick Communications|Tansy Ridge Telecom|Ferrowick Voice
Larkspindle Carrier Services|Oakmere Tel|Pebblewing Communications|Silverthistle Voice|Duskwater Telecom|Wrenhollow Networks
Amberquill Carrier|Thornbury Vale Voice|Mistral Fen Telecom|Kestrelmoor Communications|Juniper Hollow Tel|Saffronbrook Networks
Harrowgate Pine Voice|Cinderlark Telecom|Willowmarch Carrier|Opalridge Communications|Brindlewood Voice|Foxglove Summit Tel
Cobaltmere Networks|Nettlebrook Telecom|Rookstone Voice|Velvet Tern Communications|Ashgrove Quill Carrier|Pinemarrow Tel
Glimmerdale Voice|Sorrelwind Telecom|Hazelcrest Byte Networks|Moonwick Carrier|Larchfield Orbit Voice|Tidepool Nine Telecom""".replace("\n", "|").split("|")
INTL = [("Solveig Fjordtel", "Norway"), ("Casa Marbella Voz", "Spain"), ("Lumiere Brume Telecom", "France"),
        ("Sakurabashi Voice", "Japan"), ("Outback Wattle Tel", "Australia"), ("Maple Tundra Networks", "Canada"),
        ("Dune Falcon Telecom", "United Arab Emirates"), ("Emerald Glen Voice", "Ireland"), ("Alpenrose Carrier", "Switzerland"),
        ("Savanna Baobab Tel", "Kenya"), ("Pampas Condor Voz", "Argentina"), ("Lotus Delta Voice", "Vietnam")]
VENDORS = ["Northlight Termination", "Harbor Finch Routes", "Stonepath Wholesale", "Cedar Loop Carrier", "Ivory Peak Voice"]
ISPS = ["Example Hosting One", "Demo Cloud West", "Sample Transit Net", "Placeholder Data Centre"]
PEOPLE = ["Maya Ellison", "Owen Tran", "Priya Nair", "Lucas Ferreira", "Hannah Boyd", "Arjun Mehta", "Chloe Martin", "Daniel Osei"]
CALLS = [("Fraud or scam", "Bank impersonation", "Asks for card details"), ("Fraud or scam", "Tech support", "Asks for remote access"),
         ("Fraud or scam", "Government impersonation", "Threatens arrest"), ("Illegal robocall", "Debt relief", "No opt-out offered"),
         ("Illegal robocall", "Health insurance", "Recorded message without consent"), ("Illegal robocall", "Auto warranty", "Hides the caller name"),
         ("Unwanted marketing", "Home improvement", "Called a Do Not Call number"), ("Unwanted marketing", "Energy offers", "Repeated calls"),
         ("Needs review", "Unclear", ""), ("Normal call", "Customer service", "")]
ISSUES = ["FAS", "Dead Air", "Fake Voicemail", "Media IP Issue", "One-way Audio", "Other"]


class Command(BaseCommand):
    help = "Load dummy data. Use --reset to delete the portal data and load it again."

    def add_arguments(self, parser):
        parser.add_argument("--reset", action="store_true")

    @transaction.atomic
    def handle(self, *args, **options):
        rng = random.Random(2026)
        User = get_user_model()
        for username, first, last, role, password in [
            ("admin", "Aditi", "Sharma", "admin", "Admin@12345"), ("analyst", "Rohan", "Mehta", "analyst", "Analyst@12345"),
            ("viewer", "Neha", "Joshi", "viewer", "Viewer@12345")]:
            user, created = User.objects.get_or_create(username=username, defaults={
                "first_name": first, "last_name": last, "role": role, "is_staff": role == "admin", "is_superuser": role == "admin"})
            if created:
                user.set_password(password)
                user.save()
        if Customer.objects.exists():
            if not options["reset"]:
                self.stdout.write("Dummy data is already loaded. Use --reset to load it again.")
                return
            for model in (Customer, RegistryRecord, HoneypotCall, BadAni, MediaIpReport, VendorTicket, Notification, ActivityLog, JobRun):
                model.objects.all().delete()

        now, today = timezone.now(), timezone.localdate()
        admin = User.objects.get(username="admin")
        analyst = User.objects.get(username="analyst")
        number = lambda: f"1{rng.choice(['202', '303', '312', '415', '512', '617', '702', '813'])}55501{rng.randrange(100):02d}"
        moment = lambda days: now - timedelta(days=days, minutes=rng.randrange(1440))

        # ---- customers
        usa = []
        for i, base in enumerate(USA):
            slug = base.lower().replace(" ", "")
            revenue = 0.4 if i == 35 else round(rng.uniform(2, 4.9), 2) if i in (33, 34) else round(rng.lognormvariate(7.4, 1.1), 2)
            usa.append(Customer.objects.create(
                name=f"{base} {rng.choice(['LLC', 'Inc', 'Corp'])}", region="usa", contact_name=rng.choice(PEOPLE),
                contact_email=f"noc@{slug}.example", contact_phone=number(), website=f"https://www.{slug}.example",
                frn="" if i == 30 else f"00999{10000 + i * 37:05d}", usa_revenue=revenue, receivable=round(revenue * rng.uniform(0, .6), 2),
                payable=round(revenue * rng.uniform(0, .3), 2), last_traffic=today - timedelta(days=rng.choice([0, 0, 0, 1, 2, 12 if i % 9 == 0 else 1]))))
            for m in range(6):
                month = (today.replace(day=1) - timedelta(days=m * 30 + (3 if m else 0))).replace(day=1)
                RevenueMonth.objects.get_or_create(customer=usa[-1], month=month, defaults={"amount": round(revenue * rng.uniform(.6, 1.3), 2)})
        intl = [Customer.objects.create(
            name=name, region="intl", country=country, contact_name=rng.choice(PEOPLE), contact_email=f"voice@{name.lower().replace(' ', '')}.example",
            contact_phone=number(), last_traffic=today - timedelta(days=rng.randrange(5)), receivable=round(rng.uniform(100, 9000), 2))
            for name, country in INTL]

        # ---- registers, then a first check for every customer
        gaps = {("ipr", 4), ("ipr", 11), ("ipr", 21), ("rmd", 11), ("rmd", 17), ("fcc499", 8), ("fcc499", 21), ("frn", 30), ("web", 13)}
        warn = {("rmd", 2): "Recertification is due.", ("fcc499", 6): "Filing is older than one year.", ("rmd", 14): "Contact details are out of date.",
                ("frn", 19): "Contact e-mail bounced.", ("ipr", 25): "Service details are incomplete.", ("dnc", 5): "Subscription expires this month.",
                ("fcc499", 28): "Filing is older than one year.", ("web", 9): "No privacy policy found."}
        for i, customer in enumerate(usa):
            for kind in CheckKind.values:
                if (kind, i) in gaps:
                    continue
                note = warn.get((kind, i), "")
                RegistryRecord.objects.create(
                    kind=kind, company_name=customer.name, frn=customer.frn, reference=f"DEMO-{kind.upper()}-{i + 1:04d}",
                    status="attention" if note else "ok", filed_on=today - timedelta(days=rng.randrange(20, 330) + (200 if note else 0)), note=note)
        for customer in services.live_customers():
            for kind in CheckKind.values:
                services.run_check(customer, kind)
        CheckHistory.objects.update(changed_at=now - timedelta(days=45))
        ComplianceCheck.objects.update(checked_at=now - timedelta(hours=9))
        for customer, kind, old in [(usa[2], "rmd", "ok"), (usa[11], "ipr", "attention"), (usa[7], "fcc499", "missing"), (usa[19], "frn", "ok")]:
            new = customer.checks.get(kind=kind).status
            at = moment(rng.randrange(1, 6))
            CheckHistory.objects.create(customer=customer, kind=kind, old_status=old, new_status=new, changed_at=at)
            Notification.objects.create(customer=customer, created_at=at, title=f"{customer.name}: {CheckKind(kind).label} changed from "
                                        f"{CheckStatus(old).label} to {CheckStatus(new).label}")

        # ---- FUSF, tracebacks
        for customer in services.fusf_customers():
            for year in (today.year - 1, today.year):
                done = rng.random() < (.9 if year < today.year else .6)
                FusfForm.objects.create(customer=customer, year=year, done=done,
                                        pending_reason="" if done else rng.choice(["Waiting for the customer", "Form has a wrong address", ""]))
        for i in (2, 11, 11, 17, 21, 21, 21, 28, 5):
            Traceback.objects.create(customer=usa[i], reference=f"DEMO-TB-{rng.randrange(1000, 9999)}", received_on=today - timedelta(days=rng.randrange(3, 150)),
                                     subject=rng.choice(CALLS[:6])[1] + " calls", answered=rng.random() < .6)

        # ---- call risk
        risky = [usa[i] for i in (2, 11, 17, 21, 28)]
        for _ in range(620):
            kind, campaign, flag = rng.choices(CALLS, [5, 4, 4, 9, 8, 7, 5, 5, 6, 47])[0]
            harmful = kind in ("Fraud or scam", "Illegal robocall")
            score = rng.randrange(62, 100) if kind == "Fraud or scam" else rng.randrange(45, 90) if harmful else rng.randrange(20, 55) if flag or kind == "Needs review" else rng.randrange(1, 20)
            risk = "Critical" if score >= 85 else "High" if score >= 65 else "Medium" if score >= 40 else "Low"
            attest = rng.choices(["A", "B", "C", ""], [60, 18, 14, 8])[0]
            HoneypotCall.objects.create(
                customer=rng.choice(risky if harmful and rng.random() < .6 else usa[:33]), called_at=now - timedelta(days=int(rng.triangular(0, 30, 4)), minutes=rng.randrange(1440)),
                ani=number(), dni=number(), classification=kind, campaign=campaign, risk=risk, score=score, attestation=attest,
                verified=bool(attest) and rng.random() < .97, prerecorded=kind == "Illegal robocall" or rng.random() < .1, has_pii=kind == "Fraud or scam" and rng.random() < .4,
                has_audio=rng.random() < .8, red_flag=flag, summary=f"Dummy call about {campaign.lower()}." + (f" {flag}." if flag else ""))
        pool = [number() for _ in range(70)]
        for d in range(30):
            for ani in rng.sample(sorted(set(pool)), rng.randrange(4, 11)):
                BadAni.objects.create(customer=rng.choice(usa[:33]), report_date=today - timedelta(days=d), ani=ani, calls=int(rng.lognormvariate(4, 1)) + 1,
                                      likelihood=rng.choices(["Almost certainly", "Probably", "Maybe"], [5, 3, 2])[0])
        ips = [f"{net}.{rng.randrange(1, 255)}" for net in ("192.0.2", "198.51.100", "203.0.113") for _ in range(20)]
        owner = {ip: (rng.choice(risky if rng.random() < .5 else usa[:33]), rng.choice(ISPS)) for ip in ips}
        for d in range(30):
            for ip in rng.sample(sorted(set(ips)), rng.randrange(3, 9)):
                MediaIpReport.objects.create(customer=owner[ip][0], isp=owner[ip][1], report_date=today - timedelta(days=d), ip=ip,
                                             risk=rng.choices(["High", "Very High", "Critical High"], [5, 3, 2])[0])
        for customer in usa[:33]:
            good = rng.uniform(.15, .38) if customer in risky else rng.uniform(.48, .92)
            for d in range(7):
                total = rng.randrange(300, 9000)
                a, b = int(total * good), int(total * (1 - good) * .5)
                c = int(total * (1 - good) * .35)
                StirDay.objects.create(customer=customer, day=today - timedelta(days=d), level_a=a, level_b=b, level_c=c, unsigned=total - a - b - c)

        # ---- trouble tickets
        for i in range(120):
            opened, a, b, issue = moment(rng.randrange(0, 90)), number(), number(), rng.choices(ISSUES, [40, 24, 8, 16, 3, 9])[0]
            CustomerTicket.objects.create(customer=rng.choice(usa[:33]), opened_at=opened, a_party=a, b_party=b, issue=issue,
                                          channel=rng.choice(["Mail", "Teams", "Portal"]), media_ip=rng.choice(ips) if rng.random() < .5 else None)
            if i % 3 == 0:    # a vendor ticket for the same call; every 12th one is too late to count
                VendorTicket.objects.create(vendor=rng.choice(VENDORS), opened_at=opened + timedelta(hours=100 if i % 12 == 0 else rng.randrange(1, 60)), a_party=a, b_party=b,
                                            issue=issue if rng.random() < .85 else "FAS", channel=rng.choice(["Mail", "Teams"]))
        for _ in range(75):
            VendorTicket.objects.create(vendor=rng.choice(VENDORS), opened_at=moment(rng.randrange(0, 90)), a_party=number(), b_party=number(),
                                        issue=rng.choices(ISSUES, [40, 30, 22, 2, 3, 3])[0], channel=rng.choice(["Mail", "Teams"]))

        # ---- reputation, activity, data updates
        for customer in services.live_customers():
            services.build_reputation(customer)
        ReputationReport.objects.update(checked_at=now - timedelta(days=2))
        for user, action, target in [(admin, "Signed in", ""), (analyst, "Ran a check", f"{usa[2].name} - RMD"), (analyst, "Opened a customer", usa[11].name), (admin, "Exported a list", "Live USA customers")]:
            ActivityLog.objects.create(user=user, action=action, target=target, at=moment(1), ip_address="127.0.0.1")
        for name, message in [("Compliance recheck", "All live customers checked."), ("Honeypot calls", "Dummy calls loaded."), ("Media IP report", "Dummy report loaded."),
                              ("Bad ANI report", "Dummy report loaded."), ("Trouble tickets", "Dummy tickets loaded."), ("STIR/SHAKEN", "Dummy signing data loaded."), ("Customer revenue", "Dummy revenue loaded.")]:
            JobRun.objects.create(name=name, message=message, started_at=now - timedelta(hours=rng.randrange(2, 20)))
        self.stdout.write(self.style.SUCCESS(f"Loaded {len(usa)} USA and {len(intl)} international dummy customers."))
