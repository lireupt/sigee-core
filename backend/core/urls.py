"""
URL configuration for core project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/5.2/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.conf import settings
from django.contrib import admin
from django.conf.urls.static import static
from django.urls import path, include
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView, SpectacularRedocView
from core.institution.views import PublicInstitutionConfigView
from users.company_signup import CompanyRegisterView
from users.auth_views import (
    CompanyLoginView,
    DevSchoolLoginView,
    CookieTokenRefreshView,
    LogoutView,
    CompanyMeView,
    CompanyInvitationCreateView,
    CompanyDataLookupView,
    CompanyOnboardingOptionsView,
    CompanyInviteSignupView,
    CompanyPasswordResetRequestView,
    CompanyPasswordResetConfirmView,
)
from users.invite_views import (
    InviteCreateView,
    DirectorInviteCreateView,
    InviteDeleteView,
    InviteResendView,
    InviteRevokeView,
    InviteBulkPreviewView,
    InviteBulkSendView,
    StudentImportPreviewView,
    StudentImportConfirmView,
    StudentImportTemplateView,
    InviteAcceptView,
    InviteValidateView,
)
from users.views import (
    InvitationCreateView,
    InvitationCSVUploadView,
    InvitationResendView,
    InvitationValidateView,
    InvitationSessionStoreView,  # <- aqui!
    CompanyAccessActivationView,
    CompanyInviteAcceptView,
    CompanyProfileValidationView,
    GoogleIdTokenLogin,
    UserProfileView,
    MeView,
    ContextPreferenceView,
    ContextView,
    SchoolYearListView,
    StudentListView,
    StudentDetailView,
    StudentEnrollmentListView,
    StudentEnrollmentRenewalView,
    StudentEnrollmentTransitionView,
    StudentEnrollmentDetailView,
    StudentEnrollmentCurrentView,
    SuperDirectorStudentHistoryListView,
    SuperDirectorStudentHistoryDetailView,
    SuperDirectorStudentHistoryPdfView,
    PlatformAdminListView,
    PlatformAdminSuperDirectorGrantView,
    PlatformAdminSuperDirectorInviteView,
    PlatformAdminSuperDirectorInviteAliasView,
    PlatformAdminSuperDirectorListView,
    PlatformAdminSuperDirectorPromoteAliasView,
    PlatformAdminSchoolYearListCreateView,
    PlatformAdminSchoolYearDetailView,
    PlatformAdminSchoolYearActivateView,
    PlatformAdminSchoolYearCloseView,
    PlatformAdminGrantView,
    PlatformAdminRevokeView,
    UserSearchView,
    DomainEventListView,
    InstitutionProfileView,
    NotificationDeleteReadView,
    NotificationDeleteView,
    NotificationListView,
    NotificationMarkAllReadView,
    NotificationMarkReadView,
    NotificationUnreadCountView,
    CurricularYearOptionsView,
    ClassGroupListCreateView,
    ClassGroupDetailView,
    PlacementPreparationView,
    AnnualClassGroupPrepareConfirmView,
    AnnualClassGroupPreparePreviewView,
    AnnualClassGroupSchoolYearDetailView,
    AnnualClassGroupSchoolYearsView,
    TurmaListCreateView,
    TurmaDetailView,
    TurmaHistoryView,
    DirectorOnboardingInterestView,
    DirectorCoursesMeView,
    DirectorCoursesManageView,
    DirectorLifecycleView,
    DirectorListView,
    SuperDirectorClassGroupDirectorHistoryView,
    SuperDirectorGroupCoursesView,
    SuperDirectorGroupDetailView,
    SuperDirectorGroupDirectorAssignmentActionView,
    SuperDirectorGroupDirectorOptionsView,
    SuperDirectorGroupListCreateView,
    SuperDirectorGroupMembersView,
    SuperDirectorDashboardQueuesView,
    OperationalDashboardView,
)
from .views import welcome_view, health_view


urlpatterns = [
    path("api/status/", welcome_view, name="api-status"),
    path("api/health/", health_view, name="api-health"),

    path('admin/', admin.site.urls),

    path("companies/register/", CompanyRegisterView.as_view(), name="company-register"),  # legacy
    path("api/companies/register/", CompanyRegisterView.as_view(), name="company-register-api"),
    path("api/company/me/", CompanyMeView.as_view(), name="company-me"),
    path("api/company-data/lookup/", CompanyDataLookupView.as_view(), name="company-data-lookup"),
    path("api/company-onboarding/options/", CompanyOnboardingOptionsView.as_view(), name="company-onboarding-options"),
    path("api/invitations/", InvitationCreateView.as_view(), name="invitation-create"),
    path("api/legacy-invitations/", InvitationCreateView.as_view(), name="legacy-invitation-create"),
    path("api/invitations/company/", CompanyInvitationCreateView.as_view(), name="invitation-create-company"),
    path("api/legacy-invitations/company/", CompanyInvitationCreateView.as_view(), name="legacy-invitation-create-company"),
    path("api/invitations/bulk/",InvitationCSVUploadView.as_view(),name="invitation-csv",),
    path("api/invitations/<int:pk>/resend/", InvitationResendView.as_view(), name="invitation-resend"),
    path("api/invitations/<uuid:token>/",InvitationValidateView.as_view(),name="invitation-validate",),
    path("companies/validate/<int:pk>/", CompanyProfileValidationView.as_view(), name="validate-company"),
    path("api/invitations/<uuid:token>/store/", InvitationSessionStoreView.as_view(), name="invitation-session-store"),
    path("api/company-invites/accept/", CompanyInviteAcceptView.as_view(), name="company-invite-accept"),
    path("api/company-access/activate/<str:token>/", CompanyAccessActivationView.as_view(), name="company-access-activate"),
    path("api/companies/invite-signup/", CompanyInviteSignupView.as_view(), name="company-invite-signup"),
    path("api/invites/", InviteCreateView.as_view(), name="invites-create"),
    path("api/invites/director/", DirectorInviteCreateView.as_view(), name="invites-create-director"),
    path("api/invites/<uuid:invite_id>/", InviteDeleteView.as_view(), name="invites-delete"),
    path("api/invites/<uuid:invite_id>/resend/", InviteResendView.as_view(), name="invites-resend"),
    path("api/invites/<uuid:invite_id>/revoke/", InviteRevokeView.as_view(), name="invites-revoke"),
    path("api/invites/bulk/preview", InviteBulkPreviewView.as_view(), name="invites-bulk-preview"),
    path("api/invites/bulk/send", InviteBulkSendView.as_view(), name="invites-bulk-send"),
    path("api/student-imports/preview/", StudentImportPreviewView.as_view(), name="student-imports-preview"),
    path("api/student-imports/confirm/", StudentImportConfirmView.as_view(), name="student-imports-confirm"),
    path("api/student-imports/template/", StudentImportTemplateView.as_view(), name="student-imports-template"),
    path("api/invites/accept/", InviteAcceptView.as_view(), name="invites-accept"),
    path("api/invites/validate/<str:token>/", InviteValidateView.as_view(), name="invites-validate"),

    path("api/auth/company/login/", CompanyLoginView.as_view(), name="company-login"),
    path("api/auth/business/login/", CompanyLoginView.as_view(), name="business-login"),
    path("api/auth/school/login/", DevSchoolLoginView.as_view(), name="school-login"),
    path("api/auth/refresh/", CookieTokenRefreshView.as_view(), name="cookie-refresh"),
    path("api/auth/logout/", LogoutView.as_view(), name="logout"),
    path(
        "api/auth/company/password/reset/",
        CompanyPasswordResetRequestView.as_view(),
        name="company-password-reset",
    ),
    path(
        "api/auth/company/password/reset/confirm/",
        CompanyPasswordResetConfirmView.as_view(),
        name="company-password-reset-confirm",
    ),
    path(
        "api/auth/business/password/reset/",
        CompanyPasswordResetRequestView.as_view(),
        name="business-password-reset",
    ),
    path(
        "api/auth/business/password/reset/confirm/",
        CompanyPasswordResetConfirmView.as_view(),
        name="business-password-reset-confirm",
    ),
    path(
        "auth/company/password/reset/",
        CompanyPasswordResetRequestView.as_view(),
        name="company-password-reset-legacy",
    ),
    path(
        "auth/company/password/reset/confirm/",
        CompanyPasswordResetConfirmView.as_view(),
        name="company-password-reset-confirm-legacy",
    ),

    path("dj-rest-auth/google/", GoogleIdTokenLogin.as_view(), name="google_login_api"),
    
    path("api/me/", MeView.as_view(), name="me"),
    path("api/me/context-preference/", ContextPreferenceView.as_view(), name="me-context-preference"),
    path("api/context/", ContextView.as_view(), name="context"),
    path("api/school-years/", SchoolYearListView.as_view(), name="school-years-list"),
    path("api/user-profile/", UserProfileView.as_view(), name="user-profile"),
    path("api/students/", StudentListView.as_view(), name="students-list"),
    path("api/students/<int:student_id>/", StudentDetailView.as_view(), name="students-detail"),
    path("api/enrollments/", StudentEnrollmentListView.as_view(), name="enrollments-list"),
    path("api/enrollments/renew/", StudentEnrollmentRenewalView.as_view(), name="enrollments-renew"),
    path("api/enrollments/transitions/", StudentEnrollmentTransitionView.as_view(), name="enrollments-transitions"),
    path("api/enrollments/<int:enrollment_id>/", StudentEnrollmentDetailView.as_view(), name="enrollments-detail"),
    path("api/enrollments/current/", StudentEnrollmentCurrentView.as_view(), name="enrollments-current"),
    path("api/super-director/student-history/", SuperDirectorStudentHistoryListView.as_view(), name="super-director-student-history"),
    path(
        "api/super-director/student-history/<int:student_profile_id>/",
        SuperDirectorStudentHistoryDetailView.as_view(),
        name="super-director-student-history-detail",
    ),
    path(
        "api/super-director/student-history/<int:student_profile_id>/pdf/",
        SuperDirectorStudentHistoryPdfView.as_view(),
        name="super-director-student-history-pdf",
    ),
    path(
        "api/super-director/students/<int:student_profile_id>/academic-history.pdf",
        SuperDirectorStudentHistoryPdfView.as_view(),
        name="super-director-student-academic-history-pdf",
    ),
    path("api/admins/", PlatformAdminListView.as_view(), name="platform-admins-list"),
    path("api/administrator/super-directors/", PlatformAdminSuperDirectorListView.as_view(), name="platform-super-directors-list"),
    path(
        "api/administrator/super-directors/grant/",
        PlatformAdminSuperDirectorGrantView.as_view(),
        name="platform-super-directors-grant",
    ),
    path(
        "api/administrator/promote/super-director/",
        PlatformAdminSuperDirectorPromoteAliasView.as_view(),
        name="platform-super-directors-promote-alias",
    ),
    path(
        "api/administrator/super-directors/invite/",
        PlatformAdminSuperDirectorInviteView.as_view(),
        name="platform-super-directors-invite",
    ),
    path(
        "api/administrator/invites/super-director/",
        PlatformAdminSuperDirectorInviteAliasView.as_view(),
        name="platform-super-directors-invite-alias",
    ),
    path("api/administrator/school-years/", PlatformAdminSchoolYearListCreateView.as_view(), name="platform-admin-school-years"),
    path(
        "api/administrator/school-years/<int:school_year_id>/",
        PlatformAdminSchoolYearDetailView.as_view(),
        name="platform-admin-school-year-detail",
    ),
    path(
        "api/administrator/school-years/<int:school_year_id>/activate/",
        PlatformAdminSchoolYearActivateView.as_view(),
        name="platform-admin-school-year-activate",
    ),
    path(
        "api/administrator/school-years/<int:school_year_id>/close/",
        PlatformAdminSchoolYearCloseView.as_view(),
        name="platform-admin-school-year-close",
    ),
    path("api/admins/grant/", PlatformAdminGrantView.as_view(), name="platform-admins-grant"),
    path("api/admins/revoke/", PlatformAdminRevokeView.as_view(), name="platform-admins-revoke"),
    path("api/users/search/", UserSearchView.as_view(), name="users-search"),
    path("api/domain-events/", DomainEventListView.as_view(), name="domain-events-list"),
    path(
        "api/institution-config/public/",
        PublicInstitutionConfigView.as_view(),
        name="institution-config-public",
    ),
    path("api/institution-profile/", InstitutionProfileView.as_view(), name="institution-profile"),
    path("api/notifications/", NotificationListView.as_view(), name="notifications-list"),
    path("api/notifications/unread-count/", NotificationUnreadCountView.as_view(), name="notifications-unread-count"),
    path("api/notifications/mark-all-read/", NotificationMarkAllReadView.as_view(), name="notifications-mark-all-read"),
    path("api/notifications/delete-read/", NotificationDeleteReadView.as_view(), name="notifications-delete-read"),
    path("api/notifications/<int:notification_id>/mark-read/", NotificationMarkReadView.as_view(), name="notifications-mark-read"),
    path("api/notifications/<int:notification_id>/", NotificationDeleteView.as_view(), name="notifications-delete"),
    path("api/curricular-years/", CurricularYearOptionsView.as_view(), name="curricular-years"),
    path("api/class-groups/", ClassGroupListCreateView.as_view(), name="class-groups"),
    path("api/class-groups/<int:class_group_id>/", ClassGroupDetailView.as_view(), name="class-groups-detail"),
    path("api/super-director/turmas/", TurmaListCreateView.as_view(), name="super-director-turmas"),
    path("api/super-director/turmas/<int:turma_id>/", TurmaDetailView.as_view(), name="super-director-turma-detail"),
    path("api/super-director/turmas/<int:turma_id>/history/", TurmaHistoryView.as_view(), name="super-director-turma-history"),
    path("api/super-director/placement-preparation/", PlacementPreparationView.as_view(), name="super-director-placement-preparation"),
    path(
        "api/super-director/annual-class-groups/school-years/",
        AnnualClassGroupSchoolYearsView.as_view(),
        name="super-director-annual-class-group-school-years",
    ),
    path(
        "api/super-director/annual-class-groups/school-years/<int:school_year_id>/",
        AnnualClassGroupSchoolYearDetailView.as_view(),
        name="super-director-annual-class-group-school-year-detail",
    ),
    path(
        "api/super-director/annual-class-groups/prepare-next-year/preview/",
        AnnualClassGroupPreparePreviewView.as_view(),
        name="super-director-annual-class-group-prepare-preview",
    ),
    path(
        "api/super-director/annual-class-groups/prepare-next-year/confirm/",
        AnnualClassGroupPrepareConfirmView.as_view(),
        name="super-director-annual-class-group-prepare-confirm",
    ),
    path(
        "api/super-director/class-groups/<int:class_group_id>/director-history/",
        SuperDirectorClassGroupDirectorHistoryView.as_view(),
        name="super-director-class-group-director-history",
    ),
    path("api/director/onboarding-interest/", DirectorOnboardingInterestView.as_view(), name="director-onboarding-interest"),
    path("api/director-courses/me/", DirectorCoursesMeView.as_view(), name="director-courses-me"),
    path("api/directors/", DirectorListView.as_view(), name="directors-list"),
    path("api/directors/<int:director_id>/courses/", DirectorCoursesManageView.as_view(), name="director-courses-manage"),
    path("api/super-director/directors/<int:director_id>/<str:action>/", DirectorLifecycleView.as_view(), name="super-director-director-lifecycle"),
    path("api/super-director/groups/", SuperDirectorGroupListCreateView.as_view(), name="super-director-groups"),
    path(
        "api/super-director/groups/director-options/",
        SuperDirectorGroupDirectorOptionsView.as_view(),
        name="super-director-group-director-options",
    ),
    path(
        "api/super-director/groups/<int:group_id>/",
        SuperDirectorGroupDetailView.as_view(),
        name="super-director-group-detail",
    ),
    path(
        "api/super-director/groups/<int:group_id>/members/",
        SuperDirectorGroupMembersView.as_view(),
        name="super-director-group-members",
    ),
    path(
        "api/super-director/groups/<int:group_id>/courses/",
        SuperDirectorGroupCoursesView.as_view(),
        name="super-director-group-courses",
    ),
    path(
        "api/super-director/groups/<int:group_id>/replace-director/",
        SuperDirectorGroupDirectorAssignmentActionView.as_view(),
        name="super-director-group-replace-director",
    ),
    path("api/super-director/dashboard/queues/", SuperDirectorDashboardQueuesView.as_view(), name="super-director-dashboard-queues"),
    path("api/dashboard/operations/", OperationalDashboardView.as_view(), name="operational-dashboard"),

    path("api/", include("users.urls")),
    path("api/", include("internships.urls")),
    path("api/", include("consents.urls")),

    # Allauth default routes (para /accounts/google/login/ e fluxos sociais)
    path("accounts/", include("allauth.urls")),
    
    # Auth routes
    path(
        "dj-rest-auth/",
        include([
            path("", include("dj_rest_auth.urls")),
            path("registration/", include("dj_rest_auth.registration.urls")),
            path("", include("allauth.socialaccount.urls")),
        ]),
    ),

    # Docs
    path('api/schema/', SpectacularAPIView.as_view(), name='schema'),
    path('api/docs/', SpectacularSwaggerView.as_view(url_name='schema'), name='swagger-ui'),
    path('api/redoc/', SpectacularRedocView.as_view(url_name='schema'), name='redoc'),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
