from django.urls import path

from . import views

app_name = "core"

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("notifications/", views.notifications, name="notifications"),
    path("reminders/send/", views.send_reminders, name="send_reminders"),
    path("reports/", views.reports, name="reports"),
    path("reports/export/", views.report_export, name="report_export"),
    path("export/companies/", views.export_companies, name="export_companies"),
    path("export/activities/", views.export_activities, name="export_activities"),
    path("import/<str:kind>/", views.import_data, name="import_data"),
    path("import/<str:kind>/template/", views.import_template, name="import_template"),
]
