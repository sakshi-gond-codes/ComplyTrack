from django.contrib import messages
from django.contrib.auth import update_session_auth_hash
from django.contrib.auth.forms import PasswordChangeForm
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from compliance.models import ComplianceActivity

from .forms import AdminSetPasswordForm, ProfileForm, UserCreateForm, UserEditForm
from .models import User
from .permissions import admin_required, login_required_any


class _BootstrapPasswordChangeForm(PasswordChangeForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs["class"] = "form-control"


@login_required_any
def profile(request):
    user = request.user
    if request.method == "POST" and request.POST.get("form") == "profile":
        form = ProfileForm(request.POST, instance=user)
        password_form = _BootstrapPasswordChangeForm(user)
        if form.is_valid():
            form.save()
            messages.success(request, "Your profile was updated.")
            return redirect("accounts:profile")
        messages.error(request, "Please correct the errors below.")
    elif request.method == "POST" and request.POST.get("form") == "password":
        form = ProfileForm(instance=user)
        password_form = _BootstrapPasswordChangeForm(user, request.POST)
        if password_form.is_valid():
            password_form.save()
            update_session_auth_hash(request, password_form.user)
            messages.success(request, "Your password was changed.")
            return redirect("accounts:profile")
        messages.error(request, "Password was not changed. Please check the errors.")
    else:
        form = ProfileForm(instance=user)
        password_form = _BootstrapPasswordChangeForm(user)

    my_activities = ComplianceActivity.objects.filter(assigned_to=user)
    stats = {
        "open": my_activities.open().count(),
        "overdue": my_activities.overdue().count(),
        "completed": my_activities.closed().count(),
    }
    return render(request, "accounts/profile.html",
                  {"form": form, "password_form": password_form, "stats": stats})


@admin_required
def user_list(request):
    query = request.GET.get("q", "").strip()
    role = request.GET.get("role", "")
    today = timezone.localdate()
    users = User.objects.annotate(
        open_count=Count("assigned_activities", filter=~Q(
            assigned_activities__status__in=["completed", "approved", "expired"])),
        overdue_count=Count("assigned_activities", filter=Q(
            assigned_activities__due_date__lt=today) & ~Q(
            assigned_activities__status__in=["completed", "approved", "expired"])),
        company_count=Count("assigned_companies", distinct=True),
    )
    if query:
        users = users.filter(Q(username__icontains=query) | Q(first_name__icontains=query)
                             | Q(last_name__icontains=query) | Q(email__icontains=query))
    if role:
        users = users.filter(role=role)
    page = Paginator(users.order_by("role", "first_name"), 20).get_page(request.GET.get("page"))
    return render(request, "accounts/user_list.html",
                  {"page_obj": page, "users": page.object_list, "query": query, "role": role,
                   "role_choices": User.ROLE_CHOICES})


@admin_required
def user_create(request):
    form = UserCreateForm(request.POST or None, initial={"role": "analyst", "is_active": True})
    if request.method == "POST":
        if form.is_valid():
            user = form.save()
            messages.success(request, f"User '{user.username}' created.")
            return redirect("accounts:user_list")
        messages.error(request, "Please correct the errors below.")
    return render(request, "core/form_page.html", {
        "form": form, "title": "Add user", "icon": "bi-person-plus",
        "cancel_url": "accounts:user_list", "submit_label": "Create user",
    })


@admin_required
def user_edit(request, pk):
    user = get_object_or_404(User, pk=pk)
    editing_self = user.pk == request.user.pk
    form = UserEditForm(request.POST or None, instance=user, editing_self=editing_self)
    if request.method == "POST":
        if form.is_valid():
            form.save()
            messages.success(request, f"User '{user.username}' updated.")
            return redirect("accounts:user_list")
        messages.error(request, "Please correct the errors below.")
    return render(request, "core/form_page.html", {
        "form": form, "title": f"Edit user: {user.username}", "icon": "bi-person-gear",
        "cancel_url": "accounts:user_list", "submit_label": "Save changes",
        "help": "You cannot change your own role or deactivate yourself." if editing_self else "",
    })


@admin_required
def user_set_password(request, pk):
    user = get_object_or_404(User, pk=pk)
    form = AdminSetPasswordForm(user, request.POST or None)
    if request.method == "POST":
        if form.is_valid():
            form.save()
            messages.success(request, f"Password reset for '{user.username}'.")
            return redirect("accounts:user_list")
        messages.error(request, "Please correct the errors below.")
    return render(request, "core/form_page.html", {
        "form": form, "title": f"Reset password: {user.username}", "icon": "bi-key",
        "cancel_url": "accounts:user_list", "submit_label": "Set password",
    })
