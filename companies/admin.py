from django.contrib import admin

from .models import Company


@admin.register(Company)
class CompanyAdmin(admin.ModelAdmin):
    list_display = ("name", "registration_number", "industry", "country", "status", "assigned_analyst")
    list_filter = ("status", "industry", "country")
    search_fields = ("name", "registration_number", "contact_person", "email")
