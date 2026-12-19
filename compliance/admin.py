from django.contrib import admin

from .models import ActivityNote, ActivityType, AuditLog, ComplianceActivity, Document


@admin.register(ActivityType)
class ActivityTypeAdmin(admin.ModelAdmin):
    list_display = ("name", "category", "default_frequency", "default_reminder_days", "is_active")
    list_filter = ("category", "is_active")


class NoteInline(admin.TabularInline):
    model = ActivityNote
    extra = 0


@admin.register(ComplianceActivity)
class ComplianceActivityAdmin(admin.ModelAdmin):
    list_display = ("activity_type", "company", "assigned_to", "due_date", "priority", "status")
    list_filter = ("status", "priority", "activity_type__category")
    search_fields = ("company__name", "activity_type__name")
    date_hierarchy = "due_date"
    inlines = [NoteInline]


@admin.register(Document)
class DocumentAdmin(admin.ModelAdmin):
    list_display = ("name", "document_type", "company", "expiry_date", "uploaded_by", "uploaded_at")
    list_filter = ("document_type",)


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    list_display = ("created_at", "action", "object_repr", "actor")
    list_filter = ("action",)
    readonly_fields = [f.name for f in AuditLog._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
