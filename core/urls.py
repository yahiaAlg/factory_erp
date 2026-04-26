"""core/urls.py"""

from django.urls import path
from django.contrib.auth.views import PasswordResetView, PasswordResetDoneView
from . import views

app_name = "core"

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("login/", views.login_view, name="login"),
    path("logout/", views.logout_view, name="logout"),
    path("company/", views.company_info_edit, name="company_info"),
    path("settings/", views.settings_edit, name="settings"),
    path("users/", views.user_list, name="user_list"),
    path("users/create/", views.user_create, name="user_create"),
    path("users/<int:pk>/edit/", views.user_edit, name="user_edit"),
    path("users/<int:pk>/delete/", views.user_delete, name="user_delete"),
    path("users/<int:pk>/toggle/", views.user_toggle_active, name="user_toggle"),
]
