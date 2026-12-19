from django.apps import AppConfig


def log_sign_in(sender, request, user, **kwargs):
    from .models import ActivityLog
    ActivityLog.objects.create(user=user, action="Signed in", ip_address=request.META.get("REMOTE_ADDR") or None if request else None)


class PortalConfig(AppConfig):
    name = "portal"

    def ready(self):
        from django.contrib.auth.signals import user_logged_in
        user_logged_in.connect(log_sign_in, dispatch_uid="log_sign_in")
