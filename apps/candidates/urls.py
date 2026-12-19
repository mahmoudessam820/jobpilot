from django.urls import path

from apps.candidates import views

app_name = "candidates"

urlpatterns = [
    path("profile", views.ProfileView.as_view(), name="profile"),
    path("skills/catalog/", views.SkillCatalogView.as_view(), name="skill-catalog"),
    path("skills", views.CandidateSkillListView.as_view(), name="candidate-skill-list"),
    path(
        "skills/<uuid:pk>", views.CandidateSkillDetailView.as_view(), name="candidate-skill-detail"
    ),
    path("preferences/", views.PreferencesView.as_view(), name="preferences"),
]
