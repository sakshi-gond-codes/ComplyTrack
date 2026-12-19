"""Dashboard, customers, FCC checks and FUSF forms."""
from collections import Counter
from datetime import timedelta
from pathlib import Path

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Sum
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from .. import services
from ..forms import CustomerForm, DocumentForm, FusfUploadForm, read_customer_csv
from ..lists import card, col, columns_chart, list_page, percent, rating_tone, tone
from ..models import CORE_KINDS, CheckKind, CheckStatus, Customer, Document, FusfForm, HoneypotCall
from .access import admin_required, editor_required


@login_required
def dashboard(request):
    customers = services.with_status(services.live_customers())
    overall = Counter(c.overall for c in customers)
    total, today = len(customers), timezone.localdate()
    calls = HoneypotCall.objects.filter(called_at__gte=timezone.now() - timedelta(days=30))
    by_day = Counter(timezone.localtime(at).date() for at in
                     calls.filter(risk__in=["High", "Critical"]).values_list("called_at", flat=True))
    trend = [(today - timedelta(days=i), by_day.get(today - timedelta(days=i), 0)) for i in range(13, -1, -1)]

    checks = []
    for kind in CORE_KINDS:
        counts = Counter(c.check_map[kind].status if kind in c.check_map else CheckStatus.UNCHECKED for c in customers)
        attention = counts[CheckStatus.ATTENTION] + counts[CheckStatus.UNCHECKED]
        checks.append({"label": kind.label, "url": reverse(f"check_{kind.value}"), "ok": counts[CheckStatus.OK],
                       "attention": attention, "missing": counts[CheckStatus.MISSING],
                       "ok_pct": percent(counts[CheckStatus.OK], total), "attention_pct": percent(attention, total),
                       "missing_pct": percent(counts[CheckStatus.MISSING], total)})

    live = reverse("live_usa")
    todo = [
        (overall[services.NOT_COMPLIANT], "customers are not compliant", f"{live}?overall=Not+compliant", "bad"),
        (overall[services.REVIEW], "customers need a review", f"{live}?overall=Needs+review", "warn"),
        (fusf_rows(today.year)[1]["Pending"], f"FUSF forms are pending for {today.year}", reverse("fusf") + "?status=Pending", "warn"),
        (sum(t.needs_follow_up for t in services.match_tickets()), "recent complaints have no vendor ticket",
         reverse("tickets") + "?tab=matching&result=Follow+up", "warn"),
        (calls.filter(risk="Critical").count(), "critical calls in the last 30 days", reverse("honeypot") + f"?risk=Critical&from={today - timedelta(days=30)}", "bad"),
    ]
    problem = [c for c in customers if c.overall != services.COMPLIANT]
    problem.sort(key=lambda c: (c.overall != services.NOT_COMPLIANT, -c.usa_revenue))
    order = {services.NOT_COMPLIANT: 0, services.REVIEW: 1, services.COMPLIANT: 2}
    board = [(c, "".join(word[0] for word in c.name.split()[:2]).upper(), tone(c.overall))
             for c in sorted(customers, key=lambda c: (order[c.overall], c.name))]
    return render(request, "portal/dashboard.html", {
        "title": "Dashboard", "total": total, "good": overall[services.COMPLIANT], "review": overall[services.REVIEW],
        "bad": overall[services.NOT_COMPLIANT], "board": board,
        "todo": [t for t in todo if t[0]], "checks": checks, "trend": columns_chart(trend),
        "problem": [{"c": c, "tone": tone(c.overall), "checks": [
            (k.label, c.check_map[k].get_status_display(), tone(c.check_map[k].get_status_display())) for k in CORE_KINDS if k in c.check_map]}
            for c in problem[:8]]})


# ------------------------------------------------------------------ customer lists
@login_required
def live_usa(request):
    today = timezone.localdate()
    customers = services.with_status(services.live_customers())
    rows = []
    for c in customers:
        recent = c.last_traffic and (today - c.last_traffic).days <= 7
        row = {"name": c.name, "overall": c.overall, "revenue": c.usa_revenue, "last_traffic": c.last_traffic,
               "_filters": {"traffic": "Live (last 7 days)" if recent else "Not live"}, "_url": reverse("customer", args=[c.pk])}
        for kind in CORE_KINDS:
            row[kind.value] = c.check_map[kind].get_status_display() if kind in c.check_map else "Not checked"
        rows.append(row)
    counts = Counter(c.overall for c in customers)
    actions = []
    if request.user.can_edit:
        actions += [("Add customer", reverse("customer_add")), ("Import CSV", reverse("customer_import"))]
    if request.user.is_admin_role:
        actions.append(("Removed customers", reverse("removed_customers")))
    return list_page(
        request, "Live USA Customers", "Customers who send calls to the USA and earn more than $1. Click a name to open the customer.", rows,
        [col("name", "Customer"), col("overall", "Compliance", "badge"), *[col(k.value, k.label, "badge") for k in CORE_KINDS],
         col("revenue", "USA revenue", "money")],
        cards=[card("All customers", len(rows)),
               card("Fully compliant", counts[services.COMPLIANT], "good", overall=services.COMPLIANT),
               card("Needs review", counts[services.REVIEW], "warn", overall=services.REVIEW),
               card("Not compliant", counts[services.NOT_COMPLIANT], "bad", overall=services.NOT_COMPLIANT)],
        filters=[{"key": "overall", "label": "Compliance"}, {"key": "traffic", "label": "Traffic"}], sort="-revenue", actions=actions)


@login_required
def international(request):
    rows = [{"name": c.name, "country": c.country, "contact": c.contact_name, "email": c.contact_email, "phone": c.contact_phone,
             "last_traffic": c.last_traffic, "_url": reverse("customer", args=[c.pk])}
            for c in Customer.objects.filter(region="intl", removed=False)]
    return list_page(
        request, "International Customers", "Customers outside the USA. FCC checks do not apply to them.", rows,
        [col("name", "Customer"), col("country", "Country"), col("contact", "Contact"), col("email", "E-mail"), col("phone", "Phone"),
         col("last_traffic", "Last traffic")], filters=[{"key": "country", "label": "Country"}], sort="name")


# ------------------------------------------------------------------ one customer
def customer_context(customer):
    checks = {c.kind: c for c in customer.checks.all()}
    rows = []
    for kind in CheckKind:
        check = checks.get(kind)
        status = check.get_status_display() if check else "Not checked"
        rows.append({"kind": kind.value, "label": kind.label, "status": status, "tone": tone(status), "check": check, "core": kind in CORE_KINDS})
    overall = services.overall_status({k: c.status for k, c in checks.items()})
    report = customer.reputation_reports.first()
    return {
        "title": customer.name, "menu_key": "live_usa" if customer.region == "usa" else "international", "c": customer,
        "is_usa": customer.region == "usa", "checks": rows, "overall": overall, "overall_tone": tone(overall),
        "revenue": columns_chart([(r.month, float(r.amount)) for r in customer.revenue_months.all()]),
        "fusf": customer.fusf_forms.order_by("-year"), "documents": customer.documents.select_related("uploaded_by"),
        "document_form": DocumentForm(), "tracebacks": customer.tracebacks.all(),
        "history": [{"h": h, "old": tone(h.get_old_status_display()), "new": tone(h.get_new_status_display())}
                    for h in customer.history.select_related("changed_by")[:15]],
        "calls": customer.honeypot_calls.count(), "risky_calls": customer.honeypot_calls.filter(risk__in=["High", "Critical"]).count(),
        "media_ips": sum(r.customer_id == customer.pk for r in services.latest_media_ips()), "ticket_count": customer.tickets.count(),
        "stir": customer.stir_days.aggregate(a=Sum("level_a"), b=Sum("level_b"), c=Sum("level_c"), none=Sum("unsigned")),
        "report": report, "report_tone": rating_tone(report.rating) if report else "plain", "now": timezone.now()}


@login_required
def customer_detail(request, pk):
    customer = get_object_or_404(Customer, pk=pk, removed=False)
    services.log(request, "Opened a customer", customer)
    return render(request, "portal/customer.html", customer_context(customer))


def form_page(request, form, title, intro, button, back):
    return render(request, "portal/form.html", {"form": form, "title": title, "intro": intro, "button": button, "back": back, "menu_key": "live_usa"})


@editor_required
def customer_add(request):
    form = CustomerForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        customer = form.save()
        services.log(request, "Added a customer", customer)
        messages.success(request, f"{customer.name} was added. Run the checks to see its compliance status.")
        return redirect("customer", customer.pk)
    return form_page(request, form, "Add customer", "Customers appear in Live USA when their USA revenue is above $1.", "Add customer", reverse("live_usa"))


@editor_required
def customer_edit(request, pk):
    customer = get_object_or_404(Customer, pk=pk, removed=False)
    form = CustomerForm(request.POST or None, instance=customer)
    if request.method == "POST" and form.is_valid():
        form.save()
        services.log(request, "Edited a customer", customer)
        messages.success(request, "The changes were saved.")
        return redirect("customer", customer.pk)
    return form_page(request, form, "Edit customer", "", "Save changes", reverse("customer", args=[pk]))


@editor_required
def customer_import(request):
    """Step 1 shows a preview. Step 2 saves the good rows. Nothing is saved before the user confirms."""
    if request.method == "POST" and "confirm" in request.POST:
        saved = 0
        with transaction.atomic():
            for row in request.session.pop("import_rows", []):
                form = CustomerForm(row)
                if form.is_valid():      # checked again: the data may have changed since the preview
                    form.save()
                    saved += 1
        services.log(request, "Imported customers", f"{saved} customers")
        messages.success(request, f"{saved} customers were imported.")
        return redirect("live_usa")
    context = {"title": "Import customers", "menu_key": "live_usa"}
    if request.method == "POST":
        upload = request.FILES.get("file")
        rows, error = read_customer_csv(upload) if upload else ([], "Choose a CSV file first.")
        good = [r for r in rows if not r["errors"]]
        request.session["import_rows"] = [r["data"] for r in good]
        context |= {"rows": rows, "error": error, "good": len(good), "problems": len(rows) - len(good)}
    return render(request, "portal/import.html", context)


@admin_required
def customer_remove(request, pk):
    customer = get_object_or_404(Customer, pk=pk, removed=False)
    if request.method == "POST":
        customer.removed = True
        customer.save(update_fields=["removed"])
        services.log(request, "Removed a customer", customer)
        messages.success(request, f"{customer.name} was removed. You can restore it from Removed customers.")
        return redirect("live_usa")
    return render(request, "portal/remove.html", {"title": "Remove customer", "c": customer, "menu_key": "live_usa"})


@admin_required
def removed_customers(request):
    if request.method == "POST":
        wanted = request.POST.get("id", "")
        customer = get_object_or_404(Customer, pk=int(wanted) if wanted.isdecimal() else 0, removed=True)
        customer.removed = False
        customer.save(update_fields=["removed"])
        services.log(request, "Restored a customer", customer)
        messages.success(request, f"{customer.name} was restored.")
        return redirect("removed_customers")
    return render(request, "portal/removed.html", {"title": "Removed customers", "customers": Customer.objects.filter(removed=True), "menu_key": "live_usa"})


@editor_required
@require_POST
def run_checks(request, pk):
    customer = get_object_or_404(Customer, pk=pk, region="usa", removed=False)
    wanted = request.POST.get("kind")
    kinds = [wanted] if wanted in CheckKind.values else CheckKind.values
    for kind in kinds:
        services.run_check(customer, kind, request.user)
    single = len(kinds) == 1
    services.log(request, "Ran a check", f"{customer.name} - {CheckKind(kinds[0]).label if single else 'all checks'}")
    messages.success(request, "The check is done." if single else "All checks are done.")
    return redirect("customer", pk)


@editor_required
@require_POST
def document_add(request, pk):
    customer = get_object_or_404(Customer, pk=pk, removed=False)
    form = DocumentForm(request.POST, request.FILES)
    if form.is_valid():
        document = form.save(commit=False)
        document.customer, document.uploaded_by = customer, request.user
        document.save()
        services.log(request, "Uploaded a document", f"{customer.name} - {document.title}")
        messages.success(request, "The document was uploaded.")
    else:
        messages.error(request, " ".join(error for items in form.errors.values() for error in items))
    return redirect(reverse("customer", args=[pk]) + "#documents")


@login_required
def download(request, kind, pk):
    """Uploaded files are only available to signed-in users."""
    item = get_object_or_404({"document": Document, "fusf": FusfForm}[kind], pk=pk, customer__removed=False)
    if not item.file or not Path(item.file.path).exists():
        raise Http404
    name = Path(item.file.name).name
    services.log(request, "Downloaded a file", name)
    return FileResponse(item.file.open("rb"), as_attachment=True, filename=name)


# ------------------------------------------------------------------ FCC checks
CHECK_PAGES = {
    CheckKind.FCC499: ("FCC 499", "Telecom companies report their revenue to the FCC on Form 499. This page shows who has a valid filing."),
    CheckKind.RMD: ("RMD", "Robocall Mitigation Database. Providers register here and say how they stop illegal robocalls."),
    CheckKind.FRN: ("FRN", "FCC Registration Number. Companies use it when they deal with the FCC."),
    CheckKind.IPR: ("Registry Verification", "Intermediate Provider Registry (IPR). In this portal, a customer who is not found here cannot be fully compliant."),
}


@login_required
def check_page(request, kind):
    kind = CheckKind(kind)
    title, intro = CHECK_PAGES[kind]
    rows = []
    for c in services.with_status(services.live_customers()):
        check = c.check_map.get(kind)
        row = {"name": c.name, "status": "Not checked", "frn": c.frn, "_url": reverse("customer", args=[c.pk])}
        if check:
            row |= {"status": check.get_status_display(), "reference": check.reference, "filed": check.filed_on, "note": check.note, "checked": check.checked_at}
        rows.append(row)
    counts = Counter(r["status"] for r in rows)
    return list_page(
        request, title, intro, rows,
        [col("name", "Customer"), col("status", "Status", "badge"), col("reference", "Reference"), col("frn", "FRN"), col("filed", "Filed on"),
         col("note", "Note"), col("checked", "Last checked")],
        cards=[card("All customers", len(rows)), card("Valid", counts["Valid"], "good", status="Valid"),
               card("Needs attention", counts["Needs attention"], "warn", status="Needs attention"),
               card("Not found", counts["Not found"], "bad", status="Not found")],
        filters=[{"key": "status", "label": "Status"}], sort="name", recheck=request.user.can_edit)


@editor_required
@require_POST
def recheck_all(request):
    message = services.recheck_all(request.user)
    services.log(request, "Checked all customers", message)
    messages.success(request, message)
    target = request.POST.get("next", "")
    return redirect(target if target in [reverse(f"check_{k.value}") for k in CORE_KINDS] else "updates")


# ------------------------------------------------------------------ FUSF
def fusf_rows(year):
    forms = {f.customer_id: f for f in FusfForm.objects.filter(year=year)}
    rows = []
    for c in services.fusf_customers():
        form = forms.get(c.pk)
        done = bool(form and form.done)
        rows.append({"name": c.name, "status": "Done" if done else "Pending", "reason": form.pending_reason if form and not done else "",
                     "revenue": c.usa_revenue, "updated": form.updated_at if form else None, "_url": reverse("fusf_edit", args=[c.pk, year])})
    return rows, Counter(r["status"] for r in rows)


@login_required
def fusf(request):
    this_year = timezone.localdate().year
    years = [this_year, this_year - 1]
    year = int(request.GET["year"]) if request.GET.get("year") in map(str, years) else this_year
    rows, counts = fusf_rows(year)
    return list_page(
        request, "FUSF Forms", f"Federal Universal Service Fund forms for {year}. They are tracked for customers with more than $5 of USA revenue. Click a name to update its form.", rows,
        [col("name", "Customer"), col("status", "Form", "badge"), col("reason", "Why it is pending"), col("revenue", "USA revenue", "money"), col("updated", "Updated")],
        cards=[card("Customers", len(rows)), card("Done", counts["Done"], "good", status="Done"), card("Pending", counts["Pending"], "warn", status="Pending")],
        filters=[{"key": "status", "label": "Form"}], sort="name", tabs=[(str(y), f"?year={y}", y == year) for y in years])


@login_required
def fusf_edit(request, pk, year):
    customer = get_object_or_404(services.fusf_customers(), pk=pk)
    this_year = timezone.localdate().year
    if year not in (this_year, this_year - 1):
        raise Http404
    current = FusfForm.objects.filter(customer=customer, year=year).first()
    form = FusfUploadForm(request.POST or None, request.FILES or None, initial={"pending_reason": current.pending_reason if current else ""})
    if request.method == "POST":
        if not request.user.can_edit:
            raise PermissionDenied
        if form.is_valid():
            current = current or FusfForm(customer=customer, year=year)
            if form.cleaned_data["file"]:
                current.file, current.done, current.pending_reason = form.cleaned_data["file"], True, ""
            elif not current.done:
                current.pending_reason = form.cleaned_data["pending_reason"]
            current.save()
            services.log(request, "Updated a FUSF form", f"{customer.name} - {year}")
            messages.success(request, "The FUSF form was saved.")
            return redirect(reverse("fusf") + f"?year={year}")
    return render(request, "portal/fusf_edit.html", {"title": f"FUSF form {year}", "c": customer, "year": year, "current": current, "form": form, "menu_key": "fusf"})
