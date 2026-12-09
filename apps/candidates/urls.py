from django.urls import path

from apps.candidates import views

app_name = "candidates"

urlpatterns = [
    path("profile", views.ProfileView.as_view(), name="profile"),
]
