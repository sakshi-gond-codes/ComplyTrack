from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from accounts.permissions import admin_required, login_required_any, visible_companies
from compliance.models import ComplianceActivity
from compliance.services import log_action
from core.utils import querystring_without_page

from .forms import CompanyFilterForm, CompanyForm
from .models import Company

CLOSED = ["completed", "approved", "expired"]


def filtered_companies(request):
    """Shared by the list page and the export, so exports keep the filters."""
    companies = visible_companies(request.user, Company.objects.select_related("assigned_analyst"))
    form = CompanyFilterForm(request.GET or None)
    if form.is_bound and form.is_valid():
        data = form.cleaned_data
        if data["q"]:
            q = data["q"]
            companies = companies.filter(
                Q(name__icontains=q) | Q(registration_number__icontains=q)
                | Q(contact_person__icontains=q) | Q(email__icontains=q)
            )
        if data["industry"]:
            companies = companies.filter(industry=data["industry"])
        if data["status"]:
            companies = companies.filter(status=data["status"])
        if data["country"]:
            companies = companies.filter(country__icontains=data["country"])
        if data["analyst"]:
            companies = companies.filter(assigned_analyst=data["analyst"])
    today = timezone.localdate()
    companies = companies.annotate(
        open_count=Count("activities", filter=~Q(activities__status__in=CLOSED), distinct=True),
        overdue_count=Count("activities", filter=Q(activities__due_date__lt=today)
                            & ~Q(activities__status__in=CLOSED), distinct=True),
    )
    return form, companies.order_by("name")


@login_required_any
def company_list(request):
    form, companies = filtered_companies(request)
    page = Paginator(companies, 15).get_page(request.GET.get("page"))
    return render(request, "companies/list.html", {
        "form": form, "page_obj": page, "companies": page.object_list,
        "result_count": page.paginator.count,
        "querystring": querystring_without_page(request),
        "filters_active": any(v for k, v in request.GET.items() if k != "page"),
    })


@login_required_any
def company_detail(request, pk):
    company = get_object_or_404(
        visible_companies(request.user, Company.objects.select_related("assigned_analyst", "created_by")), pk=pk
    )
    activities = company.activities.select_related("activity_type", "assigned_to").order_by("due_date")
    stats = {
        "total": activities.count(),
        "open": activities.open().count(),
        "overdue": activities.overdue().count(),
        "completed": activities.closed().count(),
    }
    return render(request, "companies/detail.html", {
        "company": company,
        "activities": activities,
        "documents": company.documents.select_related("uploaded_by", "activity__activity_type")[:20],
        "history": company.audit_logs.select_related("actor")[:15],
        "stats": stats,
    })


@admin_required
def company_create(request):
    form = CompanyForm(request.POST or None)
    if request.method == "POST":
        if form.is_valid():
            company = form.save(commit=False)
            company.created_by = request.user
            company.save()
            log_action("created", request.user, company=company,
                       message=f"Company created (registration no. {company.registration_number}).")
            messages.success(request, f"Company '{company.name}' created.")
            return redirect(company)
        messages.error(request, "Please correct the errors below.")
    return render(request, "core/form_page.html", {
        "form": form, "title": "Add company", "icon": "bi-building-add",
        "cancel_url": "companies:list", "submit_label": "Create company",
    })


@admin_required
def company_edit(request, pk):
    company = get_object_or_404(Company, pk=pk)
    form = CompanyForm(request.POST or None, instance=company)
    if request.method == "POST":
        if form.is_valid():
            changed = form.changed_data
            form.save()
            if changed:
                labels = [form.fields[f].label or f for f in changed]
                log_action("updated", request.user, company=company,
                           message="Updated " + ", ".join(str(label) for label in labels) + ".")
            messages.success(request, f"Company '{company.name}' updated.")
            return redirect(company)
        messages.error(request, "Please correct the errors below.")
    return render(request, "core/form_page.html", {
        "form": form, "title": f"Edit company: {company.name}", "icon": "bi-building-gear",
        "cancel_url": "companies:list", "submit_label": "Save changes",
    })


@admin_required
def company_delete(request, pk):
    company = get_object_or_404(Company, pk=pk)
    activity_count = company.activities.count()
    document_count = company.documents.count()
    if request.method == "POST":
        name = company.name
        for document in company.documents.all():
            document.file.delete(save=False)
        log_action("deleted", request.user, company=company,
                   message=f"Company '{name}' deleted with {activity_count} activities and {document_count} documents.")
        company.delete()
        messages.success(request, f"Company '{name}' was deleted.")
        return redirect("companies:list")
    return render(request, "core/confirm_delete.html", {
        "object": company, "object_type": "company",
        "details": f"This also deletes {activity_count} compliance activit{'y' if activity_count == 1 else 'ies'} "
                   f"and {document_count} document{'s' if document_count != 1 else ''}.",
        "cancel_url": company.get_absolute_url(),
    })
