from datetime import date, timedelta
from decimal import Decimal
from unittest import mock

import pytest
from rest_framework import status
from rest_framework.test import APIClient

from internships.models import GeneratedAssignmentDocument, Internship, InternshipAssignment, InternshipDailyLogEntry
from internships.services.final_daily_log_maps import build_assignment_final_daily_log_map_context
from internships.services.expected_days import generate_expected_days_for_assignment
from internships.utils.schedule import replace_internship_schedule_days
from tests.helpers.director_scope import (
    assign_director_to_course,
    assign_super_director_to_course,
    ensure_class_group,
)
from users.models import (
    CompanyProfile,
    Course,
    CurricularYear,
    OperationalGroup,
    OperationalGroupCourse,
    OperationalGroupMembership,
    SchoolYear,
    StudentEnrollment,
    StudentProfile,
    User,
)


def _link_user_to_course(user, school_year, course, *, supervisor=False, curricular_years=None):
    if supervisor:
        return assign_super_director_to_course(
            user,
            course,
            group_name=f"Grupo {user.username} {course.code}",
        )
    years = list(curricular_years or [3])
    last = None
    for value in years:
        last = assign_director_to_course(
            user,
            course,
            school_year=school_year,
            curricular_year=value,
            class_group_code=f"{value}A-{course.code}",
            group_name=f"Grupo {user.username} {course.code}",
        )
    return last.group_course.group if last else None


def _mk_company(*, slug: str) -> CompanyProfile:
    user = User.objects.create_user(
        username=f"company_{slug}",
        email=f"company_{slug}@example.com",
        role="company",
        password="pass",
    )
    return CompanyProfile.objects.create(
        user=user,
        nif=f"{910000000 + User.objects.count():09d}",
        legal_name=f"Empresa {slug}",
        company_email=user.email,
        contact_name="Contact",
        contact_email="contact@example.com",
        status=CompanyProfile.STATUS_APPROVED,
        activation_status=CompanyProfile.ACTIVATION_ACTIVE,
    )


def _mk_assignment_scope(
    *,
    slug: str,
    course: Course,
    school_year: SchoolYear,
    director: User,
    curricular_year: int = 3,
) -> InternshipAssignment:
    today = date.today()
    internship_start = today - timedelta(days=20)
    internship_end = today - timedelta(days=10)
    student = User.objects.create_user(
        username=f"student_pdf_{slug}",
        email=f"student_pdf_{slug}@escola.example",
        role="student",
        password="pass",
        first_name="Aluno",
        last_name=slug,
    )
    profile = StudentProfile.objects.create(user=student, course=course, curso=course.name)
    cg_code = f"{curricular_year}A-{course.code}"
    cg = ensure_class_group(course, school_year=school_year, curricular_year=curricular_year, code=cg_code)
    enrollment = StudentEnrollment.objects.create(
        student_profile=profile,
        school_year=school_year,
        course=course,
        class_group=cg_code,
        class_group_ref=cg,
        curricular_year=curricular_year,
        required_total_minutes=600,
    )
    company = _mk_company(slug=slug)
    internship = Internship.objects.create(
        company=company,
        course=course,
        school_year=school_year,
        title=f"Estagio {slug}",
        description="Desc",
        location="Cidade Exemplo",
        slots=1,
        status=Internship.STATUS_ACTIVE,
        start_date=internship_start,
        end_date=internship_end,
        final_start_date=internship_start,
        final_end_date=internship_end,
        final_weekdays=["mon", "tue", "wed", "thu", "fri"],
        final_time_start="09:00",
        final_time_end="16:00",
        final_break_minutes=60,
        final_total_minutes=360,
        required_total_minutes=600,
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
    return InternshipAssignment.objects.create(
        internship=internship,
        enrollment=enrollment,
        proposed_by=director,
        status=InternshipAssignment.STATUS_ACCEPTED,
    )


def _pdf_url(assignment):
    return f"/api/assignments/{assignment.id}/final-daily-log-map.pdf"


def _mark_assignment_completed(assignment):
    assignment.status = InternshipAssignment.STATUS_COMPLETED
    assignment.responded_at = assignment.responded_at or assignment.proposed_at
    assignment.save(update_fields=["status", "responded_at"])
    return assignment


def _mark_assignment_closed_early(assignment):
    assignment.status = InternshipAssignment.STATUS_CLOSED_EARLY
    assignment.responded_at = assignment.responded_at or assignment.proposed_at
    assignment.closed_early_at = assignment.responded_at
    assignment.closed_early_reason = "Encerramento formal antecipado."
    assignment.save(update_fields=["status", "responded_at", "closed_early_at", "closed_early_reason"])
    return assignment


def _response_detail(response):
    return (
        response.data.get("detail")
        or response.data.get("error", {}).get("detail")
        or str(response.data)
    )


@pytest.mark.django_db
def test_completed_assignment_allows_in_scope_director_to_download_final_daily_log_map_pdf():
    school_year = SchoolYear.objects.create(
        code="2041/2042",
        starts_on=date(2041, 9, 1),
        ends_on=date(2042, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    course = Course.objects.create(name="Informatica", code="INF")
    director = User.objects.create_user(username="dir_pdf_1", email="dir_pdf_1@escola.example", role="director", password="pass")
    _link_user_to_course(director, school_year, course)
    assignment = _mk_assignment_scope(slug="pdf1", course=course, school_year=school_year, director=director)
    expected_days = generate_expected_days_for_assignment(assignment)
    InternshipDailyLogEntry.objects.create(
        daily_log=assignment.daily_log,
        assignment=assignment,
        entry_date=expected_days[0].expected_date,
        hours=6,
        activities_summary="Approved row",
        status=InternshipDailyLogEntry.STATUS_APPROVED,
    )
    _mark_assignment_completed(assignment)

    client = APIClient()
    client.force_authenticate(director)
    response = client.get(_pdf_url(assignment))

    assert response.status_code == status.HTTP_200_OK
    assert response["Content-Type"] == "application/pdf"
    assert str(assignment.id) in response["Content-Disposition"]
    assert response.content.startswith(b"%PDF-1.4")
    context = build_assignment_final_daily_log_map_context(assignment)
    assert [row["summary"] for row in context["rows"]] == ["Approved row"]
    generated = GeneratedAssignmentDocument.objects.get(
        assignment=assignment,
        document_type=GeneratedAssignmentDocument.DocumentType.FINAL_DAILY_LOG_MAP,
    )
    assert generated.is_current is True
    assert generated.source_status == InternshipAssignment.STATUS_COMPLETED
    assert generated.generated_by == director
    assert generated.file.name


@pytest.mark.django_db
def test_closed_early_assignment_allows_final_daily_log_map_pdf():
    school_year = SchoolYear.objects.create(
        code="2041/2042",
        starts_on=date(2041, 9, 1),
        ends_on=date(2042, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    course = Course.objects.create(name="Eletronica", code="ELT")
    director = User.objects.create_user(username="dir_pdf_closed_early", email="dir_pdf_closed_early@escola.example", role="director", password="pass")
    _link_user_to_course(director, school_year, course)
    assignment = _mk_assignment_scope(slug="pdf_closed_early", course=course, school_year=school_year, director=director)
    InternshipDailyLogEntry.objects.create(
        daily_log=assignment.daily_log,
        assignment=assignment,
        entry_date=assignment.internship.start_date,
        hours=6,
        activities_summary="Linha final aprovada",
        status=InternshipDailyLogEntry.STATUS_APPROVED,
    )
    _mark_assignment_closed_early(assignment)

    client = APIClient()
    client.force_authenticate(director)
    response = client.get(_pdf_url(assignment))

    assert response.status_code == status.HTTP_200_OK
    assert response["Content-Type"] == "application/pdf"
    generated = GeneratedAssignmentDocument.objects.get(
        assignment=assignment,
        document_type=GeneratedAssignmentDocument.DocumentType.FINAL_DAILY_LOG_MAP,
    )
    assert generated.source_status == InternshipAssignment.STATUS_CLOSED_EARLY


@pytest.mark.django_db
def test_out_of_scope_director_is_blocked_from_final_daily_log_map_pdf():
    school_year = SchoolYear.objects.create(
        code="2042/2043",
        starts_on=date(2042, 9, 1),
        ends_on=date(2043, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    course_a = Course.objects.create(name="Informatica", code="INF")
    course_b = Course.objects.create(name="Turismo", code="TUR")
    director_a = User.objects.create_user(username="dir_pdf_a", email="dir_pdf_a@escola.example", role="director", password="pass")
    director_b = User.objects.create_user(username="dir_pdf_b", email="dir_pdf_b@escola.example", role="director", password="pass")
    _link_user_to_course(director_a, school_year, course_a)
    _link_user_to_course(director_b, school_year, course_b)
    assignment = _mk_assignment_scope(slug="pdf2", course=course_b, school_year=school_year, director=director_b)

    client = APIClient()
    client.force_authenticate(director_a)
    response = client.get(_pdf_url(assignment))

    assert response.status_code == status.HTTP_404_NOT_FOUND


@pytest.mark.django_db
def test_director_is_blocked_from_final_daily_log_map_outside_curricular_year_scope_by_id():
    school_year = SchoolYear.objects.create(
        code="2042/2043-CY",
        starts_on=date(2042, 9, 1),
        ends_on=date(2043, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    course = Course.objects.create(name="Informática", code="INFCY")
    director = User.objects.create_user(
        username="dir_pdf_cy",
        email="dir_pdf_cy@escola.example",
        role="director",
        password="pass",
    )
    _link_user_to_course(director, school_year, course, curricular_years=[2])
    assignment = _mk_assignment_scope(
        slug="pdf_cy",
        course=course,
        school_year=school_year,
        director=director,
        curricular_year=3,
    )
    _mark_assignment_completed(assignment)

    client = APIClient()
    client.force_authenticate(director)
    response = client.get(_pdf_url(assignment))

    assert response.status_code == status.HTTP_404_NOT_FOUND


@pytest.mark.django_db
def test_active_assignment_is_blocked_from_final_daily_log_map_pdf_with_conflict():
    school_year = SchoolYear.objects.create(
        code="2043/2044",
        starts_on=date(2043, 9, 1),
        ends_on=date(2044, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    course = Course.objects.create(name="Multimedia", code="MM")
    director = User.objects.create_user(username="dir_pdf_active", email="dir_pdf_active@escola.example", role="director", password="pass")
    _link_user_to_course(director, school_year, course)
    assignment = _mk_assignment_scope(slug="pdf_active", course=course, school_year=school_year, director=director)

    client = APIClient()
    client.force_authenticate(director)
    response = client.get(_pdf_url(assignment))

    assert response.status_code == status.HTTP_409_CONFLICT
    assert "só pode ser gerado" in _response_detail(response).lower()


@pytest.mark.django_db
def test_interrupted_assignment_is_blocked_from_final_daily_log_map_pdf_with_conflict():
    school_year = SchoolYear.objects.create(
        code="2044/2045",
        starts_on=date(2044, 9, 1),
        ends_on=date(2045, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    course = Course.objects.create(name="Turismo", code="TUR")
    director = User.objects.create_user(username="dir_pdf_interrupted", email="dir_pdf_interrupted@escola.example", role="director", password="pass")
    _link_user_to_course(director, school_year, course)
    assignment = _mk_assignment_scope(slug="pdf_interrupted", course=course, school_year=school_year, director=director)
    assignment.status = InternshipAssignment.STATUS_INTERRUPTED
    assignment.responded_at = assignment.proposed_at
    assignment.save(update_fields=["status", "responded_at"])

    client = APIClient()
    client.force_authenticate(director)
    response = client.get(_pdf_url(assignment))

    assert response.status_code == status.HTTP_409_CONFLICT
    assert "estágio está concluído" in _response_detail(response).lower()


@pytest.mark.django_db
def test_completed_final_daily_log_map_pdf_excludes_unreviewed_rows():
    school_year = SchoolYear.objects.create(
        code="2045/2046",
        starts_on=date(2045, 9, 1),
        ends_on=date(2046, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    course = Course.objects.create(name="Multimedia", code="MM")
    director = User.objects.create_user(username="dir_pdf_rows", email="dir_pdf_rows@escola.example", role="director", password="pass")
    _link_user_to_course(director, school_year, course)
    assignment = _mk_assignment_scope(slug="pdf3", course=course, school_year=school_year, director=director)
    expected_days = generate_expected_days_for_assignment(assignment)
    InternshipDailyLogEntry.objects.create(
        daily_log=assignment.daily_log,
        assignment=assignment,
        entry_date=expected_days[0].expected_date,
        hours=6,
        activities_summary="Approved row only",
        status=InternshipDailyLogEntry.STATUS_APPROVED,
    )
    InternshipDailyLogEntry.objects.create(
        daily_log=assignment.daily_log,
        assignment=assignment,
        entry_date=expected_days[1].expected_date,
        hours=4,
        activities_summary="Submitted row should not appear",
        status=InternshipDailyLogEntry.STATUS_SUBMITTED,
    )
    _mark_assignment_completed(assignment)

    client = APIClient()
    client.force_authenticate(director)
    response = client.get(_pdf_url(assignment))

    assert response.status_code == status.HTTP_200_OK
    assert response["Content-Type"] == "application/pdf"
    assert response.content.startswith(b"%PDF-1.4")
    context = build_assignment_final_daily_log_map_context(assignment)
    assert [row["summary"] for row in context["rows"]] == ["Approved row only"]
    assert len(response.content) > 500


@pytest.mark.django_db
def test_second_request_reuses_existing_stored_final_daily_log_map_without_regenerating():
    school_year = SchoolYear.objects.create(
        code="2045/2046",
        starts_on=date(2045, 9, 1),
        ends_on=date(2046, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    course = Course.objects.create(name="Informatica", code="INF")
    director = User.objects.create_user(username="dir_pdf_cached", email="dir_pdf_cached@escola.example", role="director", password="pass")
    _link_user_to_course(director, school_year, course)
    assignment = _mk_assignment_scope(slug="pdf_cached", course=course, school_year=school_year, director=director)
    InternshipDailyLogEntry.objects.create(
        daily_log=assignment.daily_log,
        assignment=assignment,
        entry_date=assignment.internship.start_date,
        hours=6,
        activities_summary="Linha persistida",
        status=InternshipDailyLogEntry.STATUS_APPROVED,
    )
    _mark_assignment_completed(assignment)

    client = APIClient()
    client.force_authenticate(director)
    first_response = client.get(_pdf_url(assignment))

    assert first_response.status_code == status.HTTP_200_OK
    assert GeneratedAssignmentDocument.objects.filter(
        assignment=assignment,
        document_type=GeneratedAssignmentDocument.DocumentType.FINAL_DAILY_LOG_MAP,
        is_current=True,
    ).count() == 1

    with mock.patch(
        "internships.services.final_daily_log_maps.build_assignment_final_daily_log_map_pdf",
        side_effect=AssertionError("O PDF não deveria ser regenerado."),
    ):
        second_response = client.get(_pdf_url(assignment))

    assert second_response.status_code == status.HTTP_200_OK
    assert second_response.content == first_response.content
    assert GeneratedAssignmentDocument.objects.filter(
        assignment=assignment,
        document_type=GeneratedAssignmentDocument.DocumentType.FINAL_DAILY_LOG_MAP,
    ).count() == 1


@pytest.mark.django_db
def test_missing_current_generated_file_is_replaced_and_only_one_document_remains_current():
    school_year = SchoolYear.objects.create(
        code="2046/2047",
        starts_on=date(2046, 9, 1),
        ends_on=date(2047, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    course = Course.objects.create(name="Turismo", code="TUR")
    director = User.objects.create_user(username="dir_pdf_replace", email="dir_pdf_replace@escola.example", role="director", password="pass")
    _link_user_to_course(director, school_year, course)
    assignment = _mk_assignment_scope(slug="pdf_replace", course=course, school_year=school_year, director=director)
    _mark_assignment_completed(assignment)

    stale = GeneratedAssignmentDocument.objects.create(
        assignment=assignment,
        document_type=GeneratedAssignmentDocument.DocumentType.FINAL_DAILY_LOG_MAP,
        file="generated_assignment_documents/missing_final_daily_log_map.pdf",
        generated_by=director,
        source_status=InternshipAssignment.STATUS_COMPLETED,
        is_current=True,
    )

    client = APIClient()
    client.force_authenticate(director)
    response = client.get(_pdf_url(assignment))

    assert response.status_code == status.HTTP_200_OK
    stale.refresh_from_db()
    assert stale.is_current is False
    current_docs = GeneratedAssignmentDocument.objects.filter(
        assignment=assignment,
        document_type=GeneratedAssignmentDocument.DocumentType.FINAL_DAILY_LOG_MAP,
        is_current=True,
    )
    assert current_docs.count() == 1
    assert current_docs.first().pk != stale.pk


@pytest.mark.django_db
def test_completed_assignment_without_canonical_rows_still_returns_valid_pdf():
    school_year = SchoolYear.objects.create(
        code="2046/2047",
        starts_on=date(2046, 9, 1),
        ends_on=date(2047, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    course = Course.objects.create(name="Turismo", code="TUR")
    director = User.objects.create_user(username="dir_pdf_empty", email="dir_pdf_empty@escola.example", role="director", password="pass")
    _link_user_to_course(director, school_year, course)
    assignment = _mk_assignment_scope(slug="pdf4", course=course, school_year=school_year, director=director)
    _mark_assignment_completed(assignment)

    client = APIClient()
    client.force_authenticate(director)
    response = client.get(_pdf_url(assignment))

    assert response.status_code == status.HTTP_200_OK
    assert response.content.startswith(b"%PDF-1.4")
    assert b"Sem linhas canonicas finais para apresentar." in response.content


@pytest.mark.django_db
def test_super_director_and_platform_admin_can_download_final_daily_log_map_pdf():
    school_year = SchoolYear.objects.create(
        code="2047/2048",
        starts_on=date(2047, 9, 1),
        ends_on=date(2048, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    course = Course.objects.create(name="Design", code="DSG")
    director = User.objects.create_user(username="dir_pdf_owner", email="dir_pdf_owner@escola.example", role="director", password="pass")
    super_director = User.objects.create_user(
        username="super_pdf",
        email="super_pdf@escola.example",
        role="super_director",
        password="pass",
    )
    platform_admin = User.objects.create_user(
        username="admin_pdf",
        email="admin_pdf@escola.example",
        role="platform_admin",
        password="pass",
        is_staff=True,
    )
    _link_user_to_course(director, school_year, course)
    _link_user_to_course(super_director, school_year, course, supervisor=True)
    assignment = _mk_assignment_scope(slug="pdf5", course=course, school_year=school_year, director=director)
    _mark_assignment_completed(assignment)

    super_client = APIClient()
    super_client.force_authenticate(super_director)
    admin_client = APIClient()
    admin_client.force_authenticate(platform_admin)

    assert super_client.get(_pdf_url(assignment)).status_code == status.HTTP_200_OK
    assert admin_client.get(_pdf_url(assignment)).status_code == status.HTTP_200_OK


@pytest.mark.django_db
def test_company_and_student_can_download_completed_final_daily_log_map_pdf_in_read_only_mode():
    school_year = SchoolYear.objects.create(
        code="2048/2049",
        starts_on=date(2048, 9, 1),
        ends_on=date(2049, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    course = Course.objects.create(name="Marketing", code="MKT")
    director = User.objects.create_user(username="dir_pdf_forbidden", email="dir_pdf_forbidden@escola.example", role="director", password="pass")
    _link_user_to_course(director, school_year, course)
    assignment = _mk_assignment_scope(slug="pdf6", course=course, school_year=school_year, director=director)
    _mark_assignment_completed(assignment)

    company_client = APIClient()
    company_client.force_authenticate(assignment.internship.company.user)
    student_client = APIClient()
    student_client.force_authenticate(assignment.enrollment.student_profile.user)

    assert company_client.get(_pdf_url(assignment)).status_code == status.HTTP_200_OK
    assert student_client.get(_pdf_url(assignment)).status_code == status.HTTP_200_OK


@pytest.mark.django_db
def test_out_of_scope_company_and_student_cannot_download_other_assignment_final_daily_log_map_pdf():
    school_year = SchoolYear.objects.create(
        code="2049/2050",
        starts_on=date(2049, 9, 1),
        ends_on=date(2050, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    course = Course.objects.create(name="Gestao", code="GST")
    director = User.objects.create_user(username="dir_pdf_scope", email="dir_pdf_scope@escola.example", role="director", password="pass")
    _link_user_to_course(director, school_year, course)
    assignment_a = _mk_assignment_scope(slug="pdf_scope_a", course=course, school_year=school_year, director=director)
    assignment_b = _mk_assignment_scope(slug="pdf_scope_b", course=course, school_year=school_year, director=director)
    _mark_assignment_completed(assignment_a)
    _mark_assignment_completed(assignment_b)

    other_company_client = APIClient()
    other_company_client.force_authenticate(assignment_b.internship.company.user)
    other_student_client = APIClient()
    other_student_client.force_authenticate(assignment_b.enrollment.student_profile.user)

    assert other_company_client.get(_pdf_url(assignment_a)).status_code == status.HTTP_404_NOT_FOUND
    assert other_student_client.get(_pdf_url(assignment_a)).status_code == status.HTTP_404_NOT_FOUND
