from django.urls import path
from rest_framework.routers import DefaultRouter

from users.company_management import (
    CompanyLocationViewSet,
    CompanySettingsViewSet,
    CompanyTutorInviteAcceptView,
    CompanyTutorInviteViewSet,
    CompanyTutorViewSet,
    DirectorCompanyTutorInviteViewSet,
)
from users.views import CourseViewSet

router = DefaultRouter()
router.register(r"courses", CourseViewSet, basename="course")
router.register(
    r"company/locations", CompanyLocationViewSet, basename="company-location"
)
router.register(r"company/tutors", CompanyTutorViewSet, basename="company-tutor")
router.register(
    r"company/tutor-invites",
    CompanyTutorInviteViewSet,
    basename="company-tutor-invite",
)
router.register(
    r"company/settings", CompanySettingsViewSet, basename="company-settings"
)
router.register(
    r"director/company-tutor-invites",
    DirectorCompanyTutorInviteViewSet,
    basename="director-company-tutor-invite",
)

urlpatterns = [
    path(
        "tutor-invites/accept/",
        CompanyTutorInviteAcceptView.as_view(),
        name="tutor-invite-accept",
    ),
]
urlpatterns += router.urls
