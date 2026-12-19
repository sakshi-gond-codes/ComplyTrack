from django.conf import settings

from .models import Notification

MENU = [
    ("", [("dashboard", "Dashboard")]),
    ("Customers", [("live_usa", "Live USA Customers"), ("international", "International")]),
    ("FCC compliance", [("check_fcc499", "FCC 499"), ("check_rmd", "RMD"), ("check_frn", "FRN"), ("check_ipr", "Registry (IPR)"), ("fusf", "FUSF Forms")]),
    ("Call risk", [("sip_shield", "SIP Shield"), ("honeypot", "Honeypot"), ("bad_ani", "Bad ANI"), ("media_ip", "Media IP"), ("stir_shaken", "STIR/SHAKEN")]),
    ("Support", [("tickets", "Trouble Tickets"), ("reputation", "Reputation")]),
    ("More", [("reports", "Reports"), ("activity", "Activity"), ("updates", "Data Updates"), ("disclaimer", "Disclaimer")]),
]


def layout(request):
    if not request.user.is_authenticated:
        return {"debug_login": settings.DEBUG}   # demo accounts are only shown on a local copy
    return {"menu": MENU, "unread": Notification.objects.exclude(read_by=request.user).count(),
            "current": request.resolver_match.url_name if request.resolver_match else ""}
