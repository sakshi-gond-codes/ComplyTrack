"""Trouble tickets, reputation, reports, activity, notifications and data updates."""
from collections import Counter
from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone

from .. import services
from ..lists import bars, card, col, columns_chart, list_page, percent, rating_tone, show
from ..models import ActivityLog, Customer, JobRun, Notification, VendorTicket
from .customers import customer_context

TABS = {"customer": "Customer complaints", "vendor": "Vendor tickets", "matching": "Matching", "analytics": "Analytics"}


# ------------------------------------------------------------------ trouble tickets
@login_required
def tickets(request):
    tab = request.GET.get("tab", "customer")
    tab = tab if tab in TABS else "customer"
    links = [(label, f"?tab={key}", key == tab) for key, label in TABS.items()]
    return {"customer": customer_tab, "vendor": vendor_tab, "matching": matching_tab, "analytics": analytics_tab}[tab](request, links)


def issue_cards(rows, label):
    return [card(label, len(rows)), *[card(name, n, issue=name) for name, n in Counter(r["issue"] for r in rows).most_common(5)]]


def customer_tab(request, tabs):
    rows = [{"at": t.opened_at, "customer": t.customer.name, "a": t.a_party, "b": t.b_party, "issue": t.issue, "channel": t.channel, "media": t.media_ip,
             "_detail": [("Customer", t.customer.name), ("Opened", show(t.opened_at)), ("Calling number", t.a_party), ("Called number", t.b_party),
                         ("Issue", t.issue), ("Received by", t.channel), ("Media IP", show(t.media_ip))]} for t in services.match_tickets()]
    return list_page(
        request, "Trouble Tickets", "Problems that our customers reported.", rows,
        [col("at", "Opened"), col("customer", "Customer"), col("a", "Calling number"), col("b", "Called number"), col("issue", "Issue"),
         col("channel", "Received by"), col("media", "Media IP")], cards=issue_cards(rows, "All complaints"),
        filters=[{"key": "customer", "label": "Customer"}, {"key": "issue", "label": "Issue"}, {"key": "channel", "label": "Received by"}],
        date_key="at", sort="-at", tabs=tabs)


def vendor_tab(request, tabs):
    rows = [{"at": v.opened_at, "vendor": v.vendor, "a": v.a_party, "b": v.b_party, "issue": v.issue, "channel": v.channel,
             "_detail": [("Vendor", v.vendor), ("Opened", show(v.opened_at)), ("Calling number", v.a_party), ("Called number", v.b_party),
                         ("Issue", v.issue), ("Raised on", v.channel)]} for v in VendorTicket.objects.all()]
    return list_page(
        request, "Trouble Tickets", "Tickets that were raised for our vendors.", rows,
        [col("at", "Opened"), col("vendor", "Vendor"), col("a", "Calling number"), col("b", "Called number"), col("issue", "Issue"), col("channel", "Raised on")],
        cards=issue_cards(rows, "All vendor tickets"),
        filters=[{"key": "vendor", "label": "Vendor"}, {"key": "issue", "label": "Issue"}, {"key": "channel", "label": "Raised on"}],
        date_key="at", sort="-at", tabs=tabs)


def matching_tab(request, tabs):
    rows = []
    for t in services.match_tickets():
        v = t.vendor_ticket
        result = "Vendor ticket found" if v else "Follow up" if t.needs_follow_up else "No vendor ticket"
        rows.append({
            "at": t.opened_at, "customer": t.customer.name, "issue": t.issue, "result": result,
            "vendor": v.vendor if v else "", "vendor_issue": v.issue if v else "", "vendor_at": v.opened_at if v else None,
            "_filters": {"differs": "Yes" if v and v.issue != t.issue else "No"},
            "_detail": [("Customer", t.customer.name), ("Complaint opened", show(t.opened_at)), ("Calling number", t.a_party), ("Called number", t.b_party),
                        ("Customer's issue", t.issue), ("Result", result), ("Vendor", v.vendor if v else "–"),
                        ("Vendor ticket opened", show(v.opened_at) if v else "–"), ("Vendor's issue", v.issue if v else "–"),
                        ("Sent to the vendor", "Not confirmed"), ("Vendor reply", "No evidence available")]})
    counts = Counter(r["result"] for r in rows)
    return list_page(
        request, "Trouble Tickets", "A match means the same calling and called number within 72 hours. It shows that a vendor ticket exists. It does not prove that the complaint was sent or answered.", rows,
        [col("at", "Complaint opened"), col("customer", "Customer"), col("issue", "Customer's issue"), col("result", "Result", "badge"),
         col("vendor", "Vendor"), col("vendor_issue", "Vendor's issue"), col("vendor_at", "Vendor ticket opened")],
        cards=[card("Complaints", len(rows)), card("Vendor ticket found", counts["Vendor ticket found"], "good", result="Vendor ticket found"),
               card("Follow up (last 30 days)", counts["Follow up"], "warn", result="Follow up"),
               card("Older, no vendor ticket", counts["No vendor ticket"], "bad", result="No vendor ticket"),
               card("Issue names differ", sum(r["_filters"]["differs"] == "Yes" for r in rows), "warn", differs="Yes")],
        filters=[{"key": "result", "label": "Result"}, {"key": "customer", "label": "Customer"}, {"key": "vendor", "label": "Vendor"}],
        date_key="at", sort="-at", tabs=tabs)


def analytics_tab(request, tabs):
    matched, vendor = services.match_tickets(), list(VendorTicket.objects.all())
    found = [t for t in matched if t.vendor_ticket]
    ours, theirs = Counter(t.issue for t in matched), Counter(v.issue for v in vendor)
    top = max([*ours.values(), *theirs.values()], default=1)
    today = timezone.localdate()
    weeks = Counter((today - timezone.localtime(t.opened_at).date()).days // 7 for t in matched)
    return render(request, "portal/analytics.html", {
        "title": "Trouble Tickets", "tabs": tabs, "intro": "Customer complaints and vendor tickets side by side.", "menu_key": "tickets",
        "numbers": [("Customer complaints", len(matched), "plain"), ("Vendor tickets", len(vendor), "plain"),
                    ("Matched", f"{len(found)} ({percent(len(found), len(matched))}%)", "good"), ("Not matched", len(matched) - len(found), "bad"),
                    ("Follow up", sum(t.needs_follow_up for t in matched), "warn")],
        "trend_title": "Complaints per week", "trend": columns_chart([(today - timedelta(days=7 * i + 6), weeks.get(i, 0)) for i in range(12, -1, -1)]),
        "compare": [{"label": i, "ours": ours[i], "theirs": theirs[i], "ours_w": round(ours[i] * 100 / top), "theirs_w": round(theirs[i] * 100 / top)}
                    for i in sorted(set(ours) | set(theirs), key=lambda i: -ours[i])],
        "charts": [("Complaints by customer", bars(Counter(t.customer.name for t in matched), 6)),
                   ("Matched tickets by vendor", bars(Counter(t.vendor_ticket.vendor for t in found), 6, "good"))],
        "note": "Sent to vendor, vendor reply and resolved are not shown, because the data contains no proof for them."})


# ------------------------------------------------------------------ reputation
@login_required
def reputation(request):
    rows = []
    for c in services.live_customers().prefetch_related("reputation_reports"):
        report = next(iter(c.reputation_reports.all()), None)
        rows.append({"name": c.name, "rating": report.rating if report else "Not checked", "score": report.score if report else None,
                     "checked": report.checked_at if report else None, "_url": reverse("reputation_detail", args=[c.pk])})
    counts = Counter(r["rating"] for r in rows)
    return list_page(
        request, "Reputation", "How risky each customer looks. The score comes from the checks, calls, tracebacks and complaints in this portal. A higher score means more risk.", rows,
        [col("name", "Customer"), col("rating", "Risk", "rating"), col("score", "Score of 100", "num"), col("checked", "Last checked")],
        cards=[card("Customers", len(rows)), card("High risk", counts["High"], "bad", rating="High"), card("Medium risk", counts["Medium"], "warn", rating="Medium"),
               card("Low risk", counts["Low"], "good", rating="Low")], filters=[{"key": "rating", "label": "Risk"}], sort="-score")


@login_required
def reputation_detail(request, pk):
    customer = get_object_or_404(Customer, pk=pk, removed=False, region="usa")
    if request.method == "POST":
        if not request.user.can_edit:
            raise PermissionDenied
        report = services.build_reputation(customer)
        services.log(request, "Checked a reputation", customer)
        messages.success(request, f"New report: {report.rating} risk, score {report.score}.")
        return redirect("reputation_detail", pk)
    reports = [{"r": r, "tone": rating_tone(r.rating)} for r in customer.reputation_reports.all()[:10]]
    report = reports[0]["r"] if reports else None
    return render(request, "portal/reputation.html", {
        "title": customer.name, "c": customer, "report": report, "tone": rating_tone(report.rating) if report else "plain", "reports": reports,
        "findings": report.findings.order_by("-points", "id") if report else [], "menu_key": "reputation"})


# ------------------------------------------------------------------ reports
@login_required
def reports(request):
    return render(request, "portal/reports.html", {"title": "Reports", "customers": services.live_customers()})


@login_required
def report_customer(request):
    wanted = request.GET.get("customer", "")
    customer = get_object_or_404(Customer, pk=int(wanted) if wanted.isdecimal() else 0, removed=False)
    services.log(request, "Opened a report", f"Compliance - {customer.name}")
    return render(request, "portal/report_customer.html", customer_context(customer) | {"title": "Customer Compliance Report", "menu_key": "reports"})


@login_required
def report_table(request, kind):
    customers = services.with_status(services.live_customers())
    if kind == "revenue":
        title, head = "USA Revenue Report", ["Customer", "USA revenue (30 days)", "Receivable", "Payable", "Last traffic"]
        rows = [[c.name, show(c.usa_revenue, "money"), show(c.receivable, "money"), show(c.payable, "money"), show(c.last_traffic)]
                for c in sorted(customers, key=lambda c: -c.usa_revenue)]
        totals = [("Customers", len(customers)), ("Total USA revenue", show(sum(c.usa_revenue for c in customers), "money"))]
    else:
        title, head = "Weekly RMD Report", ["Customer", "RMD status", "Reference", "Filed on", "Note"]
        order = {"Not found": 0, "Needs attention": 1, "Not checked": 2, "Valid": 3}
        rows = []
        for c in customers:
            check = c.check_map.get("rmd")
            rows.append([c.name, check.get_status_display(), show(check.reference), show(check.filed_on), show(check.note)] if check
                        else [c.name, "Not checked", "–", "–", "–"])
        rows.sort(key=lambda r: (order[r[1]], r[0]))
        totals = [("Customers", len(customers)), *Counter(r[1] for r in rows).items()]
    services.log(request, "Opened a report", title)
    return render(request, "portal/report_table.html", {"title": title, "head": head, "rows": rows, "totals": totals, "now": timezone.now(), "menu_key": "reports"})


# ------------------------------------------------------------------ activity, notifications, updates
@login_required
def activity(request):
    rows = [{"at": a.at, "user": a.user.display_name if a.user else "Unknown", "action": a.action, "target": a.target, "ip": a.ip_address}
            for a in ActivityLog.objects.select_related("user")[:2000]]
    return list_page(
        request, "Activity", "Who did what, and when.", rows,
        [col("at", "Time"), col("user", "User"), col("action", "Action"), col("target", "Details"), col("ip", "IP address")],
        filters=[{"key": "user", "label": "User"}, {"key": "action", "label": "Action"}], date_key="at")


SCHEDULE = [("Compliance recheck", "Every day at 14:00"), ("Customer revenue", "Every minute"), ("STIR/SHAKEN", "Every 10 minutes"),
            ("Media IP report", "Every hour"), ("Trouble tickets", "Every day at 06:00"), ("Bad ANI report", "Every day at 07:00"),
            ("Honeypot calls", "Every day at 18:00")]


@login_required
def updates(request):
    last = {}
    for run in JobRun.objects.all()[:300]:
        last.setdefault(run.name, run)
    return render(request, "portal/updates.html", {"title": "Data Updates", "jobs": [(name, when, last.get(name)) for name, when in SCHEDULE]})


@login_required
def notifications(request):
    if request.method == "POST":
        request.user.read_notifications.add(*Notification.objects.exclude(read_by=request.user))
        return redirect("notifications")
    read = set(request.user.read_notifications.values_list("pk", flat=True))
    return render(request, "portal/notifications.html", {
        "title": "Notifications", "notes": [(n, n.pk in read) for n in Notification.objects.select_related("customer")[:100]]})


@login_required
def disclaimer(request):
    return render(request, "portal/disclaimer.html", {"title": "Disclaimer"})
