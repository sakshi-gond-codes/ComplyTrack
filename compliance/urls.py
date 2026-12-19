from django.urls import path

from . import views

app_name = "compliance"

urlpatterns = [
    # Activity types
    path("activity-types/", views.type_list, name="type_list"),
    path("activity-types/add/", views.type_create, name="type_create"),
    path("activity-types/<int:pk>/edit/", views.type_edit, name="type_edit"),
    path("activity-types/<int:pk>/delete/", views.type_delete, name="type_delete"),
    # Activities
    path("activities/", views.activity_list, name="activity_list"),
    path("activities/add/", views.activity_create, name="activity_create"),
    path("activities/<int:pk>/", views.activity_detail, name="activity_detail"),
    path("activities/<int:pk>/edit/", views.activity_edit, name="activity_edit"),
    path("activities/<int:pk>/progress/", views.activity_update_progress, name="activity_progress"),
    path("activities/<int:pk>/notes/", views.activity_add_note, name="activity_add_note"),
    path("activities/<int:pk>/next/", views.activity_create_next, name="activity_create_next"),
    path("activities/<int:pk>/delete/", views.activity_delete, name="activity_delete"),
    # Calendar
    path("calendar/", views.calendar_view, name="calendar"),
    path("deadlines/", views.upcoming_view, name="upcoming"),
    # Documents
    path("documents/", views.document_list, name="document_list"),
    path("documents/upload/", views.document_upload, name="document_upload"),
    path("documents/<int:pk>/download/", views.document_download, name="document_download"),
    path("documents/<int:pk>/delete/", views.document_delete, name="document_delete"),
    # Audit
    path("audit/", views.audit_log, name="audit_log"),
]
