"""
python manage.py seed_demo            create demo users + data (safe to re-run)
python manage.py seed_demo --reset    delete ONLY demo companies/activities/documents, then re-create
python manage.py seed_demo --users-only

Running without --reset never deletes or changes existing data:
existing users keep their passwords, and demo data is only added once.
"""

from datetime import datetime, time, timedelta

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from accounts.models import User
from companies.models import Company
from compliance.models import (
    ActivityNote,
    ActivityType,
    AuditLog,
    ComplianceActivity,
    Document,
    today,
)
from compliance.services import (
    add_note,
    create_activity,
    create_next_occurrence,
    log_action,
    refresh_all_reminder_statuses,
)
from core import demo_data


class Command(BaseCommand):
    help = "Load fictional demo users, companies, activity types, activities and documents."

    def add_arguments(self, parser):
        parser.add_argument("--reset", action="store_true",
                            help="Delete demo companies (and their activities/documents) and seed again.")
        parser.add_argument("--users-only", action="store_true", help="Only create demo users.")
        parser.add_argument("--no-samples", action="store_true", help="Do not (re)write sample_data files.")

    def handle(self, *args, **options):
        users = self.create_users()
        if options["users_only"]:
            return
        types = self.create_activity_types()

        if not options["no_samples"]:
            demo_data.write_sample_files(settings.BASE_DIR / "sample_data", today())

        if options["reset"]:
            self.reset_demo_data()

        if Company.objects.filter(is_demo=True).exists():
            self.stdout.write(self.style.WARNING(
                "Demo companies already exist - nothing changed. Use 'seed_demo --reset' to rebuild demo data."
            ))
        else:
            with transaction.atomic():
                self.create_demo_records(users, types)
        self.print_summary()

    # ------------------------------------------------------------------

    def create_users(self):
        users = {}
        for username, first, last, role, title in demo_data.USERS:
            user, created = User.objects.get_or_create(
                username=username,
                defaults={
                    "first_name": first, "last_name": last, "role": role, "job_title": title,
                    "email": f"{username}@complytrack.example", "phone": "+91 00000 0000" + str(len(users)),
                },
            )
            if created:
                user.set_password(demo_data.DEMO_PASSWORDS[role])
                user.is_staff = role == "admin"
                user.is_superuser = role == "admin"
                user.save()
                self.stdout.write(self.style.SUCCESS(f"Created user {username} ({user.get_role_display()})"))
            else:
                self.stdout.write(f"User {username} already exists - password not changed.")
            users[username] = user
        return users

    def create_activity_types(self):
        types = {}
        for name, category, frequency, custom, reminder, docs, description in demo_data.ACTIVITY_TYPES:
            activity_type, _ = ActivityType.objects.get_or_create(
                name=name,
                defaults={
                    "category": category, "default_frequency": frequency, "custom_frequency_days": custom,
                    "default_reminder_days": reminder, "required_document_types": docs,
                    "description": description, "is_active": True,
                },
            )
            types[name] = activity_type
        return types

    def reset_demo_data(self):
        demo_companies = Company.objects.filter(is_demo=True)
        AuditLog.objects.filter(company__in=demo_companies).delete()
        AuditLog.objects.filter(activity__company__in=demo_companies).delete()
        for document in Document.objects.filter(company__in=demo_companies):
            document.file.delete(save=False)
        count = demo_companies.count()
        demo_companies.delete()
        self.stdout.write(self.style.WARNING(f"Removed {count} demo companies and their activities/documents."))

    def create_demo_records(self, users, types):
        t = today()
        admin = users["admin"]
        tz = timezone.get_current_timezone()

        def at(day, hour=10):
            return timezone.make_aware(datetime.combine(day, time(hour, 15)), tz)

        companies = []
        for index, (name, reg, industry, country, state, contact, analyst, status) in enumerate(demo_data.COMPANIES):
            slug = name.split()[0].lower()
            company = Company.objects.create(
                name=name, registration_number=reg, industry=industry, country=country, state=state,
                contact_person=contact, email=f"compliance@{slug}.example",
                phone=f"+00 555 01{index:02d}", status=status,
                assigned_analyst=users.get(analyst) if analyst else None,
                created_by=admin, is_demo=True,
            )
            log_action("created", admin, company=company, message=f"Company created (registration no. {reg}).")
            companies.append(company)

        activities = []
        for index, (c_idx, type_name, due_offset, kind, priority, status, extra) in enumerate(demo_data.ACTIVITIES):
            company = companies[c_idx]
            activity_type = types[type_name]
            due = t + timedelta(days=due_offset)
            duration = {"monthly": 20, "quarterly": 30}.get(activity_type.default_frequency, 45)
            start = due - timedelta(days=duration)
            assignee = company.assigned_analyst or users["analyst2"]
            activity = ComplianceActivity(
                company=company, activity_type=activity_type, assigned_to=assignee,
                start_date=start, due_date=due, priority=priority, status=status,
                frequency=activity_type.default_frequency,
                custom_frequency_days=activity_type.custom_frequency_days,
                reminder_days=activity_type.default_reminder_days,
            )
            if kind == "completed":
                activity.completion_date = min(due - timedelta(days=extra), t)
            create_activity(activity, admin)
            ComplianceActivity.objects.filter(pk=activity.pk).update(created_at=at(start))
            AuditLog.objects.filter(activity=activity).update(created_at=at(start))

            if kind == "completed":
                log_action("completed", assignee, activity,
                           message=f"Status changed to {activity.get_status_display()}.",
                           changes={"Status": ["In Progress", activity.get_status_display()]})
                AuditLog.objects.filter(activity=activity, action="completed").update(
                    created_at=at(activity.completion_date, 16))
            elif status != "not_started":
                log_action("status_changed", assignee, activity,
                           message=f"Status changed from Not Started to {activity.get_status_display()}.")
            activities.append(activity)

        # Dated notes
        for index, texts in demo_data.NOTES.items():
            activity = activities[index]
            for days_ago, text in zip((4, 1), texts):
                note = add_note(activity, activity.assigned_to, text)
                stamp = at(t - timedelta(days=days_ago), 11)
                ActivityNote.objects.filter(pk=note.pk).update(created_at=stamp)
                AuditLog.objects.filter(activity=activity, action="note_added", message=text[:500]).update(created_at=stamp)

        # Supporting documents (fictional files)
        for a_idx, c_idx, filename, doc_type, title, expiry in demo_data.DOCUMENTS:
            company = companies[c_idx]
            activity = activities[a_idx] if a_idx is not None else None
            data = demo_data.sample_file_bytes(filename, title)
            document = Document(
                name=title, document_type=doc_type, company=company, activity=activity,
                expiry_date=(t + timedelta(days=expiry)) if expiry is not None else None,
                original_filename=filename, file_size=len(data),
                uploaded_by=(activity.assigned_to if activity else company.assigned_analyst) or admin,
            )
            document.file.save(filename, ContentFile(data), save=True)
            log_action("document_uploaded", document.uploaded_by, activity=activity, company=company,
                       obj=document, message=f"Uploaded '{title}'.")

        # Recurring: create next occurrences for a few completed activities
        for index in (23, 25, 30):
            create_next_occurrence(activities[index], users[activities[index].assigned_to.username])

        refresh_all_reminder_statuses()
        # Pretend reminders were already emailed for two overdue items
        for index in (1, 3):
            ComplianceActivity.objects.filter(pk=activities[index].pk).update(
                reminder_status="sent", reminder_sent_at=at(t - timedelta(days=2), 9))

    def print_summary(self):
        t = today()
        qs = ComplianceActivity.objects.all()
        self.stdout.write(self.style.SUCCESS(
            f"\nDemo data ready: {Company.objects.count()} companies, {ActivityType.objects.count()} activity types, "
            f"{qs.count()} activities ({qs.overdue().count()} overdue, {qs.due_today().count()} due today, "
            f"{qs.upcoming().count()} due in 7 days, {qs.closed().count()} completed), "
            f"{Document.objects.count()} documents. Dates are relative to {t:%d %b %Y}."
        ))
        self.stdout.write("\nLogin with:")
        self.stdout.write("  admin    / Admin@12345    (Admin)")
        self.stdout.write("  analyst1 / Analyst@12345  (Compliance Analyst; also analyst2, analyst3)")
        self.stdout.write("  viewer   / Viewer@12345   (Viewer - read-only)")
