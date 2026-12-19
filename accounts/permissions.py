"""
Role-based access control for ComplyTrack.

Every rule is enforced on the server (views + querysets), not only by hiding
buttons in templates.

    Admin              full access
    Compliance Analyst assigned companies/activities: update status, notes, documents
    Viewer             read-only everywhere
"""

from functools import wraps

from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied
from django.db.models import Q

ADMIN = "admin"
ANALYST = "analyst"
VIEWER = "viewer"


def user_roles(user):
    if not user.is_authenticated or not user.is_active:
        return set()
    if user.is_admin_role:
        return {ADMIN}
    if user.is_analyst_role:
        return {ANALYST}
    return {VIEWER}


def role_required(*roles, message=None):
    """Allow the view only for the given roles (Admin is always allowed)."""
    allowed = set(roles) | {ADMIN}

    def decorator(view_func):
        @wraps(view_func)
        def wrapper(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return redirect_to_login(request.get_full_path())
            if not user_roles(request.user) & allowed:
                raise PermissionDenied(
                    message or "Your role does not allow this action."
                )
            return view_func(request, *args, **kwargs)

        return wrapper

    return decorator


login_required_any = role_required(ADMIN, ANALYST, VIEWER)
admin_required = role_required(ADMIN, message="Only Admin users can perform this action.")
editor_required = role_required(
    ADMIN, ANALYST, message="Viewer accounts are read-only and cannot make changes."
)


# ---------------------------------------------------------------------------
# Object-level scoping
# ---------------------------------------------------------------------------

def visible_companies(user, queryset=None):
    from companies.models import Company

    queryset = Company.objects.all() if queryset is None else queryset
    if user.is_analyst_role:
        return queryset.filter(
            Q(assigned_analyst=user) | Q(activities__assigned_to=user)
        ).distinct()
    return queryset


def visible_activities(user, queryset=None):
    from compliance.models import ComplianceActivity

    queryset = ComplianceActivity.objects.all() if queryset is None else queryset
    if user.is_analyst_role:
        return queryset.filter(
            Q(assigned_to=user) | Q(company__assigned_analyst=user)
        ).distinct()
    return queryset


def visible_documents(user, queryset=None):
    from compliance.models import Document

    queryset = Document.objects.all() if queryset is None else queryset
    if user.is_analyst_role:
        return queryset.filter(
            Q(company__assigned_analyst=user)
            | Q(activity__assigned_to=user)
            | Q(uploaded_by=user)
        ).distinct()
    return queryset


def can_update_activity(user, activity):
    """Admin: any activity. Analyst: only activities assigned to them or their companies."""
    if user.is_admin_role:
        return True
    if user.is_analyst_role:
        return activity.assigned_to_id == user.pk or activity.company.assigned_analyst_id == user.pk
    return False


def check_can_update_activity(user, activity):
    if not can_update_activity(user, activity):
        raise PermissionDenied("You are not allowed to update this compliance activity.")
