"""Call risk: SIP Shield, Honeypot, Bad ANI, Media IP and STIR/SHAKEN."""
import io
import math
import struct
import wave
from collections import Counter
from datetime import timedelta

from django.contrib.auth.decorators import login_required
from django.db.models import Sum
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.utils import timezone

from .. import services
from ..lists import bars, card, col, columns_chart, list_page, percent, show
from ..models import BadAni, HoneypotCall, MediaIpReport, StirDay

HARMFUL = ("Fraud or scam", "Illegal robocall")


def name_of(customer):
    return customer.name if customer else "Unknown"


# ------------------------------------------------------------------ honeypot
@login_required
def honeypot(request):
    rows, counts = [], Counter()
    for h in HoneypotCall.objects.select_related("customer"):
        serious = h.risk in ("High", "Critical")
        rows.append({
            "at": h.called_at, "ani": h.ani, "dni": h.dni, "kind": h.classification, "campaign": h.campaign, "risk": h.risk, "score": h.score,
            "audio": h.pk if h.has_audio else None,
            "_filters": {"verified": show(h.verified), "pii": show(h.has_pii), "serious": show(serious)},
            "_detail": [
                ("Carrier", name_of(h.customer)), ("Date and time", show(h.called_at)), ("Calling number", h.ani), ("Called number", h.dni),
                ("Type", h.classification), ("Campaign", h.campaign), ("Risk", f"{h.risk} (score {h.score} of 100)"),
                ("STIR/SHAKEN", f"Level {h.attestation}" if h.attestation else "Not signed"), ("Caller ID verified", show(h.verified)),
                ("Recorded message", show(h.prerecorded)), ("Asked for personal details", show(h.has_pii)),
                ("Red flag", h.red_flag or "None"), ("Summary", h.summary)]})
        counts[h.classification] += 1
        counts["verified"] += h.verified
        counts["pii"] += h.has_pii
        counts["serious"] += serious
    return list_page(
        request, "Honeypot", "A honeypot is a phone number that nobody should call. Calls to it help to find scams and illegal robocalls. A verified caller ID does not mean that a call is safe.", rows,
        [col("at", "Date and time"), col("ani", "Calling number"), col("dni", "Called number"), col("kind", "Type", "badge"),
         col("campaign", "Campaign"), col("risk", "Risk", "badge"), col("score", "Score", "num"), col("audio", "Audio", "audio")],
        cards=[card("Calls analysed", len(rows)),
               card("Fraud or scam", counts["Fraud or scam"], "bad", kind="Fraud or scam"),
               card("Illegal robocall", counts["Illegal robocall"], "bad", kind="Illegal robocall"),
               card("Unwanted marketing", counts["Unwanted marketing"], "warn", kind="Unwanted marketing"),
               card("Needs review", counts["Needs review"], "warn", kind="Needs review"),
               card("High or critical risk", counts["serious"], "bad", serious="Yes"),
               card("Caller ID verified", counts["verified"], "good", verified="Yes"),
               card("Asked for personal details", counts["pii"], "warn", pii="Yes")],
        filters=[{"key": "kind", "label": "Type"}, {"key": "risk", "label": "Risk"}, {"key": "campaign", "label": "Campaign"}],
        date_key="at", sort="-at", actions=[("Analytics", reverse("honeypot_analytics"))])


@login_required
def honeypot_analytics(request):
    calls = list(HoneypotCall.objects.filter(called_at__gte=timezone.now() - timedelta(days=30)).select_related("customer"))
    harmful = [c for c in calls if c.classification in HARMFUL]
    today = timezone.localdate()
    days = Counter(timezone.localtime(c.called_at).date() for c in harmful)
    hours = Counter(timezone.localtime(c.called_at).hour for c in calls)
    return render(request, "portal/analytics.html", {
        "title": "Honeypot Analytics", "menu_key": "honeypot", "back": reverse("honeypot"),
        "intro": "The last 30 days. Harmful means fraud, scam or illegal robocall.",
        "numbers": [("Calls analysed", len(calls), "plain"), ("Harmful calls", len(harmful), "bad"),
                    ("Harmful share", f"{percent(len(harmful), len(calls))}%", "bad"),
                    ("Recorded messages", sum(c.prerecorded for c in calls), "warn"),
                    ("Caller ID verified", f"{percent(sum(c.verified for c in calls), len(calls))}%", "good")],
        "trend_title": "Harmful calls per day",
        "trend": columns_chart([(today - timedelta(days=i), days.get(today - timedelta(days=i), 0)) for i in range(29, -1, -1)]),
        "charts": [
            ("Calls by type", bars(Counter(c.classification for c in calls), color="auto")),
            ("Calls by risk", bars([(r, sum(c.risk == r for c in calls)) for r in ("Critical", "High", "Medium", "Low")], color="auto")),
            ("Carriers with the most harmful calls", bars(Counter(name_of(c.customer) for c in harmful), 6, "bad")),
            ("Top red flags", bars(Counter(c.red_flag for c in calls if c.red_flag), 6, "warn")),
            ("Harmful campaigns", bars(Counter(c.campaign for c in harmful), 6, "bad")),
            ("Busiest hours", bars([(f"{h:02d}:00", n) for h, n in hours.most_common(6)]))],
        "note": "Carrier numbers only describe the calls in this sample. They do not describe a carrier's whole network."})


@login_required
def honeypot_audio(request, pk):
    """A generated beep. Dummy calls have no real recording."""
    get_object_or_404(HoneypotCall, pk=pk, has_audio=True)
    rate, buffer = 8000, io.BytesIO()
    tones = (350 + pk % 60, 440)
    with wave.open(buffer, "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(rate)
        out.writeframes(b"".join(
            struct.pack("<h", int(6000 * math.sin(2 * math.pi * tones[(i // 2000) % 2] * i / rate))) for i in range(rate)))
    return HttpResponse(buffer.getvalue(), content_type="audio/wav")


# ------------------------------------------------------------------ bad ANI and media IP
@login_required
def bad_ani(request):
    rows = [{"day": b.report_date, "ani": b.ani, "calls": b.calls, "likelihood": b.likelihood, "customer": name_of(b.customer),
             "_detail": [("Calling number", b.ani), ("Report date", show(b.report_date)), ("Calls", show(b.calls, "num")),
                         ("Spam likelihood", b.likelihood), ("Customer", name_of(b.customer))]}
            for b in BadAni.objects.select_related("customer").order_by("-report_date", "-calls")]
    counts = Counter(r["likelihood"] for r in rows)
    return list_page(
        request, "Bad ANI Report", "ANI means the calling number. These numbers look like spam and should be blocked.", rows,
        [col("day", "Report date"), col("ani", "Calling number"), col("calls", "Calls", "num"), col("likelihood", "Spam likelihood", "badge"), col("customer", "Customer")],
        cards=[card("Report entries", len(rows)), card("Calls", sum(r["calls"] for r in rows)),
               card("Almost certainly", counts["Almost certainly"], "bad", likelihood="Almost certainly"),
               card("Probably", counts["Probably"], "warn", likelihood="Probably"), card("Maybe", counts["Maybe"], "warn", likelihood="Maybe")],
        filters=[{"key": "likelihood", "label": "Likelihood"}, {"key": "customer", "label": "Customer"}], date_key="day",
        month=columns_chart(services.day_counts(BadAni)), month_title="Numbers reported per day, last 30 days")


def media_rows():
    return [{"ip": m.ip, "risk": m.risk, "isp": m.isp, "customer": name_of(m.customer), "day": m.report_date,
             "_detail": [("Media IP", m.ip), ("Risk", m.risk), ("Network", m.isp), ("Customer", name_of(m.customer)), ("Newest report", show(m.report_date))]}
            for m in services.latest_media_ips()]


@login_required
def media_ip(request):
    rows = media_rows()
    counts = Counter(r["risk"] for r in rows)
    return list_page(
        request, "Media IP", "Servers that carried the sound of risky calls. Each IP is counted once, and its newest report decides the risk.", rows,
        [col("ip", "Media IP"), col("risk", "Risk", "badge"), col("isp", "Network"), col("customer", "Customer"), col("day", "Newest report")],
        cards=[card("Risky IPs", len(rows)), card("Critical High", counts["Critical High"], "bad", risk="Critical High"),
               card("Very High", counts["Very High"], "bad", risk="Very High"), card("High", counts["High"], "warn", risk="High")],
        filters=[{"key": "risk", "label": "Risk"}, {"key": "isp", "label": "Network"}, {"key": "customer", "label": "Customer"}], date_key="day",
        month=columns_chart(services.day_counts(MediaIpReport)), month_title="IPs reported per day, last 30 days")


ANI_LEVEL = {"Almost certainly": "Critical High", "Probably": "Very High", "Maybe": "High"}


@login_required
def sip_shield(request):
    """Uses the same rows as the Media IP page, so both pages always agree."""
    rows = [{"item": r["ip"], "source": "Media IP", "risk": r["risk"], "customer": r["customer"], "day": r["day"], "_detail": r["_detail"]} for r in media_rows()]
    newest = {b.ani: b for b in BadAni.objects.select_related("customer").order_by("report_date")}
    rows += [{"item": b.ani, "source": "Calling number", "risk": ANI_LEVEL[b.likelihood], "customer": name_of(b.customer), "day": b.report_date,
              "_detail": [("Calling number", b.ani), ("Spam likelihood", b.likelihood), ("Calls on that day", show(b.calls, "num")),
                          ("Customer", name_of(b.customer)), ("Newest report", show(b.report_date))]} for b in newest.values()]
    risks, sources = Counter(r["risk"] for r in rows), Counter(r["source"] for r in rows)
    return list_page(
        request, "SIP Shield", "Everything to block, in one list: risky media IPs and bad calling numbers.", rows,
        [col("item", "IP or number"), col("source", "Source"), col("risk", "Risk", "badge"), col("customer", "Customer"), col("day", "Newest report")],
        cards=[card("Critical High", risks["Critical High"], "bad", risk="Critical High"), card("Very High", risks["Very High"], "bad", risk="Very High"),
               card("High", risks["High"], "warn", risk="High"), card("Media IPs", sources["Media IP"], source="Media IP"),
               card("Calling numbers", sources["Calling number"], source="Calling number")],
        filters=[{"key": "risk", "label": "Risk"}, {"key": "source", "label": "Source"}, {"key": "customer", "label": "Customer"}], date_key="day", sort="-day")


# ------------------------------------------------------------------ STIR/SHAKEN
@login_required
def stir_shaken(request):
    week = timezone.localdate() - timedelta(days=6)
    totals = (StirDay.objects.filter(customer__removed=False, day__gte=week).values("customer__name")
              .annotate(a=Sum("level_a"), b=Sum("level_b"), c=Sum("level_c"), none=Sum("unsigned")).order_by("customer__name"))
    rows = []
    for s in totals:
        total = s["a"] + s["b"] + s["c"] + s["none"]
        share = percent(s["a"], total)
        rows.append({
            "name": s["customer__name"], "total": total, "a": s["a"], "b": s["b"], "c": s["c"], "none": s["none"], "share": share,
            "rating": "Low" if share >= 60 else "Medium" if share >= 40 else "High",
            "_detail": [("Customer", s["customer__name"]), ("Calls in 7 days", show(total, "num")), ("Level A: full trust", show(s["a"], "num")),
                        ("Level B: partial trust", show(s["b"], "num")), ("Level C: low trust", show(s["c"], "num")), ("Not signed", show(s["none"], "num"))]})
    calls, ratings = sum(r["total"] for r in rows), Counter(r["rating"] for r in rows)
    return list_page(
        request, "STIR/SHAKEN", "STIR/SHAKEN signs calls so that the caller ID can be trusted. Level A is the strongest. These numbers are from the last 7 days.", rows,
        [col("name", "Customer"), col("total", "Calls", "num"), col("a", "Level A", "num"), col("b", "Level B", "num"), col("c", "Level C", "num"),
         col("none", "Not signed", "num"), col("share", "Level A %", "num"), col("rating", "Risk", "rating")],
        cards=[card("Calls", calls), card("Signed at level A", f"{percent(sum(r['a'] for r in rows), calls)}%", "good"),
               card("Calls not signed", sum(r["none"] for r in rows), "warn"), card("High-risk customers", ratings["High"], "bad", rating="High")],
        filters=[{"key": "rating", "label": "Risk"}], sort="share")
