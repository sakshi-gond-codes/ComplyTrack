"""Business rules. Views only call these functions, so each rule lives in one place."""
import re
from collections import Counter, defaultdict
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from .models import (
    CORE_KINDS, ActivityLog, BadAni, CheckHistory, CheckKind, CheckStatus, ComplianceCheck, Customer,
    CustomerTicket, JobRun, MediaIpReport, Notification, RegistryRecord, ReputationFinding, ReputationReport,
    VendorTicket,
)

COMPLIANT, REVIEW, NOT_COMPLIANT = "Fully compliant", "Needs review", "Not compliant"


def log(request, action, target=""):
    ActivityLog.objects.create(
        user=request.user if request.user.is_authenticated else None,
        action=action, target=str(target)[:200], ip_address=request.META.get("REMOTE_ADDR") or None)


# ------------------------------------------------------------------ customers
def live_customers():
    """Live USA customers: not removed, and more than $1 of USA revenue."""
    return Customer.objects.filter(region="usa", removed=False, usa_revenue__gt=settings.LIVE_MIN_REVENUE)


def fusf_customers():
    return live_customers().filter(usa_revenue__gt=settings.FUSF_MIN_REVENUE)


def overall_status(statuses):
    """`statuses` maps check kind -> status. One missing check means the customer is not compliant."""
    values = [statuses.get(kind, CheckStatus.UNCHECKED) for kind in CORE_KINDS]
    if CheckStatus.MISSING in values:
        return NOT_COMPLIANT
    if all(value == CheckStatus.OK for value in values):
        return COMPLIANT
    return REVIEW


def with_status(customers):
    """Return the customers as a list, each with `.check_map` and `.overall`."""
    result = []
    for customer in customers.prefetch_related("checks"):
        customer.check_map = {check.kind: check for check in customer.checks.all()}
        customer.overall = overall_status({k: c.status for k, c in customer.check_map.items()})
        result.append(customer)
    return result


# ------------------------------------------------------------------ compliance checks
def normalise(name):
    """'Bluefern Voice, L.L.C.' and 'bluefern voice llc' are the same company."""
    name = re.sub(r"[^a-z0-9 ]", "", name.lower().replace("&", " and "))
    words = [w for w in name.split() if w not in {"llc", "inc", "ltd", "limited", "corp", "corporation", "co", "company"}]
    return " ".join(words)


def find_record(customer, kind):
    """Look up by FRN first, then by exact (cleaned) company name. Similar names are never guessed."""
    records = RegistryRecord.objects.filter(kind=kind)
    if customer.frn:
        record = records.filter(frn=customer.frn).first()
        if record:
            return record
    wanted = normalise(customer.name)
    return next((r for r in records.filter(frn="") if normalise(r.company_name) == wanted), None)


@transaction.atomic
def run_check(customer, kind, user=None):
    record = find_record(customer, kind)
    check, _ = ComplianceCheck.objects.get_or_create(customer=customer, kind=kind)
    old = check.status
    check.status = record.status if record else CheckStatus.MISSING
    check.reference = record.reference if record else ""
    check.filed_on = record.filed_on if record else None
    check.note = record.note if record else "No matching record in the register."
    check.checked_at = timezone.now()
    check.save()
    if old != check.status:
        CheckHistory.objects.create(customer=customer, kind=kind, old_status=old, new_status=check.status, changed_by=user)
        if old != CheckStatus.UNCHECKED:
            Notification.objects.create(
                customer=customer,
                title=f"{customer.name[:80]}: {CheckKind(kind).label} changed from {CheckStatus(old).label} to {check.get_status_display()}")
    return check


def recheck_all(user=None):
    changed = total = 0
    for customer in live_customers():
        for kind in CheckKind.values:
            before = ComplianceCheck.objects.filter(customer=customer, kind=kind).values_list("status", flat=True).first()
            changed += run_check(customer, kind, user).status != before
            total += 1
    message = f"{total} checks done, {changed} changed."
    JobRun.objects.create(name="Compliance recheck", message=message)
    return message


# ------------------------------------------------------------------ call risk
RISK_ORDER = {"Critical High": 3, "Very High": 2, "High": 1}


def latest_media_ips():
    """Each IP once. The newest report decides its risk."""
    latest = {}
    for report in MediaIpReport.objects.select_related("customer").order_by("report_date", "id"):
        latest[report.ip] = report
    return sorted(latest.values(), key=lambda r: (r.report_date, RISK_ORDER.get(r.risk, 0)), reverse=True)


def day_counts(model, days=30):
    """Rows per report date for the last `days` days, oldest first."""
    start = timezone.localdate() - timedelta(days=days - 1)
    counts = Counter(model.objects.filter(report_date__gte=start).values_list("report_date", flat=True))
    return [(start + timedelta(days=i), counts.get(start + timedelta(days=i), 0)) for i in range(days)]


# ------------------------------------------------------------------ trouble tickets
def match_tickets(customer_tickets=None):
    """Pair each customer ticket with the closest vendor ticket: same two numbers, at most 72 hours apart.

    Each vendor ticket is used once. A match only means that a vendor ticket exists.
    It is not proof that the complaint was sent to, or answered by, the vendor.
    """
    tickets = list(customer_tickets if customer_tickets is not None
                   else CustomerTicket.objects.select_related("customer").order_by("opened_at", "id"))
    vendor_by_numbers = defaultdict(list)
    for ticket in VendorTicket.objects.all():
        vendor_by_numbers[ticket.a_party, ticket.b_party].append(ticket)
    limit = timedelta(hours=settings.TICKET_MATCH_HOURS)
    pairs = []
    for ticket in tickets:
        for vendor_ticket in vendor_by_numbers[ticket.a_party, ticket.b_party]:
            gap = abs(vendor_ticket.opened_at - ticket.opened_at)
            if gap <= limit:
                pairs.append((gap, ticket.pk, vendor_ticket))
    matches, used = {}, set()
    for _gap, ticket_id, vendor_ticket in sorted(pairs, key=lambda p: (p[0], p[1], p[2].pk)):
        if ticket_id not in matches and vendor_ticket.pk not in used:
            matches[ticket_id] = vendor_ticket
            used.add(vendor_ticket.pk)
    for ticket in tickets:
        ticket.vendor_ticket = matches.get(ticket.pk)
        recent = ticket.opened_at >= timezone.now() - timedelta(days=30)
        ticket.needs_follow_up = ticket.vendor_ticket is None and recent
    return tickets


# ------------------------------------------------------------------ reputation
def build_reputation(customer):
    """Score a customer from facts already in the portal. Every finding names its source."""
    findings = []

    def add(topic, text, source, points):
        findings.append(ReputationFinding(topic=topic, text=text, source=source, points=points))

    for check in customer.checks.filter(kind__in=CORE_KINDS):
        label = check.get_kind_display()
        points = {CheckStatus.MISSING: 15, CheckStatus.ATTENTION: 7}.get(check.status, 0)
        add("Registration", f"{label} status is {check.get_status_display().lower()}.", f"{label} check", points)
    risky = customer.honeypot_calls.filter(risk__in=["High", "Critical"]).count()
    add("Harmful calls", f"{risky} high or critical risk calls were captured.", "Honeypot", min(risky * 2, 25))
    tracebacks = customer.tracebacks.all()
    open_count = sum(not t.answered for t in tracebacks)
    add("Tracebacks", f"{len(tracebacks)} tracebacks received, {open_count} not answered.", "Traceback records",
        min(len(tracebacks) * 3 + open_count * 7, 25))
    ips = sum(1 for r in latest_media_ips() if r.customer_id == customer.pk)
    add("Media IP", f"{ips} risky media IPs are linked to this customer.", "Media IP report", min(ips * 3, 15))
    tickets = customer.tickets.count()
    add("Complaints", f"{tickets} trouble tickets were raised.", "Trouble Tickets", min(tickets, 10))

    score = min(sum(f.points for f in findings), 100)
    rating = "High" if score >= 45 else "Medium" if score >= 20 else "Low"
    with transaction.atomic():
        report = ReputationReport.objects.create(customer=customer, rating=rating, score=score)
        for finding in findings:
            finding.report = report
        ReputationFinding.objects.bulk_create(findings)
    return report
