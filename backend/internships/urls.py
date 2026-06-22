from rest_framework.routers import DefaultRouter
from django.urls import path

from .views import (
    AssignmentFinalEvaluationPdfView,
    AssignmentFinalEvaluationView,
    AssignmentFinalDailyLogMapPdfView,
    AssignmentFinalPackageView,
    AssignmentFollowUpRecordDetailView,
    AssignmentFollowUpRecordListCreateView,
    AssignmentDocumentDetailView,
    AssignmentDocumentListCreateView,
    DirectorAssignmentOverviewView,
    CompanyProfileViewSet,
    CompanyInternshipViewSet,
    InternshipViewSet,
    SuperDirectorInternshipDetailView,
    CandidateApplicationViewSet,
    DirectorDailyLogEntryViewSet,
    DirectorExpectedDayExceptionViewSet,
    DirectorExpectedDayExceptionReviewView,
    DirectorDailySummaryReportViewSet,
    InternshipAssignmentViewSet,
    DailyLogEntryEvidenceView,
    DailyLogEvidenceDeleteView,
    StudentDailyLogEntryViewSet,
    StudentDailyLogMeView,
    StudentExpectedDayExceptionAttachmentUploadView,
    StudentExpectedDayExceptionUpsertView,
    StudentDailySummaryReportMeView,
    StudentDailySummaryReportSubmitView,
    TimesheetEntryViewSet,
    TimesheetOverrideView,
    TutorAssignmentViewSet,
    TutorDailyLogEntryViewSet,
    TutorExpectedDayExceptionReviewView,
    TutorExpectedDayExceptionViewSet,
    CourseYearRequirementViewSet,
    DocumentTemplateViewSet,
)

router = DefaultRouter()
router.register(r"companies", CompanyProfileViewSet, basename="company-profile")
router.register(r"company/internships", CompanyInternshipViewSet, basename="company-internship")
router.register(r"internships", InternshipViewSet, basename="internship")
router.register(r"applications", CandidateApplicationViewSet, basename="candidate-application")
router.register(r"assignments", InternshipAssignmentViewSet, basename="internship-assignment")
router.register(r"director/daily-log-entries", DirectorDailyLogEntryViewSet, basename="director-daily-log-entry")
router.register(r"director/expected-day-exceptions", DirectorExpectedDayExceptionViewSet, basename="director-expected-day-exception")
router.register(r"director/daily-summary-reports", DirectorDailySummaryReportViewSet, basename="director-daily-summary-report")
router.register(r"daily-log-entries", StudentDailyLogEntryViewSet, basename="daily-log-entry")
router.register(r"timesheets", TimesheetEntryViewSet, basename="timesheet-entry")
router.register(r"tutor/assignments", TutorAssignmentViewSet, basename="tutor-assignment")
router.register(r"tutor/daily-log-entries", TutorDailyLogEntryViewSet, basename="tutor-daily-log-entry")
router.register(r"tutor/expected-day-exceptions", TutorExpectedDayExceptionViewSet, basename="tutor-expected-day-exception")
router.register(r"course-requirements", CourseYearRequirementViewSet, basename="course-requirements")
router.register(r"document-templates", DocumentTemplateViewSet, basename="document-templates")

urlpatterns = [
    path(
        "super-director/internships/<str:internship_id>/",
        SuperDirectorInternshipDetailView.as_view(),
        name="super-director-internship-detail",
    ),
    path("daily-logs/me/", StudentDailyLogMeView.as_view(), name="daily-log-me"),
    path(
        "assignments/<str:assignment_id>/documents/",
        AssignmentDocumentListCreateView.as_view(),
        name="assignment-documents-list-create",
    ),
    path(
        "assignments/<str:assignment_id>/follow-up-records/",
        AssignmentFollowUpRecordListCreateView.as_view(),
        name="assignment-follow-up-records-list-create",
    ),
    path(
        "assignments/<str:assignment_id>/final-daily-log-map.pdf",
        AssignmentFinalDailyLogMapPdfView.as_view(),
        name="assignment-final-daily-log-map-pdf",
    ),
    path(
        "assignments/<str:assignment_id>/final-package/",
        AssignmentFinalPackageView.as_view(),
        name="assignment-final-package",
    ),
    path(
        "assignments/<str:assignment_id>/final-evaluation/",
        AssignmentFinalEvaluationView.as_view(),
        name="assignment-final-evaluation",
    ),
    path(
        "assignments/<str:assignment_id>/final-evaluation.pdf",
        AssignmentFinalEvaluationPdfView.as_view(),
        name="assignment-final-evaluation-pdf",
    ),
    path(
        "assignment-documents/<int:pk>/",
        AssignmentDocumentDetailView.as_view(),
        name="assignment-document-detail",
    ),
    path(
        "assignment-follow-up-records/<uuid:pk>/",
        AssignmentFollowUpRecordDetailView.as_view(),
        name="assignment-follow-up-record-detail",
    ),
    path(
        "director/assignments/overview/",
        DirectorAssignmentOverviewView.as_view(),
        name="director-assignment-overview",
    ),
    path(
        "director/assignments/<str:pk>/operational/",
        InternshipAssignmentViewSet.as_view({"get": "operational"}),
        name="director-assignment-operational-detail",
    ),
    path(
        "director/assignments/<str:pk>/final-evaluation/",
        InternshipAssignmentViewSet.as_view({"get": "director_final_evaluation"}),
        name="director-assignment-final-evaluation-detail",
    ),
    path(
        "director/assignments/<str:pk>/final-evaluation/validate/",
        InternshipAssignmentViewSet.as_view({"post": "validate_final_evaluation"}),
        name="director-assignment-final-evaluation-validate",
    ),
    path("student/expected-days/<int:pk>/exception/", StudentExpectedDayExceptionUpsertView.as_view(), name="student-expected-day-exception-upsert"),
    path("student/expected-days/<int:pk>/exception/attachments/", StudentExpectedDayExceptionAttachmentUploadView.as_view(), name="student-expected-day-exception-attachments"),
    path("director/expected-day-exceptions/<uuid:pk>/review/", DirectorExpectedDayExceptionReviewView.as_view(), name="director-expected-day-exception-review"),
    path("tutor/expected-day-exceptions/<uuid:pk>/review/", TutorExpectedDayExceptionReviewView.as_view(), name="tutor-expected-day-exception-review"),
    path("daily-summary-report/me/", StudentDailySummaryReportMeView.as_view(), name="daily-summary-report-me"),
    path("daily-summary-report/me/submit/", StudentDailySummaryReportSubmitView.as_view(), name="daily-summary-report-submit"),
    path("daily-log-entries/<int:pk>/evidences/", DailyLogEntryEvidenceView.as_view(), name="daily-log-entry-evidences"),
    path("daily-log-evidences/<int:pk>/", DailyLogEvidenceDeleteView.as_view(), name="daily-log-evidence-delete"),
    path("super/students/<int:student_id>/daily-summaries/override", TimesheetOverrideView.as_view(), name="timesheet-override"),
]
urlpatterns += router.urls
