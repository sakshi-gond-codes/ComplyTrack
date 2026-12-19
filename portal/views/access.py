"""Who may do what. These checks run on the server, so hiding a button is never the only protection."""
from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied


def editor_required(view):
    """Admin and Compliance Analyst. Viewers can only read."""
    @wraps(view)
    @login_required
    def inner(request, *args, **kwargs):
        if not request.user.can_edit:
            raise PermissionDenied
        return view(request, *args, **kwargs)
    return inner


def admin_required(view):
    @wraps(view)
    @login_required
    def inner(request, *args, **kwargs):
        if not request.user.is_admin_role:
            raise PermissionDenied
        return view(request, *args, **kwargs)
    return inner
