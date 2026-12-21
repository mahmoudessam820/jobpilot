from django.urls import path

from apps.resumes import views

app_name = "resumes"

urlpatterns = [
    path("", views.ResumeView.as_view(), name="resume-master"),
    path("upload/", views.ResumeUploadView.as_view(), name="resume-upload"),
]
