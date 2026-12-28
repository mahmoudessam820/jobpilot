from django.urls import path

from apps.resumes import views

app_name = "resumes"

urlpatterns = [
    path("", views.ResumeView.as_view(), name="resume-master"),
    path("upload/", views.ResumeUploadView.as_view(), name="resume-upload"),
    path(
        "versions/<uuid:pk>/extract/",
        views.ResumeVersionExtractView.as_view(),
        name="version-extract",
    ),
    path(
        "versions/<uuid:pk>/extractions/",
        views.ResumeVersionExtractionsView.as_view(),
        name="version-extractions",
    ),
    path(
        "extractions/<uuid:pk>/review/",
        views.ExtractionReviewView.as_view(),
        name="extraction-review",
    ),
    path("reviews/<uuid:pk>/approve/", views.ReviewApproveView.as_view(), name="review-approve"),
    path("reviews/<uuid:pk>/reject/", views.ReviewRejectView.as_view(), name="review-reject"),
]
