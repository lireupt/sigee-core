from datetime import date, timedelta

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from internships.models import (
    Internship,
    InternshipAssignment,
    InternshipDailyLogEntry,
    InternshipDailyLogEvidence,
    InternshipExpectedDayExceptionAttachment,
    InternshipExpectedDayException,
    InternshipExpectedLogDay,
    InternshipFinalEvaluation,
)
from internships.services.expected_days import generate_expected_days_for_assignment
from internships.utils.schedule import replace_internship_schedule_days
from tests.helpers.director_scope import (
    assign_director_to_course,
    assign_super_director_to_course,
    ensure_class_group,
)
from users.models import (
    ClassGroup,
    CompanyProfile,
    Course,
    CurricularYear,
    OperationalGroup,
    OperationalGroupCourse,
    OperationalGroupCourseDirectorAssignment,
    OperationalGroupMembership,
    SchoolYear,
    StudentEnrollment,
    StudentProfile,
    DomainEvent,
    Notification,
    User,
)


def _default_class_group_code(course, curricular_year):
    return f"{curricular_year}A-{course.code}"


def _link_director_to_course(director, school_year, course, *, supervisor=False, curricular_years=None):
    """Provision operational scope for ``director`` (or supervisor) over ``course``.

    Curricular years map to per-class assignments under the new model: each
    requested year gets a ClassGroup + OperationalGroupCourseDirectorAssignment.
    """

    if supervisor:
        return assign_super_director_to_course(
            director,
            course,
            group_name=f"Grupo {director.username} {course.code}",
        )

    years = list(curricular_years or [3])
    last_assignment = None
    for value in years:
        last_assignment = assign_director_to_course(
            director,
            course,
            school_year=school_year,
            curricular_year=value,
            class_group_code=_default_class_group_code(course, value),
            group_name=f"Grupo {director.username} {course.code}",
        )
    return last_assignment.group_course.group if last_assignment else None


def _mk_enrollment(profile, school_year, course, *, curricular_year=3, **extra):
    code = extra.pop("class_group_code", _default_class_group_code(course, curricular_year))
    cg = ensure_class_group(
        course,
        school_year=school_year,
        curricular_year=curricular_year,
        code=code,
    )
    defaults = {
        "student_profile": profile,
        "school_year": school_year,
        "course": course,
        "class_group": code,
        "class_group_ref": cg,
        "curricular_year": curricular_year,
    }
    defaults.update(extra)
    return StudentEnrollment.objects.create(**defaults)


def _mk_company(email: str, nif: str) -> CompanyProfile:
    user = User.objects.create_user(username=email.split("@")[0], email=email, role="company", password="pass")
    return CompanyProfile.objects.create(
        user=user,
        nif=nif,
        legal_name="ACME",
        company_email=email,
        contact_name="Contact",
        contact_email="contact@example.com",
        status=CompanyProfile.STATUS_APPROVED,
        activation_status=CompanyProfile.ACTIVATION_ACTIVE,
    )


def _mk_scoped_entry(*, course_code="TIS", student_suffix="1", school_year_status=SchoolYear.STATUS_ACTIVE, curricular_year=3):
    school_year = SchoolYear.objects.create(
        code=f"2025/2026-{course_code}-{student_suffix}",
        starts_on=date(2025, 9, 1),
        ends_on=date(2026, 8, 31),
        status=school_year_status,
    )
    course = Course.objects.create(name=f"Curso {course_code}", code=f"{course_code}{student_suffix}")
    director = User.objects.create_user(
        username=f"dir_{course_code}_{student_suffix}",
        email=f"dir_{course_code}_{student_suffix}@escola.example",
        role="director",
        password="pass",
    )
    _link_director_to_course(director, school_year, course)
    student = User.objects.create_user(
        username=f"stud_{course_code}_{student_suffix}",
        email=f"stud_{course_code}_{student_suffix}@escola.example",
        role="student",
        password="pass",
    )
    profile = StudentProfile.objects.create(user=student, course=course, curso=course.name)
    enrollment = _mk_enrollment(
        profile,
        school_year,
        course,
        curricular_year=curricular_year,
        required_total_minutes=600,
    )
    company = _mk_company(f"company_{course_code}_{student_suffix}@company.com", str(310000000 + int(student_suffix)))
    internship = Internship.objects.create(
        company=company,
        course=course,
        school_year=school_year,
        title=f"Estágio {course_code}",
        description="Descrição",
        slots=1,
        location="Cidade Exemplo",
        status=Internship.STATUS_ACTIVE,
        start_date=school_year.starts_on + timedelta(days=10),
        end_date=school_year.starts_on + timedelta(days=40),
        final_start_date=school_year.starts_on + timedelta(days=10),
        final_end_date=school_year.starts_on + timedelta(days=11),
        final_weekdays=["thu", "fri"],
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
            {"weekday": "thu", "expected_hours": 6, "is_active": True},
            {"weekday": "fri", "expected_hours": 6, "is_active": True},
        ],
    )
    assignment = InternshipAssignment.objects.create(
        internship=internship,
        enrollment=enrollment,
        proposed_by=director,
        status=InternshipAssignment.STATUS_ACCEPTED,
    )
    generate_expected_days_for_assignment(assignment, refresh=True)
    entry = InternshipDailyLogEntry.objects.create(
        daily_log=assignment.daily_log,
        assignment=assignment,
        entry_date=internship.start_date,
        hours=6,
        activities_summary="Atividades submetidas",
        observations_by_student="Observações do aluno",
        status=InternshipDailyLogEntry.STATUS_SUBMITTED,
    )
    return school_year, course, director, student, company, assignment, entry


def _company_review(client, assignment, entry, payload):
    return client.post(
        f"/api/company/internships/{assignment.id}/daily-log-entries/{entry.id}/review/",
        payload,
        format="json",
    )


def _company_confirm_attendance(client, assignment, entry, payload):
    return client.post(
        f"/api/company/internships/{assignment.id}/daily-log-entries/{entry.id}/confirm-attendance/",
        payload,
        format="json",
    )


def _mk_pending_exception(*, course_code="TIS", student_suffix="401", exception_type="absence", school_year_status=SchoolYear.STATUS_ACTIVE):
    school_year, course, director, student, company, assignment, entry = _mk_scoped_entry(
        course_code=course_code,
        student_suffix=student_suffix,
        school_year_status=school_year_status,
    )
    expected_day = assignment.expected_log_days.exclude(expected_date=entry.entry_date).first()
    expected_day.status = InternshipExpectedLogDay.STATUS_PENDING
    expected_day.save(update_fields=["status", "updated_at"])
    exception = InternshipExpectedDayException.objects.create(
        expected_day=expected_day,
        exception_type=exception_type,
        reason_code=InternshipExpectedDayException.REASON_MEDICAL,
        student_note="Pedido do aluno.",
        status=InternshipExpectedDayException.STATUS_PENDING,
        submitted_by=student,
    )
    return school_year, course, director, student, company, assignment, expected_day, exception


def _mk_scoped_entry_for_existing_scope(*, director, course, school_year, student_suffix="501", curricular_year=3):
    student = User.objects.create_user(
        username=f"stud_existing_{student_suffix}",
        email=f"stud_existing_{student_suffix}@escola.example",
        role="student",
        password="pass",
    )
    profile = StudentProfile.objects.create(user=student, course=course, curso=course.name)
    enrollment = _mk_enrollment(
        profile,
        school_year,
        course,
        curricular_year=curricular_year,
        required_total_minutes=600,
    )
    company = _mk_company(
        f"company_existing_{student_suffix}@company.com",
        str(320000000 + int(student_suffix)),
    )
    internship = Internship.objects.create(
        company=company,
        course=course,
        school_year=school_year,
        title=f"Estágio existente {student_suffix}",
        description="Descrição",
        slots=1,
        location="Cidade Exemplo",
        status=Internship.STATUS_ACTIVE,
        start_date=school_year.starts_on + timedelta(days=10),
        end_date=school_year.starts_on + timedelta(days=40),
        final_start_date=school_year.starts_on + timedelta(days=10),
        final_end_date=school_year.starts_on + timedelta(days=11),
        final_weekdays=["thu", "fri"],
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
            {"weekday": "thu", "expected_hours": 6, "is_active": True},
            {"weekday": "fri", "expected_hours": 6, "is_active": True},
        ],
    )
    assignment = InternshipAssignment.objects.create(
        internship=internship,
        enrollment=enrollment,
        proposed_by=director,
        status=InternshipAssignment.STATUS_ACCEPTED,
    )
    generate_expected_days_for_assignment(assignment, refresh=True)
    entry = InternshipDailyLogEntry.objects.create(
        daily_log=assignment.daily_log,
        assignment=assignment,
        entry_date=internship.start_date,
        hours=6,
        activities_summary="Atividades submetidas",
        observations_by_student="Observações do aluno",
        status=InternshipDailyLogEntry.STATUS_SUBMITTED,
    )
    return student, company, assignment, entry


def _final_evaluation_payload(**overrides):
    payload = {
        "tutor_name": "Tutor Empresa",
        "tutor_phone": "912345678",
        "orientador_name": "Prof. Orientador",
        "attendance_punctuality": 10,
        "interpersonal_relationship": 12,
        "integration_company_culture": 13,
        "initiative": 15,
        "technical_domain": 10,
        "rigor_quality": 11,
        "safety_rules": 12,
        "technical_competences": 13,
        "report": 14,
        "observations": "Observações finais.",
    }
    payload.update(overrides)
    return payload


@pytest.mark.django_db
def test_director_can_list_scoped_submitted_entries():
    school_year, course, director, _student, company, assignment, entry = _mk_scoped_entry(student_suffix="11")
    InternshipDailyLogEvidence.objects.create(
        entry=entry,
        file=SimpleUploadedFile("evidencia.jpg", b"\xff\xd8\xff\xe0valid-jpeg", content_type="image/jpeg"),
        file_type=InternshipDailyLogEvidence.FILE_TYPE_IMAGE,
        uploaded_by=entry.daily_log.student,
    )

    client = APIClient()
    client.force_authenticate(director)
    response = client.get(
        "/api/director/daily-log-entries/",
        {"school_year": school_year.code, "status": "submitted"},
        HTTP_X_ACTING_CONTEXT="director",
    )

    assert response.status_code == status.HTTP_200_OK
    assert response.data["count"] == 1
    item = response.data["results"][0]
    assert str(item["id"]) == str(entry.id)
    assert item["assignment"]["internship_title"] == assignment.internship.title
    assert item["assignment"]["company_name"] == company.legal_name
    assert item["evidence_count"] == 1


@pytest.mark.django_db
def test_director_daily_logs_and_assignments_are_limited_to_curricular_year_scope():
    school_year = SchoolYear.objects.create(
        code="2025/2026-cy-s",
        starts_on=date(2025, 9, 1),
        ends_on=date(2026, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    course = Course.objects.create(name="Informática", code="INFO-CY")
    director = User.objects.create_user(
        username="dir_curricular_scope",
        email="dir_curricular_scope@escola.example",
        role="director",
        password="pass",
    )
    _link_director_to_course(director, school_year, course, curricular_years=[2])
    _student_2, _company_2, assignment_2, entry_2 = _mk_scoped_entry_for_existing_scope(
        director=director,
        course=course,
        school_year=school_year,
        student_suffix="802",
        curricular_year=2,
    )
    _student_3, _company_3, assignment_3, entry_3 = _mk_scoped_entry_for_existing_scope(
        director=director,
        course=course,
        school_year=school_year,
        student_suffix="803",
        curricular_year=3,
    )

    client = APIClient()
    client.force_authenticate(director)

    entries_response = client.get(
        "/api/director/daily-log-entries/",
        {"school_year": school_year.code},
        HTTP_X_ACTING_CONTEXT="director",
    )
    assignments_response = client.get(
        "/api/assignments/",
        {"school_year": school_year.code},
        HTTP_X_ACTING_CONTEXT="director",
    )
    blocked_detail = client.get(
        f"/api/director/assignments/{assignment_3.id}/operational/",
        {"school_year": school_year.code},
        HTTP_X_ACTING_CONTEXT="director",
    )

    assert entries_response.status_code == status.HTTP_200_OK
    assert {str(item["id"]) for item in entries_response.data["results"]} == {str(entry_2.id)}
    assert assignments_response.status_code == status.HTTP_200_OK
    assert {str(item["id"]) for item in assignments_response.data["results"]} == {str(assignment_2.id)}
    assert blocked_detail.status_code == status.HTTP_404_NOT_FOUND
    assert str(entry_3.id) not in {str(item["id"]) for item in entries_response.data["results"]}


@pytest.mark.django_db
def test_director_curricular_year_scope_can_include_multiple_years():
    school_year = SchoolYear.objects.create(
        code="2025/2026-cy-m",
        starts_on=date(2025, 9, 1),
        ends_on=date(2026, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    course = Course.objects.create(name="Informática Multi", code="INFO-MCY")
    director = User.objects.create_user(
        username="dir_curricular_multi",
        email="dir_curricular_multi@escola.example",
        role="director",
        password="pass",
    )
    _link_director_to_course(director, school_year, course, curricular_years=[2, 3])
    _student_2, _company_2, _assignment_2, entry_2 = _mk_scoped_entry_for_existing_scope(
        director=director,
        course=course,
        school_year=school_year,
        student_suffix="812",
        curricular_year=2,
    )
    _student_3, _company_3, _assignment_3, entry_3 = _mk_scoped_entry_for_existing_scope(
        director=director,
        course=course,
        school_year=school_year,
        student_suffix="813",
        curricular_year=3,
    )

    client = APIClient()
    client.force_authenticate(director)
    response = client.get(
        "/api/director/daily-log-entries/",
        {"school_year": school_year.code},
        HTTP_X_ACTING_CONTEXT="director",
    )

    assert response.status_code == status.HTTP_200_OK
    assert {str(item["id"]) for item in response.data["results"]} == {str(entry_2.id), str(entry_3.id)}


@pytest.mark.django_db
def test_empty_curricular_year_scope_keeps_director_course_wide_visibility():
    school_year = SchoolYear.objects.create(
        code="2025/2026-cy-a",
        starts_on=date(2025, 9, 1),
        ends_on=date(2026, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    course = Course.objects.create(name="Informática All", code="INFO-ALLCY")
    director = User.objects.create_user(
        username="dir_curricular_all",
        email="dir_curricular_all@escola.example",
        role="director",
        password="pass",
    )
    _link_director_to_course(director, school_year, course, curricular_years=[2, 3])
    _student_2, _company_2, _assignment_2, entry_2 = _mk_scoped_entry_for_existing_scope(
        director=director,
        course=course,
        school_year=school_year,
        student_suffix="822",
        curricular_year=2,
    )
    _student_3, _company_3, _assignment_3, entry_3 = _mk_scoped_entry_for_existing_scope(
        director=director,
        course=course,
        school_year=school_year,
        student_suffix="823",
        curricular_year=3,
    )

    client = APIClient()
    client.force_authenticate(director)
    response = client.get(
        "/api/director/daily-log-entries/",
        {"school_year": school_year.code},
        HTTP_X_ACTING_CONTEXT="director",
    )

    assert response.status_code == status.HTTP_200_OK
    assert {str(item["id"]) for item in response.data["results"]} == {str(entry_2.id), str(entry_3.id)}


@pytest.mark.django_db
def test_director_daily_log_list_is_isolated_to_effective_school_year():
    active_year = SchoolYear.objects.create(
        code="2025/2026-active",
        starts_on=date(2025, 9, 1),
        ends_on=date(2026, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    previous_year = SchoolYear.objects.create(
        code="2024/2025-closed",
        starts_on=date(2024, 9, 1),
        ends_on=date(2025, 8, 31),
        status=SchoolYear.STATUS_CLOSED,
    )
    course = Course.objects.create(name="Curso Multi Ano", code="MULTI")
    director = User.objects.create_user(
        username="dir_multi_ano",
        email="dir_multi_ano@escola.example",
        role="director",
        password="pass",
    )
    _link_director_to_course(director, active_year, course)
    _link_director_to_course(director, previous_year, course)

    _student_active, _company_active, active_assignment, active_entry = _mk_scoped_entry_for_existing_scope(
        director=director,
        course=course,
        school_year=active_year,
        student_suffix="701",
    )
    _student_previous, _company_previous, previous_assignment, previous_entry = _mk_scoped_entry_for_existing_scope(
        director=director,
        course=course,
        school_year=previous_year,
        student_suffix="702",
    )

    client = APIClient()
    client.force_authenticate(director)

    response = client.get(
        "/api/director/daily-log-entries/",
        HTTP_X_ACTING_CONTEXT="director",
    )

    assert response.status_code == status.HTTP_200_OK
    returned_ids = {str(item["id"]) for item in response.data["results"]}
    assert str(active_entry.id) in returned_ids
    assert str(previous_entry.id) not in returned_ids

    old_year_response = client.get(
        "/api/director/daily-log-entries/",
        {"school_year": previous_year.code},
        HTTP_X_ACTING_CONTEXT="director",
    )

    assert old_year_response.status_code == status.HTTP_200_OK
    old_year_ids = {str(item["id"]) for item in old_year_response.data["results"]}
    assert str(previous_entry.id) in old_year_ids
    assert str(active_entry.id) not in old_year_ids


@pytest.mark.django_db
def test_out_of_scope_director_cannot_see_or_review_entry():
    school_year, course, _director, _student, _company, _assignment, entry = _mk_scoped_entry(student_suffix="12")
    outsider = User.objects.create_user(username="outsider", email="outsider@escola.example", role="director", password="pass")
    other_course = Course.objects.create(name="Outro Curso", code="OTH12")
    _link_director_to_course(outsider, school_year, other_course)

    client = APIClient()
    client.force_authenticate(outsider)

    detail = client.get(f"/api/director/daily-log-entries/{entry.id}/", HTTP_X_ACTING_CONTEXT="director")
    assert detail.status_code == status.HTTP_404_NOT_FOUND

    review = client.post(
        f"/api/director/daily-log-entries/{entry.id}/review/",
        {"decision": "approved"},
        format="json",
        HTTP_X_ACTING_CONTEXT="director",
    )
    # The entry is outside the director's scope, so the scoped queryset hides it
    # and the object lookup returns 404 (not a generic permission denial).
    assert review.status_code == status.HTTP_404_NOT_FOUND


@pytest.mark.django_db
def test_company_cannot_approve_daily_log_entry():
    """A empresa deixou de poder fechar pedagogicamente o sumário.

    Só o Diretor de Curso valida o dia; a empresa apenas sinaliza divergência.
    """
    school_year, _course, _director, _student, company, assignment, entry = _mk_scoped_entry(student_suffix="13")

    client = APIClient()
    client.force_authenticate(company.user)
    response = _company_review(
        client,
        assignment,
        entry,
        {"decision": "approved", "director_feedback": "Horas validadas."},
    )

    assert response.status_code == status.HTTP_403_FORBIDDEN
    entry.refresh_from_db()
    assert entry.status == InternshipDailyLogEntry.STATUS_SUBMITTED
    assert entry.reviewed_by is None


@pytest.mark.django_db
@pytest.mark.parametrize("final_status", [InternshipAssignment.STATUS_COMPLETED, InternshipAssignment.STATUS_CLOSED_EARLY])
def test_company_cannot_review_daily_log_entry_after_formal_assignment_closure(final_status):
    suffix = "1301" if final_status == InternshipAssignment.STATUS_COMPLETED else "1302"
    school_year, _course, _director, _student, company, assignment, entry = _mk_scoped_entry(student_suffix=suffix)
    assignment.status = final_status
    assignment.responded_at = assignment.responded_at or assignment.proposed_at
    if final_status == InternshipAssignment.STATUS_CLOSED_EARLY:
        assignment.closed_early_at = assignment.proposed_at
        assignment.closed_early_reason = "Encerramento antecipado."
        assignment.save(update_fields=["status", "responded_at", "closed_early_at", "closed_early_reason"])
    else:
        assignment.save(update_fields=["status", "responded_at"])

    client = APIClient()
    client.force_authenticate(company.user)
    response = _company_review(
        client,
        assignment,
        entry,
        {"decision": "needs_changes", "director_feedback": "Divergência reportada."},
    )

    assert response.status_code == status.HTTP_409_CONFLICT
    assert "encerramento formal" in str(response.data).lower()


@pytest.mark.django_db
def test_director_daily_log_detail_includes_expected_day_exception_summary():
    school_year, _course, director, _student, _company, assignment, expected_day, exception = _mk_pending_exception(student_suffix="88")
    InternshipExpectedDayExceptionAttachment.objects.create(
        exception=exception,
        file=SimpleUploadedFile("justificacao.pdf", b"%PDF-1.4\n% valid pdf", content_type="application/pdf"),
        uploaded_by=exception.submitted_by,
    )
    entry = assignment.daily_log.entries.get(entry_date=assignment.internship.start_date)

    client = APIClient()
    client.force_authenticate(director)
    response = client.get(
        f"/api/director/daily-log-entries/{entry.id}/",
        HTTP_X_ACTING_CONTEXT="director",
    )

    assert response.status_code == status.HTTP_200_OK
    row = next(item for item in response.data["expected_days"] if item["id"] == expected_day.id)
    assert row["exception"]["id"] == str(exception.id)
    assert row["exception"]["exception_type"] == exception.exception_type
    assert row["exception"]["reason_code"] == exception.reason_code
    assert row["exception"]["status"] == exception.status
    assert row["exception"]["student_note"] == exception.student_note
    assert row["exception"]["director_decision_note"] == exception.director_decision_note
    assert row["exception"]["has_attachments"] is True


@pytest.mark.django_db
def test_director_daily_log_detail_includes_evidence_metadata():
    school_year, _course, director, _student, _company, assignment, entry = _mk_scoped_entry(student_suffix="89")
    evidence = InternshipDailyLogEvidence.objects.create(
        entry=entry,
        file=SimpleUploadedFile("evidencia.jpg", b"\xff\xd8\xff\xe0valid-jpeg", content_type="image/jpeg"),
        file_type=InternshipDailyLogEvidence.FILE_TYPE_IMAGE,
        uploaded_by=entry.daily_log.student,
    )

    client = APIClient()
    client.force_authenticate(director)
    response = client.get(
        f"/api/director/daily-log-entries/{entry.id}/",
        HTTP_X_ACTING_CONTEXT="director",
    )

    assert response.status_code == status.HTTP_200_OK
    assert len(response.data["evidences"]) == 1
    item = response.data["evidences"][0]
    assert str(item["id"]) == str(evidence.id)
    assert item["file_name"]
    assert item["file_url"]


@pytest.mark.django_db
def test_director_assignment_list_reflects_daily_log_approved_minutes():
    school_year, _course, director, _student, company, assignment, entry = _mk_scoped_entry(student_suffix="131")

    client = APIClient()
    client.force_authenticate(director)
    review = client.post(
        f"/api/director/daily-log-entries/{entry.id}/review/",
        {"decision": "approved", "director_feedback": "Horas validadas."},
        format="json",
        HTTP_X_ACTING_CONTEXT="director",
    )
    assert review.status_code == status.HTTP_200_OK

    response = client.get(
        "/api/assignments/",
        {"school_year": school_year.code, "student_id": assignment.enrollment.student_profile.user_id},
        HTTP_X_ACTING_CONTEXT="director",
    )

    assert response.status_code == status.HTTP_200_OK
    assert response.data["count"] == 1
    assert response.data["results"][0]["approved_minutes"] == 360


@pytest.mark.django_db
def test_director_can_retrieve_assignment_operational_detail():
    school_year, _course, director, student, company, assignment, entry = _mk_scoped_entry(student_suffix="132")

    client = APIClient()
    client.force_authenticate(director)
    response = client.get(
        f"/api/director/assignments/{assignment.id}/operational/",
        HTTP_X_ACTING_CONTEXT="director",
    )

    assert response.status_code == status.HTTP_200_OK
    assert str(response.data["id"]) == str(assignment.id)
    assert response.data["student_summary"]["id"] == student.id
    assert response.data["student_summary"]["full_name"]
    assert response.data["company_summary"]["name"] == company.legal_name
    assert response.data["internship_summary"]["title"] == assignment.internship.title
    assert len(response.data["expected_days"]) >= 1
    assert response.data["final_evaluation_summary"] is None


@pytest.mark.django_db
def test_director_assignment_operational_detail_requires_matching_school_year_context():
    active_year = SchoolYear.objects.create(
        code="2025/2026-opa",
        starts_on=date(2025, 9, 1),
        ends_on=date(2026, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    previous_year = SchoolYear.objects.create(
        code="2024/2025-opc",
        starts_on=date(2024, 9, 1),
        ends_on=date(2025, 8, 31),
        status=SchoolYear.STATUS_CLOSED,
    )
    course = Course.objects.create(name="Curso Operacional", code="OPMULTI")
    director = User.objects.create_user(
        username="dir_operational_multi",
        email="dir_operational_multi@escola.example",
        role="director",
        password="pass",
    )
    _link_director_to_course(director, active_year, course)
    _link_director_to_course(director, previous_year, course)

    _student_active, _company_active, active_assignment, _active_entry = _mk_scoped_entry_for_existing_scope(
        director=director,
        course=course,
        school_year=active_year,
        student_suffix="711",
    )
    _student_previous, _company_previous, previous_assignment, _previous_entry = _mk_scoped_entry_for_existing_scope(
        director=director,
        course=course,
        school_year=previous_year,
        student_suffix="712",
    )

    client = APIClient()
    client.force_authenticate(director)

    blocked = client.get(
        f"/api/director/assignments/{previous_assignment.id}/operational/",
        HTTP_X_ACTING_CONTEXT="director",
    )
    assert blocked.status_code == status.HTTP_404_NOT_FOUND

    allowed = client.get(
        f"/api/director/assignments/{previous_assignment.id}/operational/",
        {"school_year": previous_year.code},
        HTTP_X_ACTING_CONTEXT="director",
    )
    assert allowed.status_code == status.HTTP_200_OK
    assert str(allowed.data["id"]) == str(previous_assignment.id)

    active = client.get(
        f"/api/director/assignments/{active_assignment.id}/operational/",
        HTTP_X_ACTING_CONTEXT="director",
    )
    assert active.status_code == status.HTTP_200_OK


@pytest.mark.django_db
def test_out_of_scope_director_cannot_retrieve_assignment_operational_detail():
    school_year, _course, _director, _student, _company, assignment, _entry = _mk_scoped_entry(student_suffix="133")
    outsider = User.objects.create_user(
        username="outsider_assignment_operational",
        email="outsider_assignment_operational@escola.example",
        role="director",
        password="pass",
    )
    other_course = Course.objects.create(name="Outro Curso AO", code="OTHAO")
    _link_director_to_course(outsider, school_year, other_course)

    client = APIClient()
    client.force_authenticate(outsider)
    response = client.get(
        f"/api/director/assignments/{assignment.id}/operational/",
        HTTP_X_ACTING_CONTEXT="director",
    )

    assert response.status_code == status.HTTP_404_NOT_FOUND


@pytest.mark.django_db
def test_director_assignment_operational_detail_returns_expected_days_even_without_daily_log_entries():
    school_year, _course, director, _student, _company, assignment, entry = _mk_scoped_entry(student_suffix="134")
    expected_day_count = assignment.expected_log_days.count()
    entry.delete()

    client = APIClient()
    client.force_authenticate(director)
    response = client.get(
        f"/api/director/assignments/{assignment.id}/operational/",
        HTTP_X_ACTING_CONTEXT="director",
    )

    assert response.status_code == status.HTTP_200_OK
    assert response.data["daily_log_summary"]["submitted_hours"] == 0
    assert response.data["daily_log_summary"]["total_required_hours"] == 10
    assert response.data["daily_log_summary"]["approved_hours"] == 0
    assert response.data["daily_log_summary"]["pending_hours"] == 0
    assert response.data["daily_log_summary"]["remaining_hours"] == 10
    assert response.data["daily_log_summary"]["execution_percentage"] == 0
    assert "missing_expected_days_count" in response.data["daily_log_summary"]
    assert len(response.data["expected_days"]) == expected_day_count


@pytest.mark.django_db
def test_director_assignment_operational_detail_includes_linked_entry_and_exception_summary():
    school_year, _course, director, student, _company, assignment, expected_day, exception = _mk_pending_exception(student_suffix="135")
    InternshipExpectedDayExceptionAttachment.objects.create(
        exception=exception,
        file=SimpleUploadedFile("justificacao.pdf", b"%PDF-1.4\n% valid pdf", content_type="application/pdf"),
        uploaded_by=student,
    )
    entry = assignment.daily_log.entries.get(entry_date=assignment.internship.start_date)
    InternshipDailyLogEvidence.objects.create(
        entry=entry,
        file=SimpleUploadedFile("evidencia.jpg", b"\xff\xd8\xff\xe0valid-jpeg", content_type="image/jpeg"),
        file_type=InternshipDailyLogEvidence.FILE_TYPE_IMAGE,
        uploaded_by=entry.daily_log.student,
    )

    client = APIClient()
    client.force_authenticate(director)
    response = client.get(
        f"/api/director/assignments/{assignment.id}/operational/",
        HTTP_X_ACTING_CONTEXT="director",
    )

    assert response.status_code == status.HTTP_200_OK
    entry_row = next(item for item in response.data["expected_days"] if item["entry_id"] == entry.id)
    assert entry_row["entry"]["id"] == entry.id
    assert entry_row["entry"]["status"] == entry.status
    assert entry_row["entry"]["evidence_count"] == 1

    exception_row = next(item for item in response.data["expected_days"] if item["id"] == expected_day.id)
    assert exception_row["exception"]["id"] == str(exception.id)
    assert exception_row["exception"]["status"] == exception.status
    assert exception_row["exception"]["has_attachments"] is True


@pytest.mark.django_db
def test_director_assignment_operational_detail_includes_final_evaluation_summary_when_it_exists():
    school_year, _course, director, _student, _company, assignment, _entry = _mk_scoped_entry(student_suffix="1351")
    assignment.status = InternshipAssignment.STATUS_COMPLETED
    assignment.save(update_fields=["status"])
    InternshipFinalEvaluation.objects.create(
        assignment=assignment,
        status=InternshipFinalEvaluation.STATUS_SUBMITTED_BY_COMPANY,
        company_submitted_at=timezone.now(),
        **_final_evaluation_payload(),
    )

    client = APIClient()
    client.force_authenticate(director)
    response = client.get(
        f"/api/director/assignments/{assignment.id}/operational/",
        HTTP_X_ACTING_CONTEXT="director",
    )

    assert response.status_code == status.HTTP_200_OK
    assert response.data["final_evaluation_summary"] == {
        "status": InternshipFinalEvaluation.STATUS_SUBMITTED_BY_COMPANY,
        "final_grade": "12.20",
        "company_submitted_at": response.data["final_evaluation_summary"]["company_submitted_at"],
        "reviewed_at": None,
        "finalized_at": None,
    }


@pytest.mark.django_db
def test_in_scope_director_can_fetch_submitted_final_evaluation():
    school_year, _course, director, _student, _company, assignment, _entry = _mk_scoped_entry(student_suffix="136")
    assignment.status = InternshipAssignment.STATUS_COMPLETED
    assignment.save(update_fields=["status"])
    evaluation = InternshipFinalEvaluation.objects.create(
        assignment=assignment,
        status=InternshipFinalEvaluation.STATUS_SUBMITTED_BY_COMPANY,
        company_submitted_at=timezone.now(),
        **_final_evaluation_payload(),
    )

    client = APIClient()
    client.force_authenticate(director)
    response = client.get(
        f"/api/director/assignments/{assignment.id}/final-evaluation/",
        HTTP_X_ACTING_CONTEXT="director",
    )

    assert response.status_code == status.HTTP_200_OK
    assert response.data["id"] == str(evaluation.id)
    assert response.data["status"] == InternshipFinalEvaluation.STATUS_SUBMITTED_BY_COMPANY
    assert response.data["tutor_name"] == "Tutor Empresa"
    assert response.data["attitudes_weight_used"] == "0.4000"
    assert response.data["knowledge_capabilities_weight_used"] == "0.6000"
    assert response.data["attitudes_average"] == "12.50"
    assert response.data["knowledge_capabilities_average"] == "12.00"
    assert response.data["final_grade"] == "12.20"
    assert response.data["company_submitted_at"] is not None


@pytest.mark.django_db
def test_out_of_scope_director_cannot_fetch_final_evaluation():
    school_year, course, _director, _student, _company, assignment, _entry = _mk_scoped_entry(student_suffix="137")
    assignment.status = InternshipAssignment.STATUS_COMPLETED
    assignment.save(update_fields=["status"])
    InternshipFinalEvaluation.objects.create(
        assignment=assignment,
        status=InternshipFinalEvaluation.STATUS_SUBMITTED_BY_COMPANY,
        company_submitted_at=timezone.now(),
        **_final_evaluation_payload(),
    )
    outsider = User.objects.create_user(
        username="outsider_final_eval_detail",
        email="outsider_final_eval_detail@escola.example",
        role="director",
        password="pass",
    )
    other_course = Course.objects.create(name="Outro Curso FE", code="OTHFE")
    _link_director_to_course(outsider, school_year, other_course)

    client = APIClient()
    client.force_authenticate(outsider)
    response = client.get(
        f"/api/director/assignments/{assignment.id}/final-evaluation/",
        HTTP_X_ACTING_CONTEXT="director",
    )

    assert response.status_code == status.HTTP_404_NOT_FOUND


@pytest.mark.django_db
def test_director_can_validate_when_status_is_submitted_by_company():
    school_year, _course, director, _student, _company, assignment, _entry = _mk_scoped_entry(student_suffix="138")
    assignment.status = InternshipAssignment.STATUS_COMPLETED
    assignment.save(update_fields=["status"])
    evaluation = InternshipFinalEvaluation.objects.create(
        assignment=assignment,
        status=InternshipFinalEvaluation.STATUS_SUBMITTED_BY_COMPANY,
        company_submitted_at=timezone.now(),
        **_final_evaluation_payload(),
    )

    client = APIClient()
    client.force_authenticate(director)
    response = client.post(
        f"/api/director/assignments/{assignment.id}/final-evaluation/validate/",
        {},
        format="json",
        HTTP_X_ACTING_CONTEXT="director",
    )

    assert response.status_code == status.HTTP_200_OK
    evaluation.refresh_from_db()
    assert evaluation.status == InternshipFinalEvaluation.STATUS_FINALIZED


@pytest.mark.django_db
def test_validate_sets_status_to_finalized():
    school_year, _course, director, _student, _company, assignment, _entry = _mk_scoped_entry(student_suffix="139")
    assignment.status = InternshipAssignment.STATUS_COMPLETED
    assignment.save(update_fields=["status"])
    evaluation = InternshipFinalEvaluation.objects.create(
        assignment=assignment,
        status=InternshipFinalEvaluation.STATUS_SUBMITTED_BY_COMPANY,
        company_submitted_at=timezone.now(),
        **_final_evaluation_payload(),
    )

    client = APIClient()
    client.force_authenticate(director)
    response = client.post(
        f"/api/director/assignments/{assignment.id}/final-evaluation/validate/",
        {},
        format="json",
        HTTP_X_ACTING_CONTEXT="director",
    )

    assert response.status_code == status.HTTP_200_OK
    evaluation.refresh_from_db()
    assert evaluation.status == InternshipFinalEvaluation.STATUS_FINALIZED
    assert response.data["status"] == InternshipFinalEvaluation.STATUS_FINALIZED


@pytest.mark.django_db
def test_validate_sets_reviewed_by_reviewed_at_and_finalized_at():
    school_year, _course, director, _student, _company, assignment, _entry = _mk_scoped_entry(student_suffix="140")
    assignment.status = InternshipAssignment.STATUS_COMPLETED
    assignment.save(update_fields=["status"])
    evaluation = InternshipFinalEvaluation.objects.create(
        assignment=assignment,
        status=InternshipFinalEvaluation.STATUS_SUBMITTED_BY_COMPANY,
        company_submitted_at=timezone.now(),
        **_final_evaluation_payload(),
    )

    client = APIClient()
    client.force_authenticate(director)
    response = client.post(
        f"/api/director/assignments/{assignment.id}/final-evaluation/validate/",
        {},
        format="json",
        HTTP_X_ACTING_CONTEXT="director",
    )

    assert response.status_code == status.HTTP_200_OK
    evaluation.refresh_from_db()
    assert evaluation.reviewed_by_id == director.id
    assert evaluation.reviewed_at is not None
    assert evaluation.finalized_at is not None
    assert response.data["reviewed_at"] is not None
    assert response.data["finalized_at"] is not None


@pytest.mark.django_db
def test_director_cannot_validate_if_final_evaluation_does_not_exist():
    school_year, _course, director, _student, _company, assignment, _entry = _mk_scoped_entry(student_suffix="143")
    assignment.status = InternshipAssignment.STATUS_COMPLETED
    assignment.save(update_fields=["status"])

    client = APIClient()
    client.force_authenticate(director)
    response = client.post(
        f"/api/director/assignments/{assignment.id}/final-evaluation/validate/",
        {},
        format="json",
        HTTP_X_ACTING_CONTEXT="director",
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert response.data["error"]["fields"]["final_evaluation"] == [
        "Ainda não existe uma avaliação final para esta atribuição."
    ]


@pytest.mark.django_db
def test_director_cannot_validate_if_final_evaluation_is_still_draft():
    school_year, _course, director, _student, _company, assignment, _entry = _mk_scoped_entry(student_suffix="145")
    assignment.status = InternshipAssignment.STATUS_COMPLETED
    assignment.save(update_fields=["status"])
    evaluation = InternshipFinalEvaluation.objects.create(
        assignment=assignment,
        status=InternshipFinalEvaluation.STATUS_DRAFT,
        **_final_evaluation_payload(),
    )

    client = APIClient()
    client.force_authenticate(director)
    response = client.post(
        f"/api/director/assignments/{assignment.id}/final-evaluation/validate/",
        {},
        format="json",
        HTTP_X_ACTING_CONTEXT="director",
    )

    assert response.status_code == status.HTTP_409_CONFLICT
    evaluation.refresh_from_db()
    assert evaluation.status == InternshipFinalEvaluation.STATUS_DRAFT


@pytest.mark.django_db
def test_director_cannot_validate_already_finalized_evaluation():
    school_year, _course, director, _student, _company, assignment, _entry = _mk_scoped_entry(student_suffix="146")
    assignment.status = InternshipAssignment.STATUS_COMPLETED
    assignment.save(update_fields=["status"])
    evaluation = InternshipFinalEvaluation.objects.create(
        assignment=assignment,
        status=InternshipFinalEvaluation.STATUS_FINALIZED,
        company_submitted_at=timezone.now(),
        finalized_at=timezone.now(),
        **_final_evaluation_payload(),
    )

    client = APIClient()
    client.force_authenticate(director)
    response = client.post(
        f"/api/director/assignments/{assignment.id}/final-evaluation/validate/",
        {},
        format="json",
        HTTP_X_ACTING_CONTEXT="director",
    )

    assert response.status_code == status.HTTP_409_CONFLICT
    evaluation.refresh_from_db()
    assert evaluation.status == InternshipFinalEvaluation.STATUS_FINALIZED


@pytest.mark.django_db
def test_director_final_evaluation_detail_and_validate_respect_school_year_context():
    active_year = SchoolYear.objects.create(
        code="2025/2026-fea",
        starts_on=date(2025, 9, 1),
        ends_on=date(2026, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    previous_year = SchoolYear.objects.create(
        code="2024/2025-fep",
        starts_on=date(2024, 9, 1),
        ends_on=date(2025, 8, 31),
        status=SchoolYear.STATUS_CLOSED,
    )
    course = Course.objects.create(name="Curso Final Eval", code="FINALEV")
    director = User.objects.create_user(
        username="dir_final_eval_multi",
        email="dir_final_eval_multi@escola.example",
        role="director",
        password="pass",
    )
    _link_director_to_course(director, active_year, course)
    _link_director_to_course(director, previous_year, course)

    _student_active, _company_active, active_assignment, _active_entry = _mk_scoped_entry_for_existing_scope(
        director=director,
        course=course,
        school_year=active_year,
        student_suffix="721",
    )
    _student_previous, _company_previous, previous_assignment, _previous_entry = _mk_scoped_entry_for_existing_scope(
        director=director,
        course=course,
        school_year=previous_year,
        student_suffix="722",
    )
    active_assignment.status = InternshipAssignment.STATUS_COMPLETED
    active_assignment.save(update_fields=["status"])
    previous_assignment.status = InternshipAssignment.STATUS_COMPLETED
    previous_assignment.save(update_fields=["status"])
    InternshipFinalEvaluation.objects.create(
        assignment=active_assignment,
        status=InternshipFinalEvaluation.STATUS_SUBMITTED_BY_COMPANY,
        company_submitted_at=timezone.now(),
        **_final_evaluation_payload(),
    )
    previous_evaluation = InternshipFinalEvaluation.objects.create(
        assignment=previous_assignment,
        status=InternshipFinalEvaluation.STATUS_SUBMITTED_BY_COMPANY,
        company_submitted_at=timezone.now(),
        **_final_evaluation_payload(),
    )

    client = APIClient()
    client.force_authenticate(director)

    blocked_detail = client.get(
        f"/api/director/assignments/{previous_assignment.id}/final-evaluation/",
        HTTP_X_ACTING_CONTEXT="director",
    )
    assert blocked_detail.status_code == status.HTTP_404_NOT_FOUND

    allowed_detail = client.get(
        f"/api/director/assignments/{previous_assignment.id}/final-evaluation/",
        {"school_year": previous_year.code},
        HTTP_X_ACTING_CONTEXT="director",
    )
    assert allowed_detail.status_code == status.HTTP_200_OK
    assert allowed_detail.data["id"] == str(previous_evaluation.id)

    blocked_validate = client.post(
        f"/api/director/assignments/{previous_assignment.id}/final-evaluation/validate/",
        {},
        format="json",
        HTTP_X_ACTING_CONTEXT="director",
    )
    assert blocked_validate.status_code == status.HTTP_404_NOT_FOUND

    allowed_validate = client.post(
        f"/api/director/assignments/{previous_assignment.id}/final-evaluation/validate/?school_year={previous_year.code}",
        {},
        format="json",
        HTTP_X_ACTING_CONTEXT="director",
    )
    assert allowed_validate.status_code == status.HTTP_200_OK
    previous_evaluation.refresh_from_db()
    assert previous_evaluation.status == InternshipFinalEvaluation.STATUS_FINALIZED


@pytest.mark.django_db
def test_company_review_needs_changes_works_without_tutor():
    school_year, _course, director, _student, company, assignment, entry = _mk_scoped_entry(student_suffix="14")

    client = APIClient()
    client.force_authenticate(company.user)
    response = _company_review(
        client,
        assignment,
        entry,
        {"decision": "needs_changes", "director_feedback": "Detalhar melhor as tarefas."},
    )

    assert response.status_code == status.HTTP_200_OK
    entry.refresh_from_db()
    assignment.daily_log.refresh_from_db()
    assert entry.status == InternshipDailyLogEntry.STATUS_NEEDS_CHANGES
    assert entry.director_feedback == "Detalhar melhor as tarefas."
    assert assignment.daily_log.approved_hours == 0
    assert response.data["reviewed_by"]["id"] == company.user.id
    assert response.data["reviewed_by_role"] == "company"
    assert response.data["has_director_feedback"] is True
    note = Notification.objects.get(type="daily_log_rejected")
    assert note.recipient == _student
    assert note.link == "/student/daily-log"
    assert note.metadata.items() >= {
        "assignment_id": str(assignment.id),
        "daily_log_id": str(assignment.daily_log.id),
        "entry_id": str(entry.id),
    }.items()
    assert Notification.objects.filter(recipient=director, type="daily_log_rejected").count() == 0


@pytest.mark.django_db
def test_resubmitting_rejected_daily_log_cleans_only_matching_notification():
    _school_year, _course, _director, student, company, assignment, first_entry = _mk_scoped_entry(student_suffix="142")
    second_entry = InternshipDailyLogEntry.objects.create(
        daily_log=assignment.daily_log,
        assignment=assignment,
        entry_date=assignment.internship.start_date + timedelta(days=1),
        hours=4,
        activities_summary="Segundo registo submetido",
        observations_by_student="Observações",
        status=InternshipDailyLogEntry.STATUS_SUBMITTED,
    )
    company_client = APIClient()
    company_client.force_authenticate(company.user)
    for entry in [first_entry, second_entry]:
        response = _company_review(
            company_client,
            assignment,
            entry,
            {"decision": "needs_changes", "director_feedback": "Corrigir."},
        )
        assert response.status_code == status.HTTP_200_OK

    assert Notification.objects.filter(recipient=student, type="daily_log_rejected", is_read=False).count() == 2

    student_client = APIClient()
    student_client.force_authenticate(student)
    response = student_client.patch(
        f"/api/daily-log-entries/{first_entry.id}/",
        {"activities_summary": "Primeiro registo corrigido", "status": InternshipDailyLogEntry.STATUS_SUBMITTED},
        format="json",
    )

    assert response.status_code == status.HTTP_200_OK
    first_note = Notification.objects.get(type="daily_log_rejected", metadata__entry_id=str(first_entry.id))
    second_note = Notification.objects.get(type="daily_log_rejected", metadata__entry_id=str(second_entry.id))
    assert first_note.is_read is True
    assert first_note.read_at is not None
    assert second_note.is_read is False


@pytest.mark.django_db
def test_director_can_bulk_approve_submitted_entries():
    school_year, _course, director, _student, _company, assignment, first_entry = _mk_scoped_entry(student_suffix="141")
    second_entry = InternshipDailyLogEntry.objects.create(
        daily_log=assignment.daily_log,
        assignment=assignment,
        entry_date=assignment.internship.start_date + timedelta(days=1),
        hours=4,
        activities_summary="Segundo registo submetido",
        observations_by_student="Observações",
        status=InternshipDailyLogEntry.STATUS_SUBMITTED,
    )

    client = APIClient()
    client.force_authenticate(director)
    response = client.post(
        "/api/director/daily-log-entries/bulk-review/",
        {
            "entry_ids": [first_entry.id, second_entry.id],
            "decision": "approved",
        },
        format="json",
        HTTP_X_ACTING_CONTEXT="director",
    )

    assert response.status_code == status.HTTP_200_OK
    assert response.data["reviewed_count"] == 2
    first_entry.refresh_from_db()
    second_entry.refresh_from_db()
    assert first_entry.status == InternshipDailyLogEntry.STATUS_APPROVED
    assert second_entry.status == InternshipDailyLogEntry.STATUS_APPROVED
    assert first_entry.reviewed_by == director
    assert second_entry.reviewed_by == director


@pytest.mark.django_db
def test_director_bulk_review_rejects_out_of_scope_entries():
    school_year, _course, director, _student, _company, _assignment, _entry = _mk_scoped_entry(student_suffix="142")
    _other_year, _other_course, _other_director, _other_student, _other_company, _other_assignment, outsider_entry = _mk_scoped_entry(
        course_code="OUT",
        student_suffix="143",
        school_year_status=SchoolYear.STATUS_CLOSED,
    )

    client = APIClient()
    client.force_authenticate(director)
    response = client.post(
        "/api/director/daily-log-entries/bulk-review/",
        {
            "entry_ids": [outsider_entry.id],
            "decision": "approved",
        },
        format="json",
        HTTP_X_ACTING_CONTEXT="director",
    )

    # The out-of-scope entry is filtered out of the director's scoped queryset,
    # so the bulk action rejects the payload as out of scope (400).
    assert response.status_code == status.HTTP_400_BAD_REQUEST
    outsider_entry.refresh_from_db()
    assert outsider_entry.status == InternshipDailyLogEntry.STATUS_SUBMITTED


@pytest.mark.django_db
def test_director_bulk_review_fails_safely_when_one_entry_is_not_submitted():
    school_year, _course, director, _student, _company, assignment, first_entry = _mk_scoped_entry(student_suffix="144")
    second_entry = InternshipDailyLogEntry.objects.create(
        daily_log=assignment.daily_log,
        assignment=assignment,
        entry_date=assignment.internship.start_date + timedelta(days=1),
        hours=4,
        activities_summary="Segundo registo",
        status=InternshipDailyLogEntry.STATUS_APPROVED,
        reviewed_by=director,
    )

    client = APIClient()
    client.force_authenticate(director)
    response = client.post(
        "/api/director/daily-log-entries/bulk-review/",
        {
            "entry_ids": [first_entry.id, second_entry.id],
            "decision": "approved",
        },
        format="json",
        HTTP_X_ACTING_CONTEXT="director",
    )

    assert response.status_code == status.HTTP_409_CONFLICT
    first_entry.refresh_from_db()
    second_entry.refresh_from_db()
    assert first_entry.status == InternshipDailyLogEntry.STATUS_SUBMITTED
    assert second_entry.status == InternshipDailyLogEntry.STATUS_APPROVED


@pytest.mark.django_db
def test_needs_changes_without_feedback_fails():
    school_year, _course, _director, _student, company, assignment, entry = _mk_scoped_entry(student_suffix="15")

    client = APIClient()
    client.force_authenticate(company.user)
    response = _company_review(
        client,
        assignment,
        entry,
        {"decision": "needs_changes"},
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert "director_feedback" in response.data.get("error", {}).get("fields", {})


@pytest.mark.django_db
def test_director_cannot_review_draft_or_already_approved_entry():
    school_year, _course, director, _student, _company, assignment, entry = _mk_scoped_entry(student_suffix="16")
    entry.status = InternshipDailyLogEntry.STATUS_DRAFT
    entry.save()

    client = APIClient()
    client.force_authenticate(director)

    def _director_review():
        return client.post(
            f"/api/director/daily-log-entries/{entry.id}/review/",
            {"decision": "approved", "director_feedback": "Validado."},
            format="json",
            HTTP_X_ACTING_CONTEXT="director",
        )

    draft_response = _director_review()
    assert draft_response.status_code == status.HTTP_409_CONFLICT

    entry.status = InternshipDailyLogEntry.STATUS_SUBMITTED
    entry.save()
    first = _director_review()
    assert first.status_code == status.HTTP_200_OK

    approved_response = _director_review()
    assert approved_response.status_code == status.HTTP_409_CONFLICT


def _director_approve_entry(client, entry):
    return client.post(
        f"/api/director/daily-log-entries/{entry.id}/review/",
        {"decision": "approved", "director_feedback": "Validado."},
        format="json",
        HTTP_X_ACTING_CONTEXT="director",
    )


@pytest.mark.django_db
def test_director_can_reopen_validated_entry_and_day_stops_counting():
    school_year, _course, director, _student, _company, assignment, entry = _mk_scoped_entry(student_suffix="161")

    client = APIClient()
    client.force_authenticate(director)
    assert _director_approve_entry(client, entry).status_code == status.HTTP_200_OK

    entry.refresh_from_db()
    assert entry.status == InternshipDailyLogEntry.STATUS_APPROVED
    expected_day = assignment.expected_log_days.get(expected_date=entry.entry_date)
    assert expected_day.status == InternshipExpectedLogDay.STATUS_APPROVED

    response = client.post(
        f"/api/director/daily-log-entries/{entry.id}/reopen/",
        {"reason": "Empresa reportou ausência neste dia.", "divergence_origin": "company_reported_absence"},
        format="json",
        HTTP_X_ACTING_CONTEXT="director",
    )

    assert response.status_code == status.HTTP_200_OK
    entry.refresh_from_db()
    assert entry.status == InternshipDailyLogEntry.STATUS_REOPENED
    assert entry.reviewed_by == director
    assert entry.director_feedback == "Empresa reportou ausência neste dia."

    # The day no longer counts as fulfilled: the expected day drops from APPROVED.
    expected_day.refresh_from_db()
    assert expected_day.status == InternshipExpectedLogDay.STATUS_SUBMITTED

    event = DomainEvent.objects.filter(
        event_type="daily_log_entry_reopened", entity_id=str(entry.pk)
    ).latest("id")
    assert event.actor == director
    assert event.metadata["previous_status"] == InternshipDailyLogEntry.STATUS_APPROVED
    assert event.metadata["new_status"] == InternshipDailyLogEntry.STATUS_REOPENED
    assert event.metadata["reason"] == "Empresa reportou ausência neste dia."
    assert event.metadata["divergence_origin"] == "company_reported_absence"

    # A dedicated reopen-history row records the audited transition.
    history = entry.reopen_history.get()
    assert history.reopened_by == director
    assert history.previous_status == InternshipDailyLogEntry.STATUS_APPROVED
    assert history.new_status == InternshipDailyLogEntry.STATUS_REOPENED
    assert history.reason == "Empresa reportou ausência neste dia."
    assert history.divergence_origin == "company_reported_absence"


@pytest.mark.django_db
def test_director_reopen_requires_reason():
    school_year, _course, director, _student, _company, assignment, entry = _mk_scoped_entry(student_suffix="162")

    client = APIClient()
    client.force_authenticate(director)
    assert _director_approve_entry(client, entry).status_code == status.HTTP_200_OK

    response = client.post(
        f"/api/director/daily-log-entries/{entry.id}/reopen/",
        {"reason": "   "},
        format="json",
        HTTP_X_ACTING_CONTEXT="director",
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    entry.refresh_from_db()
    assert entry.status == InternshipDailyLogEntry.STATUS_APPROVED


@pytest.mark.django_db
def test_director_cannot_reopen_non_approved_entry():
    school_year, _course, director, _student, _company, assignment, entry = _mk_scoped_entry(student_suffix="163")

    client = APIClient()
    client.force_authenticate(director)
    response = client.post(
        f"/api/director/daily-log-entries/{entry.id}/reopen/",
        {"reason": "Tentativa indevida."},
        format="json",
        HTTP_X_ACTING_CONTEXT="director",
    )

    assert response.status_code == status.HTTP_409_CONFLICT
    entry.refresh_from_db()
    assert entry.status == InternshipDailyLogEntry.STATUS_SUBMITTED


@pytest.mark.django_db
def test_company_can_confirm_attendance_present_without_touching_pedagogical_status():
    _school_year, _course, _director, _student, company, assignment, entry = _mk_scoped_entry(student_suffix="171")

    client = APIClient()
    client.force_authenticate(company.user)
    response = _company_confirm_attendance(
        client, assignment, entry, {"attendance": "present"}
    )

    assert response.status_code == status.HTTP_200_OK
    entry.refresh_from_db()
    assert entry.attendance_status == InternshipDailyLogEntry.ATTENDANCE_PRESENT
    assert entry.attendance_confirmed_by == company.user
    assert entry.attendance_confirmed_at is not None
    # Attendance is independent from the pedagogical status.
    assert entry.status == InternshipDailyLogEntry.STATUS_SUBMITTED


@pytest.mark.django_db
def test_company_confirm_absence_marks_day_missing_and_notifies_director():
    _school_year, _course, director, _student, company, assignment, entry = _mk_scoped_entry(student_suffix="172")
    expected_day = assignment.expected_log_days.get(expected_date=entry.entry_date)

    client = APIClient()
    client.force_authenticate(company.user)
    response = _company_confirm_attendance(
        client, assignment, entry, {"attendance": "absent", "note": "Não compareceu."}
    )

    assert response.status_code == status.HTTP_200_OK
    entry.refresh_from_db()
    assert entry.attendance_status == InternshipDailyLogEntry.ATTENDANCE_ABSENT
    assert entry.attendance_note == "Não compareceu."

    # The day stops counting and surfaces as a falta.
    expected_day.refresh_from_db()
    assert expected_day.status == InternshipExpectedLogDay.STATUS_MISSING
    assert Notification.objects.filter(
        recipient=director, type="pending_daily_log_review"
    ).exists()


@pytest.mark.django_db
def test_company_confirm_absence_requires_note():
    _school_year, _course, _director, _student, company, assignment, entry = _mk_scoped_entry(student_suffix="173")

    client = APIClient()
    client.force_authenticate(company.user)
    response = _company_confirm_attendance(
        client, assignment, entry, {"attendance": "absent"}
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    entry.refresh_from_db()
    assert entry.attendance_status == InternshipDailyLogEntry.ATTENDANCE_PENDING


@pytest.mark.django_db
def test_student_can_resubmit_a_reopened_entry():
    _school_year, _course, director, student, _company, assignment, entry = _mk_scoped_entry(student_suffix="174")

    director_client = APIClient()
    director_client.force_authenticate(director)
    assert _director_approve_entry(director_client, entry).status_code == status.HTTP_200_OK
    reopen = director_client.post(
        f"/api/director/daily-log-entries/{entry.id}/reopen/",
        {"reason": "Corrigir o sumário."},
        format="json",
        HTTP_X_ACTING_CONTEXT="director",
    )
    assert reopen.status_code == status.HTTP_200_OK
    entry.refresh_from_db()
    assert entry.status == InternshipDailyLogEntry.STATUS_REOPENED

    student_client = APIClient()
    student_client.force_authenticate(student)
    patch = student_client.patch(
        f"/api/daily-log-entries/{entry.id}/",
        {"activities_summary": "Sumário corrigido", "status": "submitted"},
        format="json",
    )
    assert patch.status_code == status.HTTP_200_OK
    entry.refresh_from_db()
    assert entry.status == InternshipDailyLogEntry.STATUS_SUBMITTED


@pytest.mark.django_db
def test_company_divergence_notifies_director():
    _school_year, _course, director, _student, company, assignment, entry = _mk_scoped_entry(student_suffix="164")

    client = APIClient()
    client.force_authenticate(company.user)
    response = _company_review(
        client,
        assignment,
        entry,
        {"decision": "needs_changes", "director_feedback": "Aluno não compareceu."},
    )

    assert response.status_code == status.HTTP_200_OK
    entry.refresh_from_db()
    assert entry.status == InternshipDailyLogEntry.STATUS_NEEDS_CHANGES
    assert Notification.objects.filter(
        recipient=director, type="pending_daily_log_review"
    ).exists()


@pytest.mark.django_db
def test_director_daily_log_summary_counts_submitted_and_recent():
    school_year, _course, director, _student, _company, assignment, submitted_entry = _mk_scoped_entry(student_suffix="17")
    approved_entry = InternshipDailyLogEntry.objects.create(
        daily_log=assignment.daily_log,
        assignment=assignment,
        entry_date=assignment.internship.start_date + timedelta(days=1),
        hours=4,
        activities_summary="Registo aprovado",
        status=InternshipDailyLogEntry.STATUS_APPROVED,
        reviewed_by=director,
    )
    approved_entry.status = InternshipDailyLogEntry.STATUS_APPROVED
    approved_entry.reviewed_at = approved_entry.updated_at
    approved_entry.reviewed_by = director
    approved_entry.save()

    client = APIClient()
    client.force_authenticate(director)
    response = client.get(
        "/api/director/daily-log-entries/summary/",
        {"school_year": school_year.code},
        HTTP_X_ACTING_CONTEXT="director",
    )

    assert response.status_code == status.HTTP_200_OK
    assert response.data["submitted_count"] == 1
    assert "needs_changes_count" in response.data
    assert "approved_recent_count" in response.data


@pytest.mark.django_db
def test_director_daily_log_summary_reuses_same_scope_as_list_for_in_scope_director():
    school_year, _course, director, _student, _company, _assignment, _entry = _mk_scoped_entry(student_suffix="18")

    client = APIClient()
    client.force_authenticate(director)

    list_response = client.get(
        "/api/director/daily-log-entries/",
        {"school_year": school_year.code, "status": "submitted"},
        HTTP_X_ACTING_CONTEXT="director",
    )
    summary_response = client.get(
        "/api/director/daily-log-entries/summary/",
        {"school_year": school_year.code},
        HTTP_X_ACTING_CONTEXT="director",
    )

    assert list_response.status_code == status.HTTP_200_OK
    assert summary_response.status_code == status.HTTP_200_OK


@pytest.mark.django_db
def test_legacy_course_director_role_can_access_daily_log_endpoints_in_director_context():
    school_year, _course, _director, _student, _company, _assignment, _entry = _mk_scoped_entry(student_suffix="19")
    legacy_director = User.objects.create_user(
        username="legacy_course_director",
        email="legacy_course_director@escola.example",
        role="course_director",
        password="pass",
    )
    _link_director_to_course(legacy_director, school_year, _course)

    client = APIClient()
    client.force_authenticate(legacy_director)

    list_response = client.get(
        "/api/director/daily-log-entries/",
        {"school_year": school_year.code, "status": "submitted"},
        HTTP_X_ACTING_CONTEXT="director",
    )
    summary_response = client.get(
        "/api/director/daily-log-entries/summary/",
        {"school_year": school_year.code},
        HTTP_X_ACTING_CONTEXT="director",
    )

    assert list_response.status_code == status.HTTP_200_OK
    assert summary_response.status_code == status.HTTP_200_OK


@pytest.mark.django_db
def test_daily_log_endpoints_keep_forbidden_without_director_scope():
    school_year, course, _director, _student, _company, _assignment, _entry = _mk_scoped_entry(student_suffix="20")
    no_scope_user = User.objects.create_user(
        username="no_scope_course_director",
        email="no_scope_course_director@escola.example",
        role="course_director",
        password="pass",
    )
    other_course = Course.objects.create(name="Outro Curso 20", code="OTH20")
    _link_director_to_course(no_scope_user, school_year, other_course)

    client = APIClient()
    client.force_authenticate(no_scope_user)

    list_response = client.get(
        "/api/director/daily-log-entries/",
        {"school_year": school_year.code},
        HTTP_X_ACTING_CONTEXT="director",
    )
    summary_response = client.get(
        "/api/director/daily-log-entries/summary/",
        {"school_year": school_year.code},
        HTTP_X_ACTING_CONTEXT="director",
    )

    assert list_response.status_code == status.HTTP_200_OK
    assert list_response.data["count"] == 0
    assert summary_response.status_code == status.HTTP_200_OK
    assert summary_response.data["submitted_count"] == 0


@pytest.mark.django_db
def test_director_can_approve_expected_day_exception_and_update_expected_day_status():
    school_year, _course, director, _student, _company, _assignment, expected_day, exception = _mk_pending_exception(
        student_suffix="401",
        exception_type="absence",
    )

    client = APIClient()
    client.force_authenticate(director)
    response = client.post(
        f"/api/director/expected-day-exceptions/{exception.id}/review/",
        {"decision": "approved", "director_decision_note": "Justificação aceite."},
        format="json",
        HTTP_X_ACTING_CONTEXT="director",
    )

    assert response.status_code == status.HTTP_200_OK
    exception.refresh_from_db()
    expected_day.refresh_from_db()
    assert exception.status == InternshipExpectedDayException.STATUS_APPROVED
    assert exception.reviewed_by == director
    assert exception.director_decision_note == "Justificação aceite."
    assert exception.reviewed_at is not None
    assert expected_day.status == InternshipExpectedLogDay.STATUS_EXCUSED
    assert response.data["status"] == InternshipExpectedDayException.STATUS_APPROVED


@pytest.mark.django_db
@pytest.mark.parametrize("final_status", [InternshipAssignment.STATUS_COMPLETED, InternshipAssignment.STATUS_CLOSED_EARLY])
def test_director_cannot_review_expected_day_exception_after_formal_assignment_closure(final_status):
    suffix = "4011" if final_status == InternshipAssignment.STATUS_COMPLETED else "4012"
    school_year, _course, director, _student, _company, assignment, _expected_day, exception = _mk_pending_exception(
        student_suffix=suffix,
        exception_type="absence",
    )
    assignment.status = final_status
    assignment.responded_at = assignment.responded_at or assignment.proposed_at
    if final_status == InternshipAssignment.STATUS_CLOSED_EARLY:
        assignment.closed_early_at = assignment.proposed_at
        assignment.closed_early_reason = "Encerramento antecipado."
        assignment.save(update_fields=["status", "responded_at", "closed_early_at", "closed_early_reason"])
    else:
        assignment.save(update_fields=["status", "responded_at"])

    client = APIClient()
    client.force_authenticate(director)
    response = client.post(
        f"/api/director/expected-day-exceptions/{exception.id}/review/",
        {"decision": "approved", "director_decision_note": "Tentativa tardia."},
        format="json",
        HTTP_X_ACTING_CONTEXT="director",
    )

    assert response.status_code == status.HTTP_409_CONFLICT
    assert "encerramento formal" in str(response.data).lower()


@pytest.mark.django_db
def test_director_can_reject_expected_day_exception_without_changing_expected_day_status():
    school_year, _course, director, _student, _company, _assignment, expected_day, exception = _mk_pending_exception(
        student_suffix="402",
        exception_type="non_required",
    )

    client = APIClient()
    client.force_authenticate(director)
    response = client.post(
        f"/api/director/expected-day-exceptions/{exception.id}/review/",
        {"decision": "rejected", "director_decision_note": "Mantém-se obrigatório."},
        format="json",
        HTTP_X_ACTING_CONTEXT="director",
    )

    assert response.status_code == status.HTTP_200_OK
    exception.refresh_from_db()
    expected_day.refresh_from_db()
    assert exception.status == InternshipExpectedDayException.STATUS_REJECTED
    assert exception.reviewed_by == director
    assert exception.director_decision_note == "Mantém-se obrigatório."
    assert exception.reviewed_at is not None
    note = Notification.objects.get(type="exception_rejected")
    assert note.recipient == _student
    assert note.link == "/student/daily-log"
    assert note.metadata.items() >= {
        "assignment_id": str(_assignment.id),
        "expected_day_id": str(expected_day.id),
        "exception_id": str(exception.id),
    }.items()
    assert Notification.objects.filter(recipient=director, type="exception_rejected").count() == 0
    assert expected_day.status == InternshipExpectedLogDay.STATUS_MISSING


@pytest.mark.django_db
def test_out_of_scope_director_cannot_review_expected_day_exception():
    school_year, _course, _director, _student, _company, _assignment, _expected_day, exception = _mk_pending_exception(
        student_suffix="403",
    )
    outsider = User.objects.create_user(
        username="outsider_exc",
        email="outsider_exc@escola.example",
        role="director",
        password="pass",
    )
    other_course = Course.objects.create(name="Outro Curso EXC", code="OTH403")
    _link_director_to_course(outsider, school_year, other_course)

    client = APIClient()
    client.force_authenticate(outsider)
    response = client.post(
        f"/api/director/expected-day-exceptions/{exception.id}/review/",
        {"decision": "approved"},
        format="json",
        HTTP_X_ACTING_CONTEXT="director",
    )

    assert response.status_code == status.HTTP_404_NOT_FOUND


@pytest.mark.django_db
def test_director_cannot_review_non_pending_expected_day_exception():
    school_year, _course, director, _student, _company, _assignment, _expected_day, exception = _mk_pending_exception(
        student_suffix="404",
    )
    exception.status = InternshipExpectedDayException.STATUS_REJECTED
    exception.save(update_fields=["status"])

    client = APIClient()
    client.force_authenticate(director)
    response = client.post(
        f"/api/director/expected-day-exceptions/{exception.id}/review/",
        {"decision": "approved"},
        format="json",
        HTTP_X_ACTING_CONTEXT="director",
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert response.data["error"]["detail"] == "Só é possível rever exceções pendentes."


@pytest.mark.django_db
def test_director_can_list_scoped_expected_day_exceptions_with_filters():
    school_year, _course, director, student, _company, assignment, expected_day, exception = _mk_pending_exception(
        student_suffix="405",
    )
    InternshipExpectedDayExceptionAttachment.objects.create(
        exception=exception,
        file=SimpleUploadedFile("justificacao.pdf", b"%PDF-1.4 fake", content_type="application/pdf"),
        uploaded_by=student,
    )
    _other_year, _other_course, _other_director, _other_student, _other_company, other_assignment, _other_expected_day, other_exception = _mk_pending_exception(
        student_suffix="406",
        school_year_status=SchoolYear.STATUS_CLOSED,
    )
    other_exception.status = InternshipExpectedDayException.STATUS_REJECTED
    other_exception.save(update_fields=["status"])

    client = APIClient()
    client.force_authenticate(director)
    response = client.get(
        "/api/director/expected-day-exceptions/",
        {
            "status": "pending",
            "assignment": assignment.id,
            "student": student.id,
            "date_from": expected_day.expected_date.isoformat(),
            "date_to": expected_day.expected_date.isoformat(),
        },
        HTTP_X_ACTING_CONTEXT="director",
    )

    assert response.status_code == status.HTTP_200_OK
    assert response.data["count"] == 1
    item = response.data["results"][0]
    assert item["id"] == str(exception.id)
    assert item["status"] == InternshipExpectedDayException.STATUS_PENDING
    assert item["expected_day"]["id"] == expected_day.id
    assert item["expected_day"]["date"] == expected_day.expected_date
    assert item["assignment"]["id"] == assignment.id
    assert item["assignment"]["internship_title"] == assignment.internship.title
    assert item["has_attachments"] is True


@pytest.mark.django_db
def test_director_can_retrieve_expected_day_exception_detail_with_attachments():
    school_year, _course, director, student, _company, _assignment, _expected_day, exception = _mk_pending_exception(
        student_suffix="408",
    )
    attachment = InternshipExpectedDayExceptionAttachment.objects.create(
        exception=exception,
        file=SimpleUploadedFile("justificacao.pdf", b"%PDF-1.4", content_type="application/pdf"),
        uploaded_by=student,
    )

    client = APIClient()
    client.force_authenticate(director)
    response = client.get(
        f"/api/director/expected-day-exceptions/{exception.id}/",
        HTTP_X_ACTING_CONTEXT="director",
    )

    assert response.status_code == status.HTTP_200_OK
    assert len(response.data["attachments"]) == 1
    item = response.data["attachments"][0]
    assert str(item["id"]) == str(attachment.id)
    assert item["file"]
    assert item["file_name"]


@pytest.mark.django_db
def test_out_of_scope_director_list_expected_day_exceptions_is_empty():
    school_year, course, _director, _student, _company, _assignment, _expected_day, _exception = _mk_pending_exception(
        student_suffix="407",
    )
    outsider = User.objects.create_user(
        username="outsider_exc_list",
        email="outsider_exc_list@escola.example",
        role="director",
        password="pass",
    )
    other_course = Course.objects.create(name="Outro Curso EXCL", code="OTH407")
    _link_director_to_course(outsider, school_year, other_course)

    client = APIClient()
    client.force_authenticate(outsider)
    response = client.get(
        "/api/director/expected-day-exceptions/",
        HTTP_X_ACTING_CONTEXT="director",
    )

    assert response.status_code == status.HTTP_200_OK
    assert response.data["count"] == 0


@pytest.mark.django_db
def test_out_of_scope_director_cannot_retrieve_expected_day_exception_detail():
    school_year, _course, _director, _student, _company, _assignment, _expected_day, exception = _mk_pending_exception(
        student_suffix="409",
    )
    outsider = User.objects.create_user(
        username="outsider_exc_detail",
        email="outsider_exc_detail@escola.example",
        role="director",
        password="pass",
    )
    other_course = Course.objects.create(name="Outro Curso EXCD", code="OTH409")
    _link_director_to_course(outsider, school_year, other_course)

    client = APIClient()
    client.force_authenticate(outsider)
    response = client.get(
        f"/api/director/expected-day-exceptions/{exception.id}/",
        HTTP_X_ACTING_CONTEXT="director",
    )

    assert response.status_code == status.HTTP_404_NOT_FOUND
