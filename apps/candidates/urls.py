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
    path("experience/", views.ExperienceListView.as_view(), name="experience-list"),
    path("experience/<uuid:pk>/", views.ExperienceDetailView.as_view(), name="experience-detail"),
    path("education/", views.EducationListView.as_view(), name="education-list"),
    path("education/<uuid:pk>/", views.EducationDetailView.as_view(), name="education-detail"),
    path("certifications/", views.CertificationListView.as_view(), name="certification-list"),
    path(
        "certifications/<uuid:pk>/",
        views.CertificationDetailView.as_view(),
        name="certification-detail",
    ),
]
