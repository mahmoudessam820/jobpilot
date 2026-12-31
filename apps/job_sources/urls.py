from django.urls import path

from apps.job_sources import views

app_name = "job_sources"

urlpatterns = [
    path("sources/", views.JobSourceListView.as_view(), name="source-list"),
    path("sources/<uuid:pk>/", views.JobSourceDetailView.as_view(), name="source-detail"),
]
