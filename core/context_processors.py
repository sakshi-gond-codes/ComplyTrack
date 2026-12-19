from django.conf import settings

from .reporting import notification_summary


def app_context(request):
    user = getattr(request, "user", None)
    context = {"APP_NAME": "ComplyTrack", "UPCOMING_DAYS": settings.UPCOMING_DAYS}
    if user is None or not user.is_authenticated:
        return context
    if not hasattr(request, "_notification_summary"):
        try:
            request._notification_summary = notification_summary(user)
        except Exception:  # never break a page because of the badge
            request._notification_summary = {"total": 0}
    context.update({
        "notifications": request._notification_summary,
        "is_admin_user": user.is_admin_role,
        "is_analyst_user": user.is_analyst_role,
        "is_viewer_user": user.is_viewer_role,
        "can_edit": user.is_admin_role or user.is_analyst_role,
    })
    return context
