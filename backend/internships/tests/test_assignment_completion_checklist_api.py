from datetime import date, timedelta
from decimal import Decimal

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from internships.models import (
    AssignmentDocument,
    DocumentTemplate,
    Internship,
    InternshipAssignment,
    InternshipDailyLogEntry,
    InternshipExpectedDayException,
    InternshipFinalEvaluation,
)
from internships.services.expected_day_reconciliation import reconcile_expected_days_for_assignment
from internships.utils.schedule import replace_internship_schedule_days
from tests.helpers.director_scope import (
    assign_director_to_course,
    assign_super_director_to_course,
    ensure_class_group,
)
from users.models import (
    CompanyProfile,
    Course,
    OperationalGroup,
    OperationalGroupCourse,
    OperationalGroupMembership,
    Notification,
    SchoolYear,
    StudentEnrollment,
    StudentProfile,
    User,
)


def _mk_file(name="document.pdf"):
    return SimpleUploadedFile(name, b"%PDF-1.4\n% valid pdf", content_type="application/pdf")


def _evaluation_payload(**overrides):
    payload = {
        "tutor_name": "Tutor Empresa",
        "tutor_phone": "912345678",
        "orientador_name": "Prof. Orientador",
        "attendance_punctuality": 12,
        "interpersonal_relationship": 12,
        "integration_company_culture": 12,
        "initiative": 12,
        "technical_domain": 12,
        "rigor_quality": 12,
        "safety_rules": 12,
        "technical_competences": 12,
        "report": 12,
        "observations": "Observações finais.",
    }
    payload.update(overrides)
    return payload


def _link_user_to_course(user, school_year, course, *, supervisor=False, curricular_year=2):
    if supervisor:
        return assign_super_director_to_course(
            user,
            course,
            group_name=f"Grupo {user.username} {course.code}",
        )
    return assign_director_to_course(
        user,
        course,
        school_year=school_year,
        curricular_year=curricular_year,
        class_group_code=f"{curricular_year}A-{course.code}",
        group_name=f"Grupo {user.username} {course.code}",
    )


def _mk_company(*, slug: str) -> CompanyProfile:
    user = User.objects.create_user(
        username=f"company_{slug}",
        email=f"company_{slug}@example.com",
        role="company",
        password="pass",
    )
    return CompanyProfile.objects.create(
        user=user,
        nif=f"{900000000 + User.objects.count():09d}",
        legal_name=f"Empresa {slug}",
        company_email=user.email,
        contact_name="Contact",
        contact_email="contact@example.com",
        status=CompanyProfile.STATUS_APPROVED,
        activation_status=CompanyProfile.ACTIVATION_ACTIVE,
    )


def _mk_assignment_scope(*, slug: str, course: Course, school_year: SchoolYear, director: User, status_value=InternshipAssignment.STATUS_ACCEPTED):
    today = timezone.localdate()
    student = User.objects.create_user(
        username=f"student_{slug}",
        email=f"student_{slug}@escola.example",
        role="student",
        password="pass",
    )
    profile = StudentProfile.objects.create(user=student, course=course, curso=course.name)
    cg_code = f"2A-{course.code}"
    cg = ensure_class_group(course, school_year=school_year, curricular_year=2, code=cg_code)
    enrollment = StudentEnrollment.objects.create(
        student_profile=profile,
        school_year=school_year,
        course=course,
        class_group=cg_code,
        class_group_ref=cg,
        curricular_year=2,
        required_total_minutes=360,
    )
    company = _mk_company(slug=slug)
    internship = Internship.objects.create(
        company=company,
        course=course,
        school_year=school_year,
        title=f"Estágio {slug}",
        description="Desc",
        location="Cidade Exemplo",
        slots=1,
        status=Internship.STATUS_ACTIVE if status_value != InternshipAssignment.STATUS_COMPLETED else Internship.STATUS_COMPLETED,
        start_date=today - timedelta(days=10),
        end_date=today - timedelta(days=1),
        final_start_date=today - timedelta(days=10),
        final_end_date=today - timedelta(days=1),
        final_weekdays=["mon", "tue", "wed", "thu", "fri"],
        final_time_start="09:00",
        final_time_end="16:00",
        final_break_minutes=60,
        final_total_minutes=360,
        required_total_minutes=3000,
    )
    replace_internship_schedule_days(
        internship,
        "final",
        [
            {"weekday": "mon", "expected_hours": Decimal("6.0"), "is_active": True},
            {"weekday": "tue", "expected_hours": Decimal("6.0"), "is_active": True},
            {"weekday": "wed", "expected_hours": Decimal("6.0"), "is_active": True},
            {"weekday": "thu", "expected_hours": Decimal("6.0"), "is_active": True},
            {"weekday": "fri", "expected_hours": Decimal("6.0"), "is_active": True},
        ],
    )
    assignment = InternshipAssignment.objects.create(
        internship=internship,
        enrollment=enrollment,
        proposed_by=director,
        status=status_value,
    )
    reconcile_expected_days_for_assignment(assignment, today=today)
    return assignment


def _approve_all_expected_days(assignment):
    rows = list(assignment.expected_log_days.order_by("expected_date", "id"))
    total_hours = sum(int(row.expected_hours) for row in rows)
    assignment.internship.required_total_minutes = total_hours * 60
    assignment.internship.save(update_fields=["required_total_minutes"])
    assignment.daily_log.total_required_hours = total_hours
    assignment.daily_log.save(update_fields=["total_required_hours"])
    for row in rows:
        InternshipDailyLogEntry.objects.create(
            daily_log=assignment.daily_log,
            assignment=assignment,
            entry_date=row.expected_date,
            hours=int(row.expected_hours),
            activities_summary="Atividade validada.",
            status=InternshipDailyLogEntry.STATUS_APPROVED,
        )
    reconcile_expected_days_for_assignment(assignment, today=assignment.internship.end_date + timedelta(days=1))


@pytest.mark.django_db
def test_director_can_fetch_completion_checklist_for_in_scope_assignment():
    school_year = SchoolYear.objects.create(
        code="2040/2041",
        starts_on=date(2040, 9, 1),
        ends_on=date(2041, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    course = Course.objects.create(name="TGPSI", code="GPSI")
    director = User.objects.create_user(username="dir_check_1", email="dir_check_1@escola.example", role="director", password="pass")
    _link_user_to_course(director, school_year, course)
    assignment = _mk_assignment_scope(slug="check1", course=course, school_year=school_year, director=director)

    client = APIClient()
    client.force_authenticate(director)
    resp = client.get(f"/api/assignments/{assignment.id}/completion-checklist/")

    assert resp.status_code == status.HTTP_200_OK
    assert resp.data["assignment_status"] == InternshipAssignment.STATUS_ACCEPTED
    assert resp.data["can_complete_now"] is False
    assert {item["key"] for item in resp.data["items"]} == {
        "minimum_execution",
        "daily_logs",
        "exceptions",
        "final_evaluation",
        "documents",
        "assignment_state",
    }


@pytest.mark.django_db
def test_director_out_of_scope_gets_404_on_completion_checklist():
    school_year = SchoolYear.objects.create(
        code="2041/2042",
        starts_on=date(2041, 9, 1),
        ends_on=date(2042, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    course_a = Course.objects.create(name="TGPSI", code="GPSI")
    course_b = Course.objects.create(name="Turismo", code="TUR")
    director_a = User.objects.create_user(username="dir_check_a", email="dir_check_a@escola.example", role="director", password="pass")
    director_b = User.objects.create_user(username="dir_check_b", email="dir_check_b@escola.example", role="director", password="pass")
    _link_user_to_course(director_a, school_year, course_a)
    _link_user_to_course(director_b, school_year, course_b)
    assignment_b = _mk_assignment_scope(slug="check2", course=course_b, school_year=school_year, director=director_b)

    client = APIClient()
    client.force_authenticate(director_a)
    resp = client.get(f"/api/assignments/{assignment_b.id}/completion-checklist/")

    assert resp.status_code == status.HTTP_404_NOT_FOUND


@pytest.mark.django_db
def test_completed_assignment_returns_stable_completion_checklist_response():
    school_year = SchoolYear.objects.create(
        code="2042/2043",
        starts_on=date(2042, 9, 1),
        ends_on=date(2043, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    course = Course.objects.create(name="Informática", code="INF")
    director = User.objects.create_user(username="dir_check_done", email="dir_check_done@escola.example", role="director", password="pass")
    _link_user_to_course(director, school_year, course)
    assignment = _mk_assignment_scope(
        slug="check3",
        course=course,
        school_year=school_year,
        director=director,
        status_value=InternshipAssignment.STATUS_COMPLETED,
    )
    InternshipFinalEvaluation.objects.create(
        assignment=assignment,
        status=InternshipFinalEvaluation.STATUS_FINALIZED,
        **_evaluation_payload(),
    )

    client = APIClient()
    client.force_authenticate(director)
    resp = client.get(f"/api/assignments/{assignment.id}/completion-checklist/")

    assert resp.status_code == status.HTTP_200_OK
    assert resp.data["assignment_status"] == InternshipAssignment.STATUS_COMPLETED
    assert resp.data["can_complete_now"] is False
    state_item = next(item for item in resp.data["items"] if item["key"] == "assignment_state")
    assert state_item["status"] == "ok"
    assert state_item["blocking"] is False


@pytest.mark.django_db
def test_closed_early_assignment_is_reflected_as_final_state_in_checklist():
    school_year = SchoolYear.objects.create(
        code="2042/2043",
        starts_on=date(2042, 9, 1),
        ends_on=date(2043, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    course = Course.objects.create(name="Informática", code="INF")
    director = User.objects.create_user(username="dir_check_closed_early", email="dir_check_closed_early@escola.example", role="director", password="pass")
    _link_user_to_course(director, school_year, course)
    assignment = _mk_assignment_scope(
        slug="check_closed_early",
        course=course,
        school_year=school_year,
        director=director,
        status_value=InternshipAssignment.STATUS_CLOSED_EARLY,
    )
    assignment.closed_early_reason = "Encerrado por motivo excecional."
    assignment.closed_early_at = assignment.proposed_at
    assignment.save(update_fields=["closed_early_reason", "closed_early_at"])

    client = APIClient()
    client.force_authenticate(director)
    resp = client.get(f"/api/assignments/{assignment.id}/completion-checklist/")

    assert resp.status_code == status.HTTP_200_OK
    assert resp.data["assignment_status"] == InternshipAssignment.STATUS_CLOSED_EARLY
    assert resp.data["can_complete_now"] is False
    state_item = next(item for item in resp.data["items"] if item["key"] == "assignment_state")
    assert state_item["status"] == "ok"
    assert state_item["blocking"] is False


@pytest.mark.django_db
def test_completion_checklist_is_informational_even_with_pending_areas():
    school_year = SchoolYear.objects.create(
        code="2043/2044",
        starts_on=date(2043, 9, 1),
        ends_on=date(2044, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    course = Course.objects.create(name="Gestão", code="GST")
    director = User.objects.create_user(username="dir_check_pending", email="dir_check_pending@escola.example", role="director", password="pass")
    _link_user_to_course(director, school_year, course)
    assignment = _mk_assignment_scope(slug="check4", course=course, school_year=school_year, director=director)

    expected_day = assignment.expected_log_days.first()
    InternshipExpectedDayException.objects.create(
        expected_day=expected_day,
        exception_type=InternshipExpectedDayException.TYPE_ABSENCE,
        reason_code=InternshipExpectedDayException.REASON_MEDICAL,
        student_note="Justificação pendente.",
        status=InternshipExpectedDayException.STATUS_PENDING,
        submitted_by=assignment.enrollment.student_profile.user,
    )
    AssignmentDocument.objects.create(
        assignment=assignment,
        name="Plano",
        file=_mk_file("plano.pdf"),
        uploaded_by=director,
        status=AssignmentDocument.Status.REJECTED,
        reviewed_by=director,
        reviewed_at=expected_day.created_at,
        review_comment="Precisa de correção.",
    )
    client = APIClient()
    client.force_authenticate(director)
    resp = client.get(f"/api/assignments/{assignment.id}/completion-checklist/")

    assert resp.status_code == status.HTTP_200_OK
    assert resp.data["can_complete_now"] is False
    assert any(item["status"] in {"pending", "warning"} for item in resp.data["items"])
    final_evaluation_item = next(item for item in resp.data["items"] if item["key"] == "final_evaluation")
    documents_item = next(item for item in resp.data["items"] if item["key"] == "documents")
    exceptions_item = next(item for item in resp.data["items"] if item["key"] == "exceptions")
    assert final_evaluation_item["blocking"] is False
    assert documents_item["blocking"] is False
    assert exceptions_item["blocking"] is True


@pytest.mark.django_db
def test_completion_checklist_marks_ready_assignment_as_completable_even_without_evaluation_or_documents():
    school_year = SchoolYear.objects.create(
        code="2045/2046",
        starts_on=date(2045, 9, 1),
        ends_on=date(2046, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    course = Course.objects.create(name="Eletrónica", code="ELT")
    director = User.objects.create_user(username="dir_check_ready", email="dir_check_ready@escola.example", role="director", password="pass")
    _link_user_to_course(director, school_year, course)
    assignment = _mk_assignment_scope(slug="check6", course=course, school_year=school_year, director=director)
    _approve_all_expected_days(assignment)

    client = APIClient()
    client.force_authenticate(director)
    resp = client.get(f"/api/assignments/{assignment.id}/completion-checklist/")

    assert resp.status_code == status.HTTP_200_OK
    assert resp.data["can_complete_now"] is True
    final_evaluation_item = next(item for item in resp.data["items"] if item["key"] == "final_evaluation")
    documents_item = next(item for item in resp.data["items"] if item["key"] == "documents")
    assert final_evaluation_item["blocking"] is False
    assert documents_item["blocking"] is False


@pytest.mark.django_db
def test_completing_assignment_notifies_company_about_pending_final_evaluation():
    school_year = SchoolYear.objects.create(
        code="2045/2046-N",
        starts_on=date(2045, 9, 1),
        ends_on=date(2046, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    course = Course.objects.create(name="Eletrónica Notificações", code="ELTN")
    director = User.objects.create_user(username="dir_final_pending", email="dir_final_pending@escola.example", role="director", password="pass")
    _link_user_to_course(director, school_year, course)
    assignment = _mk_assignment_scope(slug="final_pending", course=course, school_year=school_year, director=director)
    _approve_all_expected_days(assignment)
    company_user = assignment.internship.company.user

    client = APIClient()
    client.force_authenticate(director)
    response = client.post(f"/api/assignments/{assignment.id}/complete/", {}, format="json")

    assert response.status_code == status.HTTP_200_OK
    note = Notification.objects.get(recipient=company_user, type="final_evaluation_pending")
    assert note.link == f"/company/assignments/{assignment.id}"
    assert note.metadata.items() >= {
        "assignment_id": str(assignment.id),
        "company_id": str(assignment.internship.company.id),
        "company_user_id": str(company_user.id),
        "notification_delivery": "actionable",
    }.items()
    assert note.is_read is False
    assert Notification.objects.filter(recipient=director, type="final_evaluation_pending").count() == 0


@pytest.mark.django_db
def test_completion_checklist_reports_missing_and_present_required_documents():
    school_year = SchoolYear.objects.create(
        code="2046/2047",
        starts_on=date(2046, 9, 1),
        ends_on=date(2047, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    other_school_year = SchoolYear.objects.create(
        code="2047/2048",
        starts_on=date(2047, 9, 1),
        ends_on=date(2048, 8, 31),
        status=SchoolYear.STATUS_CLOSED,
    )
    course = Course.objects.create(name="Multimédia", code="MM")
    other_course = Course.objects.create(name="Turismo", code="TUR")
    director = User.objects.create_user(username="dir_check_docs", email="dir_check_docs@escola.example", role="director", password="pass")
    _link_user_to_course(director, school_year, course)
    assignment = _mk_assignment_scope(slug="check_docs", course=course, school_year=school_year, director=director)
    _approve_all_expected_days(assignment)

    global_required = DocumentTemplate.objects.create(
        code="global-required",
        name="Obrigatório global",
        file=_mk_file("global-required.pdf"),
        is_required=True,
    )
    course_required = DocumentTemplate.objects.create(
        code="course-required",
        name="Obrigatório do curso",
        file=_mk_file("course-required.pdf"),
        course=course,
        is_required=True,
    )
    exact_required = DocumentTemplate.objects.create(
        code="exact-required",
        name="Obrigatório do curso e ano",
        file=_mk_file("exact-required.pdf"),
        course=course,
        school_year=school_year,
        is_required=True,
    )
    DocumentTemplate.objects.create(
        code="optional",
        name="Opcional",
        file=_mk_file("optional.pdf"),
        course=course,
        school_year=school_year,
    )
    DocumentTemplate.objects.create(
        code="wrong-course",
        name="Outro curso",
        file=_mk_file("wrong-course.pdf"),
        course=other_course,
        school_year=school_year,
        is_required=True,
    )
    DocumentTemplate.objects.create(
        code="wrong-year",
        name="Outro ano",
        file=_mk_file("wrong-year.pdf"),
        course=course,
        school_year=other_school_year,
        is_required=True,
    )
    DocumentTemplate.objects.create(
        code="inactive-required",
        name="Obrigatório inativo",
        file=_mk_file("inactive-required.pdf"),
        course=course,
        school_year=school_year,
        is_required=True,
        is_active=False,
    )
    AssignmentDocument.objects.create(
        assignment=assignment,
        name="Documento global entregue",
        file=_mk_file("global-present.pdf"),
        template=global_required,
        uploaded_by=director,
        status=AssignmentDocument.Status.VALIDATED,
        reviewed_by=director,
        reviewed_at=timezone.now(),
    )

    client = APIClient()
    client.force_authenticate(director)
    resp = client.get(f"/api/assignments/{assignment.id}/completion-checklist/")

    assert resp.status_code == status.HTTP_200_OK
    assert resp.data["can_complete_now"] is False
    documents_item = next(item for item in resp.data["items"] if item["key"] == "documents")
    assert documents_item["status"] == "warning"
    assert documents_item["blocking"] is True
    assert documents_item["required_total"] == 3
    assert documents_item["present_required_count"] == 1
    assert documents_item["missing_required_count"] == 2
    assert [item["code"] for item in documents_item["present_required"]] == [global_required.code]
    assert {item["code"] for item in documents_item["missing_required"]} == {
        course_required.code,
        exact_required.code,
    }


@pytest.mark.django_db
def test_completion_checklist_marks_documents_ok_when_all_required_are_present():
    school_year = SchoolYear.objects.create(
        code="2048/2049",
        starts_on=date(2048, 9, 1),
        ends_on=date(2049, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    course = Course.objects.create(name="Comércio", code="COM")
    director = User.objects.create_user(username="dir_check_docs_ok", email="dir_check_docs_ok@escola.example", role="director", password="pass")
    _link_user_to_course(director, school_year, course)
    assignment = _mk_assignment_scope(slug="check_docs_ok", course=course, school_year=school_year, director=director)
    _approve_all_expected_days(assignment)
    template = DocumentTemplate.objects.create(
        code="required-present",
        name="Documento obrigatório",
        file=_mk_file("required-present.pdf"),
        course=course,
        school_year=school_year,
        is_required=True,
    )
    AssignmentDocument.objects.create(
        assignment=assignment,
        name="Documento entregue",
        file=_mk_file("present.pdf"),
        template=template,
        uploaded_by=director,
        status=AssignmentDocument.Status.VALIDATED,
        reviewed_by=director,
        reviewed_at=timezone.now(),
    )

    client = APIClient()
    client.force_authenticate(director)
    resp = client.get(f"/api/assignments/{assignment.id}/completion-checklist/")

    assert resp.status_code == status.HTTP_200_OK
    documents_item = next(item for item in resp.data["items"] if item["key"] == "documents")
    assert documents_item["status"] == "ok"
    assert documents_item["required_total"] == 1
    assert documents_item["present_required_count"] == 1
    assert documents_item["missing_required_count"] == 0
    assert documents_item["missing_required"] == []


@pytest.mark.django_db
def test_student_can_fetch_own_completion_checklist_but_company_is_blocked():
    school_year = SchoolYear.objects.create(
        code="2044/2045",
        starts_on=date(2044, 9, 1),
        ends_on=date(2045, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    course = Course.objects.create(name="Design", code="DSG")
    director = User.objects.create_user(username="dir_check_roles", email="dir_check_roles@escola.example", role="director", password="pass")
    _link_user_to_course(director, school_year, course)
    assignment = _mk_assignment_scope(slug="check5", course=course, school_year=school_year, director=director)

    company_client = APIClient()
    company_client.force_authenticate(assignment.internship.company.user)
    company_resp = company_client.get(f"/api/assignments/{assignment.id}/completion-checklist/")

    student_client = APIClient()
    student_client.force_authenticate(assignment.enrollment.student_profile.user)
    student_resp = student_client.get(f"/api/assignments/{assignment.id}/completion-checklist/")

    assert company_resp.status_code == status.HTTP_403_FORBIDDEN
    assert student_resp.status_code == status.HTTP_200_OK
    assert {item["key"] for item in student_resp.data["items"]} == {
        "minimum_execution",
        "daily_logs",
        "exceptions",
        "final_evaluation",
        "documents",
        "assignment_state",
    }


@pytest.mark.django_db
def test_director_assignment_overview_groups_visible_assignments_by_checklist_state():
    school_year = SchoolYear.objects.create(
        code="2049/2050",
        starts_on=date(2049, 9, 1),
        ends_on=date(2050, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    director = User.objects.create_user(username="dir_overview", email="dir_overview@escola.example", role="director", password="pass")
    ready_course = Course.objects.create(name="Ready", code="RDY")
    logs_course = Course.objects.create(name="Logs", code="LOG")
    exceptions_course = Course.objects.create(name="Exceptions", code="EXC")
    documents_course = Course.objects.create(name="Documents", code="DOC")
    completed_course = Course.objects.create(name="Completed", code="CMP")
    out_course = Course.objects.create(name="Out", code="OUT")
    for course in [ready_course, logs_course, exceptions_course, documents_course, completed_course]:
        _link_user_to_course(director, school_year, course)

    ready_assignment = _mk_assignment_scope(slug="overview-ready", course=ready_course, school_year=school_year, director=director)
    _approve_all_expected_days(ready_assignment)

    missing_logs_assignment = _mk_assignment_scope(slug="overview-logs", course=logs_course, school_year=school_year, director=director)
    DocumentTemplate.objects.create(
        code="overview-logs-required",
        name="Obrigatório nos logs",
        file=_mk_file("overview-logs-required.pdf"),
        course=logs_course,
        school_year=school_year,
        is_required=True,
    )

    pending_exception_assignment = _mk_assignment_scope(
        slug="overview-exceptions",
        course=exceptions_course,
        school_year=school_year,
        director=director,
    )
    _approve_all_expected_days(pending_exception_assignment)
    InternshipExpectedDayException.objects.create(
        expected_day=pending_exception_assignment.expected_log_days.first(),
        exception_type=InternshipExpectedDayException.TYPE_ABSENCE,
        reason_code=InternshipExpectedDayException.REASON_MEDICAL,
        student_note="Pendente.",
        status=InternshipExpectedDayException.STATUS_PENDING,
        submitted_by=pending_exception_assignment.enrollment.student_profile.user,
    )

    missing_documents_assignment = _mk_assignment_scope(
        slug="overview-documents",
        course=documents_course,
        school_year=school_year,
        director=director,
    )
    _approve_all_expected_days(missing_documents_assignment)
    DocumentTemplate.objects.create(
        code="overview-required",
        name="Obrigatório",
        file=_mk_file("overview-required.pdf"),
        course=documents_course,
        school_year=school_year,
        is_required=True,
    )

    completed_assignment = _mk_assignment_scope(
        slug="overview-completed",
        course=completed_course,
        school_year=school_year,
        director=director,
        status_value=InternshipAssignment.STATUS_COMPLETED,
    )
    out_assignment = _mk_assignment_scope(slug="overview-out", course=out_course, school_year=school_year, director=director)

    client = APIClient()
    client.force_authenticate(director)
    resp = client.get("/api/director/assignments/overview/")

    assert resp.status_code == status.HTTP_200_OK
    assert {item["id"] for item in resp.data["ready_to_complete"]} == {str(ready_assignment.id)}
    assert {item["id"] for item in resp.data["missing_logs"]} == {str(missing_logs_assignment.id)}
    assert {item["id"] for item in resp.data["pending_exceptions"]} == {str(pending_exception_assignment.id)}
    assert {item["id"] for item in resp.data["missing_documents"]} == {
        str(missing_logs_assignment.id),
        str(missing_documents_assignment.id),
    }
    assert {item["id"] for item in resp.data["recently_completed"]} == {str(completed_assignment.id)}
    pending_evaluation_ids = {item["id"] for item in resp.data["pending_evaluation"]}
    assert str(ready_assignment.id) not in pending_evaluation_ids
    assert str(missing_documents_assignment.id) not in pending_evaluation_ids
    assert str(completed_assignment.id) in pending_evaluation_ids
    assert set(resp.data["ready_to_complete"][0].keys()) == {
        "id",
        "status",
        "student_name",
        "student_email",
        "company",
        "internship_title",
        "course",
        "link",
    }
    assert all(item["id"] != str(out_assignment.id) for group in resp.data.values() for item in group)


@pytest.mark.django_db
def test_director_assignment_overview_limits_and_orders_recently_completed():
    school_year = SchoolYear.objects.create(
        code="2050/2051",
        starts_on=date(2050, 9, 1),
        ends_on=date(2051, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    course = Course.objects.create(name="Recentes", code="REC")
    director = User.objects.create_user(username="dir_overview_recent", email="dir_overview_recent@escola.example", role="director", password="pass")
    _link_user_to_course(director, school_year, course)
    base_time = timezone.now() - timedelta(days=20)
    assignments = []

    for index in range(12):
        assignment = _mk_assignment_scope(
            slug=f"overview-recent-{index}",
            course=course,
            school_year=school_year,
            director=director,
            status_value=InternshipAssignment.STATUS_COMPLETED,
        )
        assignment.responded_at = base_time + timedelta(days=index)
        assignment.save(update_fields=["responded_at"])
        assignments.append(assignment)

    client = APIClient()
    client.force_authenticate(director)
    resp = client.get("/api/director/assignments/overview/")

    assert resp.status_code == status.HTTP_200_OK
    expected_ids = [str(assignment.id) for assignment in reversed(assignments[-10:])]
    assert [item["id"] for item in resp.data["recently_completed"]] == expected_ids
