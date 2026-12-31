from django.urls import path

from apps.job_sources import views

app_name = "job_sources"


urlpatterns = [
    path("admin/sources/", views.JobSourceListView.as_view(), name="source-list"),
    path("admin/sources/<uuid:pk>/", views.JobSourceDetailView.as_view(), name="source-detail"),
    path("admin/companies/", views.CompanyAdminListView.as_view(), name="company-admin-list"),
    path(
        "admin/companies/<uuid:pk>/",
        views.CompanyAdminDetailView.as_view(),
        name="company-admin-detail",
    ),
    path(
        "admin/companies/<uuid:pk>/verify/",
        views.CompanyVerifyView.as_view(),
        name="company-verify",
    ),
    path(
        "admin/companies/<uuid:pk>/reject/",
        views.CompanyRejectView.as_view(),
        name="company-reject",
    ),
    path("companies/", views.CompanyListView.as_view(), name="company-list"),
    path("companies/<uuid:pk>/", views.CompanyDetailView.as_view(), name="company-detail"),
]
