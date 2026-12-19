from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import include, path

admin.site.site_header = "ComplyTrack Administration"
admin.site.site_title = "ComplyTrack Admin"
admin.site.index_title = "Data administration"

urlpatterns = [
    path("admin/", admin.site.urls),
    path("accounts/login/", auth_views.LoginView.as_view(redirect_authenticated_user=True), name="login"),
    path("accounts/logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("accounts/", include("accounts.urls")),
    path("companies/", include("companies.urls")),
    path("", include("compliance.urls")),
    path("", include("core.urls")),
]

# Uploaded documents are never served publicly; downloads go through a
# login-protected view that checks the user's role.

handler403 = "core.views.error_403"
handler404 = "core.views.error_404"
handler500 = "core.views.error_500"
