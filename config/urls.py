from django.contrib import admin
from django.urls import include, path

from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

from debug_toolbar.toolbar import debug_toolbar_urls

from shared.utils.health import health


urlpatterns = [
    # Health check
    path("health/", health, name="health"),
    # Admin
    path("admin/", admin.site.urls),
    # Job sources
    path("api/", include("apps.job_sources.urls")),
    # API Documentation
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="swagger-ui"),
    # Authentication
    path("api/auth/", include("apps.accounts.urls")),
    # Candidates
    path("api/candidates/", include("apps.candidates.urls", namespace="candidates")),
    # Resumes
    path("api/resumes/", include("apps.resumes.urls")),
] + debug_toolbar_urls()
