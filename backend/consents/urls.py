from django.urls import path

from .views import (
    ConsentAcceptView,
    ConsentPendingView,
    ProfileConsentsView,
    StudentResearchConsentView,
)

urlpatterns = [
    path("consents/pending/", ConsentPendingView.as_view(), name="consents-pending"),
    path("consents/<int:pk>/accept/", ConsentAcceptView.as_view(), name="consents-accept"),
    path("profile/consents/", ProfileConsentsView.as_view(), name="profile-consents"),
    path(
        "students/<int:student_id>/research-consent/",
        StudentResearchConsentView.as_view(),
        name="student-research-consent",
    ),
]
