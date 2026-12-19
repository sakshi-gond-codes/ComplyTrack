from django.contrib import admin
from django.contrib.auth import views as auth
from django.urls import include, path

admin.site.site_header = "ComplyTrack administration"

urlpatterns = [
    path("admin/", admin.site.urls),
    path("login/", auth.LoginView.as_view(redirect_authenticated_user=True), name="login"),
    path("logout/", auth.LogoutView.as_view(), name="logout"),
    path("", include("portal.urls")),
]
