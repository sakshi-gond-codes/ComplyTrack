from django.core.management.base import BaseCommand

from compliance.services import refresh_all_reminder_statuses, send_due_reminders


class Command(BaseCommand):
    help = "Email reminders for activities inside their reminder window or overdue (console backend in demo)."

    def handle(self, *args, **options):
        refresh_all_reminder_statuses()
        count = send_due_reminders()
        self.stdout.write(self.style.SUCCESS(f"{count} reminder(s) sent."))
