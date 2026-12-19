from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import User


@admin.register(User)
class ComplyTrackUserAdmin(UserAdmin):
    list_display = ("username", "get_full_name", "email", "role", "is_active", "is_superuser")
    list_filter = ("role", "is_active", "is_superuser")
    fieldsets = UserAdmin.fieldsets + (("ComplyTrack", {"fields": ("role", "job_title", "phone")}),)
    add_fieldsets = UserAdmin.add_fieldsets + (("ComplyTrack", {"fields": ("role",)}),)
