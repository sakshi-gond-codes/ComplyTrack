from django.contrib import admin

from . import models


@admin.register(models.Customer)
class CustomerAdmin(admin.ModelAdmin):
    list_display = ("name", "region", "frn", "usa_revenue", "removed")
    list_filter = ("region", "removed")
    search_fields = ("name", "frn")


@admin.register(models.RegistryRecord)
class RegistryAdmin(admin.ModelAdmin):
    """Change a dummy register here, then run a check to see the customer's status change."""
    list_display = ("company_name", "kind", "status", "reference", "filed_on")
    list_filter = ("kind", "status")
    search_fields = ("company_name", "frn", "reference")


for model in (models.FusfForm, models.Document, models.Traceback, models.HoneypotCall, models.BadAni, models.MediaIpReport,
              models.CustomerTicket, models.VendorTicket):
    admin.site.register(model)
