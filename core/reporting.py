"""Aggregations used by the dashboard, notifications and reports pages."""

from datetime import date, timedelta

from django.conf import settings
from django.db.models import Count, F, Q

from accounts.models import User
from accounts.permissions import visible_activities, visible_companies, visible_documents
from compliance.models import ActivityType, ComplianceActivity, add_months, today

OPEN_EXCLUDE = ["completed", "approved", "expired"]


def month_starts(count, end=None):
    """First day of the last `count` months, oldest first."""
    end = end or today()
    first = date(end.year, end.month, 1)
    return [add_months(first, -i) for i in range(count - 1, -1, -1)]


def notification_summary(user):
    activities = visible_activities(user)
    if user.is_analyst_role:
        # Analysts are notified about their own work only.
        activities = ComplianceActivity.objects.filter(
            Q(assigned_to=user) | Q(assigned_to__isnull=True, company__assigned_analyst=user)
        )
    documents = visible_documents(user)
    summary = {
        "due_today": activities.due_today().count(),
        "due_week": activities.upcoming().count(),
        "overdue": activities.overdue().count(),
        "expiring_documents": documents.expiring_soon().count(),
    }
    summary["total"] = sum(summary.values())
    return summary


def dashboard_data(user):
    t = today()
    activities = visible_activities(user)
    companies = visible_companies(user)
    documents = visible_documents(user)
    month_start = date(t.year, t.month, 1)

    cards = {
        "companies": companies.count(),
        "active_activities": activities.open().count(),
        "due_today": activities.due_today().count(),
        "due_week": activities.upcoming().count(),
        "overdue": activities.overdue().count(),
        "completed_month": activities.completed_between(month_start, t).count(),
        "expiring": documents.expiring_soon().count()
        + activities.expired().filter(activity_type__category__in=["registration", "licensing"]).count(),
    }

    status_labels = dict(ComplianceActivity.STATUS_CHOICES)
    by_status = {row["status"]: row["n"] for row in activities.values("status").annotate(n=Count("id"))}
    status_chart = {
        "labels": [status_labels[s] for s, _ in ComplianceActivity.STATUS_CHOICES],
        "values": [by_status.get(s, 0) for s, _ in ComplianceActivity.STATUS_CHOICES],
    }

    category_labels = dict(ActivityType.CATEGORY_CHOICES)
    by_category = (activities.values("activity_type__category").annotate(n=Count("id"))
                   .order_by("-n"))
    category_chart = {
        "labels": [category_labels.get(r["activity_type__category"], r["activity_type__category"])
                   for r in by_category],
        "values": [r["n"] for r in by_category],
    }

    starts = month_starts(6, t)
    trend = {"labels": [], "completed": [], "due": []}
    for start in starts:
        end = add_months(start, 1) - timedelta(days=1)
        trend["labels"].append(start.strftime("%b %Y"))
        trend["completed"].append(activities.completed_between(start, end).count())
        trend["due"].append(activities.filter(due_date__gte=start, due_date__lte=end).count())

    analysts = User.objects.filter(role="analyst", is_active=True)
    if user.is_analyst_role:
        analysts = analysts.filter(pk=user.pk)
    analyst_chart = {"labels": [], "open": [], "overdue": [], "completed": []}
    for analyst in analysts:
        mine = activities.filter(assigned_to=analyst)
        overdue = mine.overdue().count()
        analyst_chart["labels"].append(str(analyst))
        analyst_chart["overdue"].append(overdue)
        analyst_chart["open"].append(mine.open().count() - overdue)
        analyst_chart["completed"].append(mine.closed().count())

    urgent = list(
        activities.open().filter(due_date__lte=t + timedelta(days=settings.UPCOMING_DAYS))
        .select_related("company", "activity_type", "assigned_to").order_by("due_date")[:8]
    )
    expiring_documents = documents.expiring_soon().select_related("company").order_by("expiry_date")[:5]

    return {
        "cards": cards,
        "status_chart": status_chart,
        "category_chart": category_chart,
        "trend_chart": trend,
        "analyst_chart": analyst_chart,
        "urgent": urgent,
        "expiring_documents": expiring_documents,
    }


def report_data(user, date_from, date_to):
    """All report tables for activities DUE within [date_from, date_to]."""
    t = today()
    base = visible_activities(user).select_related("company", "activity_type", "assigned_to")
    in_range = base.filter(due_date__gte=date_from, due_date__lte=date_to)

    total = in_range.count()
    closed = in_range.closed()
    closed_count = closed.count()
    on_time = closed.filter(completion_date__lte=F("due_date")).count()
    summary = {
        "total": total,
        "completed": closed_count,
        "completion_rate": round(closed_count * 100 / total, 1) if total else 0,
        "on_time_rate": round(on_time * 100 / closed_count, 1) if closed_count else 0,
        "overdue_now": base.overdue().count(),
        "expired": in_range.expired().count(),
        "upcoming_30": base.upcoming(days=30).count(),
    }

    analysts = []
    analyst_users = User.objects.filter(role__in=["analyst"], is_active=True)
    if user.is_analyst_role:
        analyst_users = analyst_users.filter(pk=user.pk)
    for analyst in analyst_users:
        mine = in_range.filter(assigned_to=analyst)
        assigned = mine.count()
        done = mine.closed()
        done_count = done.count()
        analysts.append({
            "name": str(analyst),
            "assigned": assigned,
            "completed": done_count,
            "on_time": done.filter(completion_date__lte=F("due_date")).count(),
            "overdue_now": base.filter(assigned_to=analyst).overdue().count(),
            "completion_rate": round(done_count * 100 / assigned, 1) if assigned else 0,
        })

    companies = []
    for company in visible_companies(user).order_by("name"):
        mine = in_range.filter(company=company)
        count = mine.count()
        if not count:
            continue
        companies.append({
            "name": company.name,
            "registration_number": company.registration_number,
            "total": count,
            "open": mine.open().count(),
            "overdue": mine.overdue().count(),
            "completed": mine.closed().count(),
        })
    companies.sort(key=lambda row: (-row["overdue"], -row["total"]))

    category_labels = dict(ActivityType.CATEGORY_CHOICES)
    categories = []
    for row in in_range.values("activity_type__category").annotate(
        total=Count("id"),
        completed=Count("id", filter=Q(status__in=ComplianceActivity.CLOSED_STATUSES)),
    ).order_by("-total"):
        categories.append({
            "name": category_labels.get(row["activity_type__category"], row["activity_type__category"]),
            "total": row["total"], "completed": row["completed"],
        })

    trend = {"labels": [], "completed": [], "due": []}
    for start in month_starts(12, t):
        end = add_months(start, 1) - timedelta(days=1)
        trend["labels"].append(start.strftime("%b %Y"))
        trend["completed"].append(base.completed_between(start, end).count())
        trend["due"].append(base.filter(due_date__gte=start, due_date__lte=end).count())

    upcoming = list(base.upcoming(days=30).order_by("due_date")[:25])
    overdue = list(base.overdue().order_by("due_date")[:25])

    return {
        "summary": summary, "analysts": analysts, "companies": companies,
        "categories": categories, "trend": trend, "upcoming": upcoming, "overdue": overdue,
    }
