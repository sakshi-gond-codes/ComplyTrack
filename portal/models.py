from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.utils import timezone


class Customer(models.Model):
    class Region(models.TextChoices):
        USA = "usa", "USA"
        INTL = "intl", "International"

    name = models.CharField(max_length=150, unique=True)
    region = models.CharField(max_length=5, choices=Region.choices, default=Region.USA)
    country = models.CharField(max_length=60, default="United States")
    contact_name = models.CharField(max_length=100, blank=True)
    contact_email = models.EmailField(blank=True)
    contact_phone = models.CharField(max_length=30, blank=True)
    website = models.URLField(blank=True)
    frn = models.CharField("FRN", max_length=10, blank=True, help_text="10-digit FCC Registration Number")
    usa_revenue = models.DecimalField("USA revenue (30 days)", max_digits=12, decimal_places=2, default=0,
                                      validators=[MinValueValidator(0)])
    receivable = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    payable = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    last_traffic = models.DateField(null=True, blank=True)
    removed = models.BooleanField(default=False, help_text="Hidden from every page. Can be restored.")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class CheckKind(models.TextChoices):
    FCC499 = "fcc499", "FCC 499"
    RMD = "rmd", "RMD"
    FRN = "frn", "FRN"
    IPR = "ipr", "IPR"
    DNC = "dnc", "Do Not Call"
    WEB = "web", "Website"


# These four decide whether a customer is compliant. DNC and Website are extra information.
CORE_KINDS = [CheckKind.FCC499, CheckKind.RMD, CheckKind.FRN, CheckKind.IPR]


class CheckStatus(models.TextChoices):
    OK = "ok", "Valid"
    ATTENTION = "attention", "Needs attention"
    MISSING = "missing", "Not found"
    UNCHECKED = "unchecked", "Not checked"


class RegistryRecord(models.Model):
    """Dummy stand-in for the official registers, so checks run without the internet."""

    kind = models.CharField(max_length=10, choices=CheckKind.choices)
    company_name = models.CharField(max_length=150)
    frn = models.CharField(max_length=10, blank=True)
    reference = models.CharField(max_length=40)
    status = models.CharField(max_length=10, choices=CheckStatus.choices, default=CheckStatus.OK)
    filed_on = models.DateField(null=True, blank=True)
    note = models.CharField(max_length=200, blank=True)

    class Meta:
        indexes = [models.Index(fields=["kind", "frn"])]


class ComplianceCheck(models.Model):
    customer = models.ForeignKey(Customer, on_delete=models.CASCADE, related_name="checks")
    kind = models.CharField(max_length=10, choices=CheckKind.choices)
    status = models.CharField(max_length=10, choices=CheckStatus.choices, default=CheckStatus.UNCHECKED)
    reference = models.CharField(max_length=40, blank=True)
    filed_on = models.DateField(null=True, blank=True)
    note = models.CharField(max_length=200, blank=True)
    checked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["customer", "kind"], name="one_check_per_kind")]


class CheckHistory(models.Model):
    """Every status change. Rows are only added, never edited."""

    customer = models.ForeignKey(Customer, on_delete=models.CASCADE, related_name="history")
    kind = models.CharField(max_length=10, choices=CheckKind.choices)
    old_status = models.CharField(max_length=10, choices=CheckStatus.choices)
    new_status = models.CharField(max_length=10, choices=CheckStatus.choices)
    changed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    changed_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-changed_at", "-id"]


class RevenueMonth(models.Model):
    customer = models.ForeignKey(Customer, on_delete=models.CASCADE, related_name="revenue_months")
    month = models.DateField()
    amount = models.DecimalField(max_digits=12, decimal_places=2)

    class Meta:
        ordering = ["month"]
        constraints = [models.UniqueConstraint(fields=["customer", "month"], name="one_revenue_per_month")]


class FusfForm(models.Model):
    customer = models.ForeignKey(Customer, on_delete=models.CASCADE, related_name="fusf_forms")
    year = models.PositiveSmallIntegerField()
    file = models.FileField(upload_to="fusf/", blank=True)
    done = models.BooleanField(default=False)
    pending_reason = models.CharField(max_length=200, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["customer", "year"], name="one_fusf_per_year")]


class Document(models.Model):
    class Kind(models.TextChoices):
        KYC = "kyc", "KYC"
        LICENCE = "licence", "Licence"
        AGREEMENT = "agreement", "Agreement"
        OTHER = "other", "Other"

    customer = models.ForeignKey(Customer, on_delete=models.CASCADE, related_name="documents")
    kind = models.CharField("Type", max_length=10, choices=Kind.choices, default=Kind.KYC)
    title = models.CharField(max_length=120)
    file = models.FileField(upload_to="documents/")
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-uploaded_at"]


class Traceback(models.Model):
    customer = models.ForeignKey(Customer, on_delete=models.CASCADE, related_name="tracebacks")
    reference = models.CharField(max_length=30)
    received_on = models.DateField()
    subject = models.CharField(max_length=150)
    answered = models.BooleanField(default=False)

    class Meta:
        ordering = ["-received_on"]


class HoneypotCall(models.Model):
    customer = models.ForeignKey(Customer, null=True, blank=True, on_delete=models.SET_NULL, related_name="honeypot_calls")
    called_at = models.DateTimeField(db_index=True)
    ani = models.CharField("Calling number", max_length=15)
    dni = models.CharField("Called number", max_length=15)
    classification = models.CharField(max_length=30)
    campaign = models.CharField(max_length=40)
    risk = models.CharField(max_length=10)
    score = models.PositiveSmallIntegerField()
    attestation = models.CharField(max_length=1, blank=True)
    verified = models.BooleanField(default=False)
    prerecorded = models.BooleanField(default=False)
    has_pii = models.BooleanField(default=False)
    has_audio = models.BooleanField(default=True)
    red_flag = models.CharField(max_length=80, blank=True)
    summary = models.CharField(max_length=250, blank=True)


class BadAni(models.Model):
    customer = models.ForeignKey(Customer, null=True, blank=True, on_delete=models.SET_NULL)
    report_date = models.DateField(db_index=True)
    ani = models.CharField("Calling number", max_length=15)
    calls = models.PositiveIntegerField()
    likelihood = models.CharField(max_length=20)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["report_date", "ani"], name="one_ani_per_day")]


class MediaIpReport(models.Model):
    """One row per IP per day. Pages show the newest row for each IP."""

    customer = models.ForeignKey(Customer, null=True, blank=True, on_delete=models.SET_NULL)
    report_date = models.DateField(db_index=True)
    ip = models.GenericIPAddressField()
    isp = models.CharField(max_length=80)
    risk = models.CharField(max_length=15)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["report_date", "ip"], name="one_ip_per_day")]


class StirDay(models.Model):
    customer = models.ForeignKey(Customer, on_delete=models.CASCADE, related_name="stir_days")
    day = models.DateField(db_index=True)
    level_a = models.PositiveIntegerField(default=0)
    level_b = models.PositiveIntegerField(default=0)
    level_c = models.PositiveIntegerField(default=0)
    unsigned = models.PositiveIntegerField(default=0)


class CustomerTicket(models.Model):
    customer = models.ForeignKey(Customer, on_delete=models.CASCADE, related_name="tickets")
    opened_at = models.DateTimeField(db_index=True)
    a_party = models.CharField("Calling number", max_length=15)
    b_party = models.CharField("Called number", max_length=15)
    issue = models.CharField(max_length=30)
    channel = models.CharField(max_length=20)
    media_ip = models.GenericIPAddressField(null=True, blank=True)


class VendorTicket(models.Model):
    vendor = models.CharField(max_length=80)
    opened_at = models.DateTimeField(db_index=True)
    a_party = models.CharField("Calling number", max_length=15)
    b_party = models.CharField("Called number", max_length=15)
    issue = models.CharField(max_length=30)
    channel = models.CharField(max_length=20)


class ReputationReport(models.Model):
    customer = models.ForeignKey(Customer, on_delete=models.CASCADE, related_name="reputation_reports")
    rating = models.CharField(max_length=10)
    score = models.PositiveSmallIntegerField()
    checked_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-checked_at", "-id"]


class ReputationFinding(models.Model):
    report = models.ForeignKey(ReputationReport, on_delete=models.CASCADE, related_name="findings")
    topic = models.CharField(max_length=60)
    text = models.CharField(max_length=250)
    source = models.CharField(max_length=120)
    points = models.PositiveSmallIntegerField(default=0)


class Notification(models.Model):
    customer = models.ForeignKey(Customer, null=True, blank=True, on_delete=models.CASCADE)
    title = models.CharField(max_length=150)
    created_at = models.DateTimeField(default=timezone.now)
    read_by = models.ManyToManyField(settings.AUTH_USER_MODEL, blank=True, related_name="read_notifications")

    class Meta:
        ordering = ["-created_at", "-id"]


class ActivityLog(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    action = models.CharField(max_length=60)
    target = models.CharField(max_length=200, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-at", "-id"]


class JobRun(models.Model):
    name = models.CharField(max_length=60)
    started_at = models.DateTimeField(default=timezone.now)
    ok = models.BooleanField(default=True)
    message = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ["-started_at", "-id"]
