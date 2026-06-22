from datetime import timedelta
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
    TimesheetEntry,
)
from internships.services.expected_days import generate_expected_days_for_internship_assignments
from internships.services.expected_day_reconciliation import reconcile_expected_days_for_assignment
from internships.utils.schedule import replace_internship_schedule_days
from tests.helpers.director_scope import assign_director_to_course, ensure_class_group
from users.models import (
    ClassGroup,
    CompanyProfile,
    Course,
    OperationalGroup,
    OperationalGroupCourse,
    OperationalGroupMembership,
    SchoolYear,
    StudentEnrollment,
    StudentProfile,
    User,
)


def _default_class_group_code(course):
    return f"2A-{course.code}"


def _mk_enrollment(profile, school_year, course, *, class_group_code=None, **extra):
    """Create a StudentEnrollment wired to the per-course director class group.

    Mirrors how production data is shaped: each enrollment carries the
    ``class_group`` code (and ref) so that the director's per-class scope
    resolves into a non-empty queryset.
    """

    code = class_group_code or _default_class_group_code(course)
    cg = ensure_class_group(
        course,
        school_year=school_year,
        curricular_year=extra.pop("curricular_year", 2),
        code=code,
    )
    defaults = {
        "student_profile": profile,
        "school_year": school_year,
        "course": course,
        "class_group": code,
        "class_group_ref": cg,
        "curricular_year": cg.curricular_year,
    }
    defaults.update(extra)
    return StudentEnrollment.objects.create(**defaults)


def _mk_school_year():
    return SchoolYear.objects.create(
        code="2025/2026",
        starts_on="2025-09-01",
        ends_on="2026-08-31",
        status=SchoolYear.STATUS_ACTIVE,
    )


def _mk_file(name="document.pdf"):
    return SimpleUploadedFile(name, b"%PDF-1.4\n% valid pdf", content_type="application/pdf")


def _mk_company(course):
    company_user = User.objects.create_user(
        username=f"company_{course.code.lower()}",
        email=f"{course.code.lower()}@company.com",
        role="company",
        password="pass",
    )
    return CompanyProfile.objects.create(
        user=company_user,
        nif=f"{400000000 + course.id:09d}",
        legal_name=f"Empresa {course.code}",
        company_email=f"{course.code.lower()}@company.com",
        contact_name="Contact",
        contact_email="contact@example.com",
        status=CompanyProfile.STATUS_APPROVED,
        activation_status=CompanyProfile.ACTIVATION_ACTIVE,
    )


def _mk_director(course):
    user = User.objects.create_user(
        username=f"director_{course.code.lower()}",
        email=f"director_{course.code.lower()}@escola.example",
        role="director",
        password="pass",
    )
    year = SchoolYear.objects.filter(status=SchoolYear.STATUS_ACTIVE).order_by("-starts_on").first() or _mk_school_year()
    assign_director_to_course(
        user,
        course,
        school_year=year,
        curricular_year=2,
        class_group_code=_default_class_group_code(course),
        group_name=f"Grupo diretor {course.code} {user.username}",
    )
    return user


def _mk_super_director(course):
    user = User.objects.create_user(
        username=f"super_{course.code.lower()}",
        email=f"super_{course.code.lower()}@escola.example",
        role="super_director",
        password="pass",
    )
    year = SchoolYear.objects.filter(status=SchoolYear.STATUS_ACTIVE).order_by("-starts_on").first() or _mk_school_year()
    group = OperationalGroup.objects.create(
        name=f"Grupo super {course.code} {user.username}",
        is_active=True,
    )
    OperationalGroupMembership.objects.create(
        group=group,
        user=user,
        role_in_group=OperationalGroupMembership.ROLE_SUPERVISOR,
    )
    OperationalGroupCourse.objects.create(group=group, course=course)
    return user


def _mk_student(username, email, profile_course):
    student = User.objects.create_user(username=username, email=email, role="student", password="pass")
    profile = StudentProfile.objects.create(user=student, course=profile_course, curso=profile_course.name)
    return student, profile


def _mk_internship(course, company, status_value=Internship.STATUS_APPROVED):
    return Internship.objects.create(
        company=company,
        course=course,
        title=f"Estágio {course.code}",
        description="Desc",
        slots=2,
        location="Cidade Exemplo",
        status=status_value,
        start_date=timezone.now().date() - timedelta(days=1),
        end_date=timezone.now().date() + timedelta(days=30),
    )


def _prepare_assignment_expected_days(assignment):
    internship = assignment.internship
    today = timezone.localdate()
    internship.final_start_date = today - timedelta(days=6)
    internship.final_end_date = today - timedelta(days=2)
    internship.start_date = internship.final_start_date
    internship.end_date = internship.final_end_date
    internship.final_weekdays = ["mon", "tue", "wed", "thu", "fri"]
    internship.final_time_start = "09:00"
    internship.final_time_end = "15:00"
    internship.final_break_minutes = 0
    internship.final_total_minutes = 360
    internship.required_total_minutes = 1800
    internship.save(
        update_fields=[
            "final_start_date",
            "final_end_date",
            "start_date",
            "end_date",
            "final_weekdays",
            "final_time_start",
            "final_time_end",
            "final_break_minutes",
            "final_total_minutes",
            "required_total_minutes",
        ]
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
    generate_expected_days_for_internship_assignments(internship, refresh=True)
    expected_minutes = sum(
        int(row.expected_hours * 60)
        for row in assignment.expected_log_days.order_by("expected_date", "id")
    )
    internship.required_total_minutes = expected_minutes
    internship.save(update_fields=["required_total_minutes"])
    if hasattr(assignment, "daily_log"):
        assignment.daily_log.total_required_hours = expected_minutes // 60
        assignment.daily_log.save(update_fields=["total_required_hours"])
    reconcile_expected_days_for_assignment(assignment, today=today)


def _approve_all_expected_days(assignment):
    _prepare_assignment_expected_days(assignment)
    for row in assignment.expected_log_days.order_by("expected_date", "id"):
        InternshipDailyLogEntry.objects.create(
            daily_log=assignment.daily_log,
            assignment=assignment,
            entry_date=row.expected_date,
            hours=int(row.expected_hours),
            activities_summary="Atividade validada.",
            status=InternshipDailyLogEntry.STATUS_APPROVED,
        )
    reconcile_expected_days_for_assignment(assignment, today=timezone.localdate())


def _mk_ready_assignment_for_completion(*, slug, course_code):
    year = _mk_school_year()
    course = Course.objects.create(name=f"Curso {course_code}", code=course_code)
    director = _mk_director(course)
    company = _mk_company(course)
    internship = _mk_internship(course, company, status_value=Internship.STATUS_ACTIVE)
    student, profile = _mk_student(
        f"stud_{slug}",
        f"stud_{slug}@escola.example",
        profile_course=course,
    )
    enrollment = _mk_enrollment(profile, year, course)
    assignment = InternshipAssignment.objects.create(
        internship=internship,
        enrollment=enrollment,
        proposed_by=director,
        status=InternshipAssignment.STATUS_ACCEPTED,
    )
    _approve_all_expected_days(assignment)
    return assignment, director, course, year


@pytest.mark.django_db
def test_assignment_create_prefers_student_enrollment_over_legacy_profile_course():
    year = _mk_school_year()
    course_scoped = Course.objects.create(name="TIS", code="TIS")
    course_legacy = Course.objects.create(name="Tur", code="TUR")
    director = _mk_director(course_scoped)
    company = _mk_company(course_scoped)
    internship = _mk_internship(course_scoped, company)

    student, profile = _mk_student("stud1", "stud1@escola.example", profile_course=course_legacy)
    _mk_enrollment(profile, year, course_scoped)

    client = APIClient()
    client.force_authenticate(user=director)
    resp = client.post(
        "/api/assignments/",
        {"internship_id": str(internship.id), "student_id": student.id, "note": "Primeira proposta"},
        format="json",
    )

    assert resp.status_code == status.HTTP_201_CREATED
    assert resp.data["status"] == InternshipAssignment.STATUS_PROPOSED
    assert resp.data["course_name"] == "TIS"
    assignment = InternshipAssignment.objects.get(pk=resp.data["id"])
    assert assignment.enrollment.course_id == course_scoped.id
    assert assignment.enrollment.school_year_id == year.id


@pytest.mark.django_db
def test_assignment_create_rejects_student_outside_scope():
    year = _mk_school_year()
    course_a = Course.objects.create(name="TIS", code="TIS")
    course_b = Course.objects.create(name="Tur", code="TUR")
    director = _mk_director(course_a)
    company = _mk_company(course_b)
    internship = _mk_internship(course_b, company)

    student, profile = _mk_student("stud2", "stud2@escola.example", profile_course=course_b)
    _mk_enrollment(profile, year, course_b)

    client = APIClient()
    client.force_authenticate(user=director)
    resp = client.post(
        "/api/assignments/",
        {"internship_id": str(internship.id), "student_id": student.id},
        format="json",
    )

    assert resp.status_code == status.HTTP_403_FORBIDDEN


@pytest.mark.django_db
def test_assignment_create_rejects_duplicate_pending_assignment():
    year = _mk_school_year()
    course = Course.objects.create(name="TIS", code="TIS")
    director = _mk_director(course)
    company = _mk_company(course)
    internship = _mk_internship(course, company)

    student, profile = _mk_student("stud3", "stud3@escola.example", profile_course=course)
    enrollment = _mk_enrollment(profile, year, course)
    InternshipAssignment.objects.create(internship=internship, enrollment=enrollment, proposed_by=director)

    client = APIClient()
    client.force_authenticate(user=director)
    resp = client.post(
        "/api/assignments/",
        {"internship_id": str(internship.id), "student_id": student.id},
        format="json",
    )

    assert resp.status_code == status.HTTP_409_CONFLICT


@pytest.mark.django_db
def test_assignment_status_patch_cancels_assignment():
    year = _mk_school_year()
    course = Course.objects.create(name="TIS", code="TIS")
    director = _mk_director(course)
    company = _mk_company(course)
    internship = _mk_internship(course, company)

    student, profile = _mk_student("stud4", "stud4@escola.example", profile_course=course)
    enrollment = _mk_enrollment(profile, year, course)
    assignment = InternshipAssignment.objects.create(internship=internship, enrollment=enrollment, proposed_by=director)

    client = APIClient()
    client.force_authenticate(user=director)
    resp = client.patch(
        f"/api/assignments/{assignment.id}/",
        {"status": InternshipAssignment.STATUS_CANCELLED, "note": "Cancelada operacionalmente"},
        format="json",
    )

    assert resp.status_code == status.HTTP_200_OK
    assignment.refresh_from_db()
    assert assignment.status == InternshipAssignment.STATUS_CANCELLED
    assert assignment.note == "Cancelada operacionalmente"
    assert assignment.responded_at is not None


@pytest.mark.django_db
def test_assignment_status_patch_accepts_proposed_assignment():
    year = _mk_school_year()
    course = Course.objects.create(name="TIS", code="TIS")
    director = _mk_director(course)
    company = _mk_company(course)
    internship = _mk_internship(course, company)

    student, profile = _mk_student("stud5", "stud5@escola.example", profile_course=course)
    enrollment = _mk_enrollment(profile, year, course)
    assignment = InternshipAssignment.objects.create(internship=internship, enrollment=enrollment, proposed_by=director)

    client = APIClient()
    client.force_authenticate(user=director)
    resp = client.patch(
        f"/api/assignments/{assignment.id}/",
        {"status": InternshipAssignment.STATUS_ACCEPTED},
        format="json",
    )

    assert resp.status_code == status.HTTP_200_OK
    assignment.refresh_from_db()
    internship.refresh_from_db()
    assert assignment.status == InternshipAssignment.STATUS_ACCEPTED
    assert internship.status == Internship.STATUS_ACTIVE


@pytest.mark.django_db
def test_assignment_status_patch_declines_proposed_assignment():
    year = _mk_school_year()
    course = Course.objects.create(name="TIS", code="TIS")
    director = _mk_director(course)
    company = _mk_company(course)
    internship = _mk_internship(course, company)

    student, profile = _mk_student("stud6", "stud6@escola.example", profile_course=course)
    enrollment = _mk_enrollment(profile, year, course)
    assignment = InternshipAssignment.objects.create(internship=internship, enrollment=enrollment, proposed_by=director)

    client = APIClient()
    client.force_authenticate(user=director)
    resp = client.patch(
        f"/api/assignments/{assignment.id}/",
        {"status": InternshipAssignment.STATUS_DECLINED},
        format="json",
    )

    assert resp.status_code == status.HTTP_200_OK
    assignment.refresh_from_db()
    assert assignment.status == InternshipAssignment.STATUS_DECLINED


@pytest.mark.django_db
def test_assignment_status_patch_allows_cancel_from_accepted():
    year = _mk_school_year()
    course = Course.objects.create(name="TIS", code="TIS")
    director = _mk_director(course)
    company = _mk_company(course)
    internship = _mk_internship(course, company, status_value=Internship.STATUS_ACTIVE)

    student, profile = _mk_student("stud7", "stud7@escola.example", profile_course=course)
    enrollment = _mk_enrollment(profile, year, course)
    assignment = InternshipAssignment.objects.create(
        internship=internship,
        enrollment=enrollment,
        proposed_by=director,
        status=InternshipAssignment.STATUS_ACCEPTED,
    )
    _prepare_assignment_expected_days(assignment)

    client = APIClient()
    client.force_authenticate(user=director)
    resp = client.patch(
        f"/api/assignments/{assignment.id}/",
        {"status": InternshipAssignment.STATUS_CANCELLED},
        format="json",
    )

    assert resp.status_code == status.HTTP_200_OK
    assignment.refresh_from_db()
    assert assignment.status == InternshipAssignment.STATUS_CANCELLED


@pytest.mark.django_db
def test_director_can_approve_company_interruption_request_and_preserve_logs():
    year = _mk_school_year()
    course = Course.objects.create(name="TIS", code="TIS")
    director = _mk_director(course)
    company = _mk_company(course)
    internship = _mk_internship(course, company, status_value=Internship.STATUS_ACTIVE)

    student, profile = _mk_student("stud_interrupt_ok", "stud_interrupt_ok@escola.example", profile_course=course)
    enrollment = _mk_enrollment(profile, year, course)
    assignment = InternshipAssignment.objects.create(
        internship=internship,
        enrollment=enrollment,
        status=InternshipAssignment.STATUS_ACCEPTED,
    )
    log_entry = InternshipDailyLogEntry.objects.create(
        daily_log=assignment.daily_log,
        assignment=assignment,
        entry_date=timezone.localdate() - timedelta(days=1),
        hours=4,
        activities_summary="Atividade concluída",
        status=InternshipDailyLogEntry.STATUS_APPROVED,
    )
    assignment.status = InternshipAssignment.STATUS_INTERRUPTION_REQUESTED
    assignment.interruption_requested_at = timezone.now()
    assignment.interruption_requested_by = company.user
    assignment.interruption_reason = "Sem capacidade operacional."
    assignment.save(update_fields=["status", "interruption_requested_at", "interruption_requested_by", "interruption_reason"])

    client = APIClient()
    client.force_authenticate(user=director)
    resp = client.patch(
        f"/api/assignments/{assignment.id}/",
        {"status": InternshipAssignment.STATUS_INTERRUPTED, "note": "Interrupção aprovada pelo diretor."},
        format="json",
    )

    assert resp.status_code == status.HTTP_200_OK
    assignment.refresh_from_db()
    assert assignment.status == InternshipAssignment.STATUS_INTERRUPTED
    assert assignment.interruption_decided_by_id == director.id
    assert assignment.interruption_decision_note == "Interrupção aprovada pelo diretor."
    assert assignment.interruption_decided_at is not None
    assert InternshipDailyLogEntry.objects.filter(pk=log_entry.pk).exists()


@pytest.mark.django_db
def test_director_can_reject_company_interruption_request_and_assignment_continues():
    year = _mk_school_year()
    course = Course.objects.create(name="DES", code="DES")
    director = _mk_director(course)
    company = _mk_company(course)
    internship = _mk_internship(course, company, status_value=Internship.STATUS_ACTIVE)

    student, profile = _mk_student("stud_interrupt_no", "stud_interrupt_no@escola.example", profile_course=course)
    enrollment = _mk_enrollment(profile, year, course)
    assignment = InternshipAssignment.objects.create(
        internship=internship,
        enrollment=enrollment,
        status=InternshipAssignment.STATUS_ACCEPTED,
    )
    assignment.status = InternshipAssignment.STATUS_INTERRUPTION_REQUESTED
    assignment.interruption_requested_at = timezone.now()
    assignment.interruption_requested_by = company.user
    assignment.interruption_reason = "Pedido inicial."
    assignment.save(update_fields=["status", "interruption_requested_at", "interruption_requested_by", "interruption_reason"])

    client = APIClient()
    client.force_authenticate(user=director)
    resp = client.patch(
        f"/api/assignments/{assignment.id}/",
        {"status": InternshipAssignment.STATUS_ACCEPTED, "note": "Pedido recusado; estágio mantém-se."},
        format="json",
    )

    assert resp.status_code == status.HTTP_200_OK
    assignment.refresh_from_db()
    assert assignment.status == InternshipAssignment.STATUS_ACCEPTED
    assert assignment.interruption_decided_by_id == director.id
    assert assignment.interruption_decision_note == "Pedido recusado; estágio mantém-se."


@pytest.mark.django_db
def test_super_director_cannot_decide_company_interruption_request():
    year = _mk_school_year()
    course = Course.objects.create(name="ENG", code="ENG")
    super_director = _mk_super_director(course)
    company = _mk_company(course)
    internship = _mk_internship(course, company, status_value=Internship.STATUS_ACTIVE)

    student, profile = _mk_student("stud_interrupt_sup", "stud_interrupt_sup@escola.example", profile_course=course)
    enrollment = _mk_enrollment(profile, year, course)
    assignment = InternshipAssignment.objects.create(
        internship=internship,
        enrollment=enrollment,
        status=InternshipAssignment.STATUS_ACCEPTED,
    )
    assignment.status = InternshipAssignment.STATUS_INTERRUPTION_REQUESTED
    assignment.interruption_requested_at = timezone.now()
    assignment.interruption_requested_by = company.user
    assignment.interruption_reason = "Pedido pendente."
    assignment.save(update_fields=["status", "interruption_requested_at", "interruption_requested_by", "interruption_reason"])

    client = APIClient()
    client.force_authenticate(user=super_director)
    resp = client.patch(
        f"/api/assignments/{assignment.id}/",
        {"status": InternshipAssignment.STATUS_INTERRUPTED},
        format="json",
        HTTP_X_ACTING_CONTEXT="super_director",
    )

    assert resp.status_code == status.HTTP_403_FORBIDDEN
    assignment.refresh_from_db()
    assert assignment.status == InternshipAssignment.STATUS_INTERRUPTION_REQUESTED


@pytest.mark.django_db
def test_assignment_status_patch_completes_accepted_assignment_with_enough_approved_minutes():
    year = _mk_school_year()
    course = Course.objects.create(name="TIS", code="TIS")
    director = _mk_director(course)
    company = _mk_company(course)
    internship = _mk_internship(course, company, status_value=Internship.STATUS_ACTIVE)
    internship.required_total_minutes = 120
    internship.save(update_fields=["required_total_minutes"])

    student, profile = _mk_student("stud8", "stud8@escola.example", profile_course=course)
    enrollment = _mk_enrollment(profile, year, course, required_total_minutes=120)
    assignment = InternshipAssignment.objects.create(
        internship=internship,
        enrollment=enrollment,
        proposed_by=director,
        status=InternshipAssignment.STATUS_ACCEPTED,
    )
    TimesheetEntry.objects.create(
        internship=internship,
        student=student,
        academic_year=year.code,
        date=timezone.now().date(),
        start_time="09:00",
        end_time="11:00",
        total_minutes=120,
        status=TimesheetEntry.STATUS_APPROVED,
    )

    client = APIClient()
    client.force_authenticate(user=director)
    resp = client.patch(
        f"/api/assignments/{assignment.id}/",
        {"status": InternshipAssignment.STATUS_COMPLETED},
        format="json",
    )

    assert resp.status_code == status.HTTP_200_OK
    assignment.refresh_from_db()
    internship.refresh_from_db()
    assert assignment.status == InternshipAssignment.STATUS_COMPLETED
    assert internship.status == Internship.STATUS_COMPLETED


@pytest.mark.django_db
def test_assignment_complete_endpoint_allows_in_scope_director_from_accepted():
    year = _mk_school_year()
    course = Course.objects.create(name="TIS", code="TISC")
    director = _mk_director(course)
    company = _mk_company(course)
    internship = _mk_internship(course, company, status_value=Internship.STATUS_ACTIVE)

    student, profile = _mk_student("stud_complete_ok", "stud_complete_ok@escola.example", profile_course=course)
    enrollment = _mk_enrollment(profile, year, course)
    assignment = InternshipAssignment.objects.create(
        internship=internship,
        enrollment=enrollment,
        proposed_by=director,
        status=InternshipAssignment.STATUS_ACCEPTED,
    )
    _approve_all_expected_days(assignment)

    client = APIClient()
    client.force_authenticate(user=director)
    resp = client.post(f"/api/assignments/{assignment.id}/complete/", {}, format="json")

    assert resp.status_code == status.HTTP_200_OK
    assignment.refresh_from_db()
    internship.refresh_from_db()
    assert assignment.status == InternshipAssignment.STATUS_COMPLETED
    assert assignment.responded_at is not None
    assert internship.status == Internship.STATUS_COMPLETED


@pytest.mark.django_db
def test_assignment_complete_endpoint_blocks_zero_approved_hours():
    year = _mk_school_year()
    course = Course.objects.create(name="TIS", code="TISZH")
    director = _mk_director(course)
    company = _mk_company(course)
    internship = _mk_internship(course, company, status_value=Internship.STATUS_ACTIVE)
    internship.required_total_minutes = 290 * 60
    internship.save(update_fields=["required_total_minutes"])

    student, profile = _mk_student("stud_complete_zero", "stud_complete_zero@escola.example", profile_course=course)
    enrollment = _mk_enrollment(profile, year, course)
    assignment = InternshipAssignment.objects.create(
        internship=internship,
        enrollment=enrollment,
        proposed_by=director,
        status=InternshipAssignment.STATUS_ACCEPTED,
    )

    client = APIClient()
    client.force_authenticate(user=director)
    resp = client.post(f"/api/assignments/{assignment.id}/complete/", {}, format="json")

    assert resp.status_code == status.HTTP_409_CONFLICT
    assert resp.data["error"]["detail"] == "O estágio ainda não pode ser concluído. Existem horas/dias/sumários pendentes."
    assignment.refresh_from_db()
    assert assignment.status == InternshipAssignment.STATUS_ACCEPTED


@pytest.mark.django_db
def test_assignment_complete_endpoint_blocks_approved_hours_below_required():
    year = _mk_school_year()
    course = Course.objects.create(name="TIS", code="TISBH")
    director = _mk_director(course)
    company = _mk_company(course)
    internship = _mk_internship(course, company, status_value=Internship.STATUS_ACTIVE)
    internship.required_total_minutes = 120
    internship.save(update_fields=["required_total_minutes"])

    student, profile = _mk_student("stud_complete_below", "stud_complete_below@escola.example", profile_course=course)
    enrollment = _mk_enrollment(profile, year, course)
    assignment = InternshipAssignment.objects.create(
        internship=internship,
        enrollment=enrollment,
        proposed_by=director,
        status=InternshipAssignment.STATUS_ACCEPTED,
    )
    TimesheetEntry.objects.create(
        internship=internship,
        student=student,
        academic_year=year.code,
        date=timezone.now().date(),
        start_time="09:00",
        end_time="10:00",
        total_minutes=60,
        status=TimesheetEntry.STATUS_APPROVED,
    )

    client = APIClient()
    client.force_authenticate(user=director)
    resp = client.post(f"/api/assignments/{assignment.id}/complete/", {}, format="json")

    assert resp.status_code == status.HTTP_409_CONFLICT
    assert resp.data["error"]["detail"] == "O estágio ainda não pode ser concluído. Existem horas/dias/sumários pendentes."
    assignment.refresh_from_db()
    assert assignment.status == InternshipAssignment.STATUS_ACCEPTED


@pytest.mark.django_db
def test_assignment_complete_endpoint_blocks_out_of_scope_director():
    year = _mk_school_year()
    course_a = Course.objects.create(name="TIS", code="TISA")
    course_b = Course.objects.create(name="TUR", code="TURA")
    scoped_director = _mk_director(course_a)
    other_director = _mk_director(course_b)
    company = _mk_company(course_a)
    internship = _mk_internship(course_a, company, status_value=Internship.STATUS_ACTIVE)

    student, profile = _mk_student("stud_complete_scope", "stud_complete_scope@escola.example", profile_course=course_a)
    enrollment = _mk_enrollment(profile, year, course_a)
    assignment = InternshipAssignment.objects.create(
        internship=internship,
        enrollment=enrollment,
        proposed_by=scoped_director,
        status=InternshipAssignment.STATUS_ACCEPTED,
    )

    client = APIClient()
    client.force_authenticate(user=other_director)
    resp = client.post(f"/api/assignments/{assignment.id}/complete/", {}, format="json")

    assert resp.status_code == status.HTTP_404_NOT_FOUND


@pytest.mark.django_db
def test_assignment_complete_endpoint_rejects_already_completed_assignment():
    year = _mk_school_year()
    course = Course.objects.create(name="TIS", code="TISD")
    director = _mk_director(course)
    company = _mk_company(course)
    internship = _mk_internship(course, company, status_value=Internship.STATUS_COMPLETED)

    student, profile = _mk_student("stud_complete_done", "stud_complete_done@escola.example", profile_course=course)
    enrollment = _mk_enrollment(profile, year, course)
    assignment = InternshipAssignment.objects.create(
        internship=internship,
        enrollment=enrollment,
        proposed_by=director,
        status=InternshipAssignment.STATUS_COMPLETED,
    )

    client = APIClient()
    client.force_authenticate(user=director)
    resp = client.post(f"/api/assignments/{assignment.id}/complete/", {}, format="json")

    assert resp.status_code == status.HTTP_409_CONFLICT
    assignment.refresh_from_db()
    assert assignment.status == InternshipAssignment.STATUS_COMPLETED


@pytest.mark.django_db
def test_assignment_complete_endpoint_rejects_invalid_status():
    year = _mk_school_year()
    course = Course.objects.create(name="TIS", code="TISE")
    director = _mk_director(course)
    company = _mk_company(course)
    internship = _mk_internship(course, company, status_value=Internship.STATUS_APPROVED)

    student, profile = _mk_student("stud_complete_bad", "stud_complete_bad@escola.example", profile_course=course)
    enrollment = _mk_enrollment(profile, year, course)
    assignment = InternshipAssignment.objects.create(
        internship=internship,
        enrollment=enrollment,
        proposed_by=director,
        status=InternshipAssignment.STATUS_PROPOSED,
    )

    client = APIClient()
    client.force_authenticate(user=director)
    resp = client.post(f"/api/assignments/{assignment.id}/complete/", {}, format="json")

    assert resp.status_code == status.HTTP_409_CONFLICT
    assignment.refresh_from_db()
    assert assignment.status == InternshipAssignment.STATUS_PROPOSED


@pytest.mark.django_db
def test_assignment_complete_endpoint_allows_super_director():
    year = _mk_school_year()
    course = Course.objects.create(name="TIS", code="TISF")
    super_director = _mk_super_director(course)
    company = _mk_company(course)
    internship = _mk_internship(course, company, status_value=Internship.STATUS_ACTIVE)

    student, profile = _mk_student("stud_complete_super", "stud_complete_super@escola.example", profile_course=course)
    enrollment = _mk_enrollment(profile, year, course)
    assignment = InternshipAssignment.objects.create(
        internship=internship,
        enrollment=enrollment,
        status=InternshipAssignment.STATUS_ACCEPTED,
    )
    _approve_all_expected_days(assignment)

    client = APIClient()
    client.force_authenticate(user=super_director)
    resp = client.post(
        f"/api/assignments/{assignment.id}/complete/",
        {},
        format="json",
        HTTP_X_ACTING_CONTEXT="super_director",
    )

    assert resp.status_code == status.HTTP_200_OK
    assignment.refresh_from_db()
    assert assignment.status == InternshipAssignment.STATUS_COMPLETED


@pytest.mark.django_db
def test_assignment_complete_endpoint_blocks_missing_expected_days():
    year = _mk_school_year()
    course = Course.objects.create(name="TIS", code="TISG")
    director = _mk_director(course)
    company = _mk_company(course)
    internship = _mk_internship(course, company, status_value=Internship.STATUS_ACTIVE)

    student, profile = _mk_student("stud_complete_missing", "stud_complete_missing@escola.example", profile_course=course)
    enrollment = _mk_enrollment(profile, year, course)
    assignment = InternshipAssignment.objects.create(
        internship=internship,
        enrollment=enrollment,
        proposed_by=director,
        status=InternshipAssignment.STATUS_ACCEPTED,
    )
    _prepare_assignment_expected_days(assignment)

    client = APIClient()
    client.force_authenticate(user=director)
    resp = client.post(f"/api/assignments/{assignment.id}/complete/", {}, format="json")

    assert resp.status_code == status.HTTP_409_CONFLICT
    assert resp.data["error"]["detail"] == "O estágio ainda não pode ser concluído. Existem horas/dias/sumários pendentes."
    assert "blocking_items" in resp.data["error"]["fields"]


@pytest.mark.django_db
def test_assignment_complete_endpoint_blocks_submitted_unreviewed_daily_logs():
    year = _mk_school_year()
    course = Course.objects.create(name="TIS", code="TISH")
    director = _mk_director(course)
    company = _mk_company(course)
    internship = _mk_internship(course, company, status_value=Internship.STATUS_ACTIVE)

    student, profile = _mk_student("stud_complete_submitted", "stud_complete_submitted@escola.example", profile_course=course)
    enrollment = _mk_enrollment(profile, year, course)
    assignment = InternshipAssignment.objects.create(
        internship=internship,
        enrollment=enrollment,
        proposed_by=director,
        status=InternshipAssignment.STATUS_ACCEPTED,
    )
    _prepare_assignment_expected_days(assignment)

    rows = list(assignment.expected_log_days.order_by("expected_date", "id"))
    first_row, remaining_rows = rows[0], rows[1:]
    InternshipDailyLogEntry.objects.create(
        daily_log=assignment.daily_log,
        assignment=assignment,
        entry_date=first_row.expected_date,
        hours=int(first_row.expected_hours),
        activities_summary="A aguardar validação.",
        status=InternshipDailyLogEntry.STATUS_SUBMITTED,
    )
    for row in remaining_rows:
        InternshipDailyLogEntry.objects.create(
            daily_log=assignment.daily_log,
            assignment=assignment,
            entry_date=row.expected_date,
            hours=int(row.expected_hours),
            activities_summary="Atividade validada.",
            status=InternshipDailyLogEntry.STATUS_APPROVED,
        )

    client = APIClient()
    client.force_authenticate(user=director)
    resp = client.post(f"/api/assignments/{assignment.id}/complete/", {}, format="json")

    assert resp.status_code == status.HTTP_409_CONFLICT
    assert "blocking_items" in resp.data["error"]["fields"]


@pytest.mark.django_db
def test_assignment_complete_endpoint_blocks_pending_expected_day_exception():
    year = _mk_school_year()
    course = Course.objects.create(name="TIS", code="TISI")
    director = _mk_director(course)
    company = _mk_company(course)
    internship = _mk_internship(course, company, status_value=Internship.STATUS_ACTIVE)

    student, profile = _mk_student("stud_complete_exc", "stud_complete_exc@escola.example", profile_course=course)
    enrollment = _mk_enrollment(profile, year, course)
    assignment = InternshipAssignment.objects.create(
        internship=internship,
        enrollment=enrollment,
        proposed_by=director,
        status=InternshipAssignment.STATUS_ACCEPTED,
    )
    _approve_all_expected_days(assignment)
    expected_day = assignment.expected_log_days.first()
    from internships.models import InternshipExpectedDayException

    InternshipExpectedDayException.objects.create(
        expected_day=expected_day,
        exception_type=InternshipExpectedDayException.TYPE_ABSENCE,
        reason_code=InternshipExpectedDayException.REASON_MEDICAL,
        student_note="Pendente.",
        status=InternshipExpectedDayException.STATUS_PENDING,
        submitted_by=student,
    )

    client = APIClient()
    client.force_authenticate(user=director)
    resp = client.post(f"/api/assignments/{assignment.id}/complete/", {}, format="json")

    assert resp.status_code == status.HTTP_409_CONFLICT
    assert "blocking_items" in resp.data["error"]["fields"]


@pytest.mark.django_db
def test_assignment_complete_endpoint_does_not_require_final_evaluation_or_documents():
    year = _mk_school_year()
    course = Course.objects.create(name="TIS", code="TISJ")
    director = _mk_director(course)
    company = _mk_company(course)
    internship = _mk_internship(course, company, status_value=Internship.STATUS_ACTIVE)

    student, profile = _mk_student("stud_complete_min", "stud_complete_min@escola.example", profile_course=course)
    enrollment = _mk_enrollment(profile, year, course)
    assignment = InternshipAssignment.objects.create(
        internship=internship,
        enrollment=enrollment,
        proposed_by=director,
        status=InternshipAssignment.STATUS_ACCEPTED,
    )
    _approve_all_expected_days(assignment)

    client = APIClient()
    client.force_authenticate(user=director)
    resp = client.post(f"/api/assignments/{assignment.id}/complete/", {}, format="json")

    assert resp.status_code == status.HTTP_200_OK


@pytest.mark.django_db
def test_assignment_complete_endpoint_allows_when_required_documents_are_validated():
    assignment, director, course, year = _mk_ready_assignment_for_completion(
        slug="complete_required_validated",
        course_code="TISRV",
    )
    template = DocumentTemplate.objects.create(
        code="required-validated",
        name="Documento obrigatório validado",
        file=_mk_file("required-validated.pdf"),
        course=course,
        school_year=year,
        is_required=True,
    )
    AssignmentDocument.objects.create(
        assignment=assignment,
        name="Documento validado",
        file=_mk_file("validated.pdf"),
        template=template,
        uploaded_by=director,
        status=AssignmentDocument.Status.VALIDATED,
        reviewed_by=director,
        reviewed_at=timezone.now(),
    )

    client = APIClient()
    client.force_authenticate(user=director)
    resp = client.post(f"/api/assignments/{assignment.id}/complete/", {}, format="json")

    assert resp.status_code == status.HTTP_200_OK
    assignment.refresh_from_db()
    assert assignment.status == InternshipAssignment.STATUS_COMPLETED


@pytest.mark.django_db
def test_assignment_complete_endpoint_blocks_missing_required_document():
    assignment, director, course, year = _mk_ready_assignment_for_completion(
        slug="complete_required_missing",
        course_code="TISRM",
    )
    template = DocumentTemplate.objects.create(
        code="required-missing",
        name="Documento obrigatório em falta",
        file=_mk_file("required-missing.pdf"),
        course=course,
        school_year=year,
        is_required=True,
    )

    client = APIClient()
    client.force_authenticate(user=director)
    resp = client.post(f"/api/assignments/{assignment.id}/complete/", {}, format="json")

    assert resp.status_code == status.HTTP_409_CONFLICT
    assert "documentos obrigatórios" in resp.data["error"]["detail"].lower()
    fields = resp.data["error"]["fields"]
    assert fields["document_requirements"]["missing_required"][0]["code"] == template.code
    assert str(fields["document_requirements"]["document_status_summary"][0]["total"]) == "0"
    assignment.refresh_from_db()
    assert assignment.status == InternshipAssignment.STATUS_ACCEPTED


@pytest.mark.django_db
def test_assignment_complete_endpoint_blocks_uploaded_required_document_until_validated():
    assignment, director, course, year = _mk_ready_assignment_for_completion(
        slug="complete_required_uploaded",
        course_code="TISRU",
    )
    template = DocumentTemplate.objects.create(
        code="required-uploaded",
        name="Documento obrigatório submetido",
        file=_mk_file("required-uploaded.pdf"),
        course=course,
        school_year=year,
        is_required=True,
    )
    AssignmentDocument.objects.create(
        assignment=assignment,
        name="Documento submetido",
        file=_mk_file("uploaded.pdf"),
        template=template,
        uploaded_by=director,
        status=AssignmentDocument.Status.UPLOADED,
    )

    client = APIClient()
    client.force_authenticate(user=director)
    resp = client.post(f"/api/assignments/{assignment.id}/complete/", {}, format="json")

    assert resp.status_code == status.HTTP_409_CONFLICT
    fields = resp.data["error"]["fields"]
    assert fields["document_requirements"]["missing_required"][0]["code"] == template.code
    assert str(fields["document_requirements"]["document_status_summary"][0]["uploaded"]) == "1"
    assert str(fields["document_requirements"]["document_status_summary"][0]["validated"]) == "0"


@pytest.mark.django_db
def test_assignment_complete_endpoint_blocks_rejected_required_document():
    assignment, director, course, year = _mk_ready_assignment_for_completion(
        slug="complete_required_rejected",
        course_code="TISRR",
    )
    template = DocumentTemplate.objects.create(
        code="required-rejected",
        name="Documento obrigatório rejeitado",
        file=_mk_file("required-rejected.pdf"),
        course=course,
        school_year=year,
        is_required=True,
    )
    AssignmentDocument.objects.create(
        assignment=assignment,
        name="Documento rejeitado",
        file=_mk_file("rejected.pdf"),
        template=template,
        uploaded_by=director,
        status=AssignmentDocument.Status.REJECTED,
        reviewed_by=director,
        reviewed_at=timezone.now(),
        review_comment="Não cumpre os requisitos.",
    )

    client = APIClient()
    client.force_authenticate(user=director)
    resp = client.post(f"/api/assignments/{assignment.id}/complete/", {}, format="json")

    assert resp.status_code == status.HTTP_409_CONFLICT
    fields = resp.data["error"]["fields"]
    assert fields["document_requirements"]["missing_required"][0]["code"] == template.code
    assert str(fields["document_requirements"]["document_status_summary"][0]["rejected"]) == "1"
    assert str(fields["document_requirements"]["document_status_summary"][0]["validated"]) == "0"


@pytest.mark.django_db
def test_assignment_close_early_endpoint_allows_in_scope_director_from_accepted():
    year = _mk_school_year()
    course = Course.objects.create(name="TIS", code="TISK")
    director = _mk_director(course)
    company = _mk_company(course)
    internship = _mk_internship(course, company, status_value=Internship.STATUS_ACTIVE)

    student, profile = _mk_student("stud_close_early_ok", "stud_close_early_ok@escola.example", profile_course=course)
    enrollment = _mk_enrollment(profile, year, course)
    assignment = InternshipAssignment.objects.create(
        internship=internship,
        enrollment=enrollment,
        proposed_by=director,
        status=InternshipAssignment.STATUS_ACCEPTED,
    )

    client = APIClient()
    client.force_authenticate(user=director)
    resp = client.post(
        f"/api/assignments/{assignment.id}/close-early/",
        {"reason": "Encerramento antecipado por acordo entre as partes."},
        format="json",
    )

    assert resp.status_code == status.HTTP_200_OK
    assignment.refresh_from_db()
    assert assignment.status == InternshipAssignment.STATUS_CLOSED_EARLY
    assert assignment.closed_early_reason == "Encerramento antecipado por acordo entre as partes."
    assert assignment.closed_early_at is not None


@pytest.mark.django_db
def test_assignment_close_early_endpoint_allows_in_scope_director_from_interrupted():
    year = _mk_school_year()
    course = Course.objects.create(name="TIS", code="TISL")
    director = _mk_director(course)
    company = _mk_company(course)
    internship = _mk_internship(course, company, status_value=Internship.STATUS_ACTIVE)

    student, profile = _mk_student("stud_close_early_interrupt", "stud_close_early_interrupt@escola.example", profile_course=course)
    enrollment = _mk_enrollment(profile, year, course)
    assignment = InternshipAssignment.objects.create(
        internship=internship,
        enrollment=enrollment,
        proposed_by=director,
        status=InternshipAssignment.STATUS_INTERRUPTED,
    )

    client = APIClient()
    client.force_authenticate(user=director)
    resp = client.post(
        f"/api/assignments/{assignment.id}/close-early/",
        {"reason": "Interrupção convertida em fecho formal."},
        format="json",
    )

    assert resp.status_code == status.HTTP_200_OK
    assignment.refresh_from_db()
    assert assignment.status == InternshipAssignment.STATUS_CLOSED_EARLY


@pytest.mark.django_db
def test_assignment_close_early_endpoint_rejects_invalid_state():
    year = _mk_school_year()
    course = Course.objects.create(name="TIS", code="TISM")
    director = _mk_director(course)
    company = _mk_company(course)
    internship = _mk_internship(course, company, status_value=Internship.STATUS_COMPLETED)

    student, profile = _mk_student("stud_close_early_done", "stud_close_early_done@escola.example", profile_course=course)
    enrollment = _mk_enrollment(profile, year, course)
    assignment = InternshipAssignment.objects.create(
        internship=internship,
        enrollment=enrollment,
        proposed_by=director,
        status=InternshipAssignment.STATUS_COMPLETED,
    )

    client = APIClient()
    client.force_authenticate(user=director)
    resp = client.post(
        f"/api/assignments/{assignment.id}/close-early/",
        {"reason": "Tentativa inválida."},
        format="json",
    )

    assert resp.status_code == status.HTTP_409_CONFLICT


@pytest.mark.django_db
def test_assignment_close_early_endpoint_requires_reason():
    year = _mk_school_year()
    course = Course.objects.create(name="TIS", code="TISN")
    director = _mk_director(course)
    company = _mk_company(course)
    internship = _mk_internship(course, company, status_value=Internship.STATUS_ACTIVE)

    student, profile = _mk_student("stud_close_early_reason", "stud_close_early_reason@escola.example", profile_course=course)
    enrollment = _mk_enrollment(profile, year, course)
    assignment = InternshipAssignment.objects.create(
        internship=internship,
        enrollment=enrollment,
        proposed_by=director,
        status=InternshipAssignment.STATUS_ACCEPTED,
    )

    client = APIClient()
    client.force_authenticate(user=director)
    resp = client.post(f"/api/assignments/{assignment.id}/close-early/", {"reason": ""}, format="json")

    assert resp.status_code == status.HTTP_400_BAD_REQUEST


@pytest.mark.django_db
def test_assignment_close_early_endpoint_blocks_out_of_scope_director():
    year = _mk_school_year()
    course_a = Course.objects.create(name="TIS", code="TISO")
    course_b = Course.objects.create(name="TUR", code="TURO")
    scoped_director = _mk_director(course_a)
    other_director = _mk_director(course_b)
    company = _mk_company(course_a)
    internship = _mk_internship(course_a, company, status_value=Internship.STATUS_ACTIVE)

    student, profile = _mk_student("stud_close_early_scope", "stud_close_early_scope@escola.example", profile_course=course_a)
    enrollment = _mk_enrollment(profile, year, course_a)
    assignment = InternshipAssignment.objects.create(
        internship=internship,
        enrollment=enrollment,
        proposed_by=scoped_director,
        status=InternshipAssignment.STATUS_ACCEPTED,
    )

    client = APIClient()
    client.force_authenticate(user=other_director)
    resp = client.post(
        f"/api/assignments/{assignment.id}/close-early/",
        {"reason": "Fora de âmbito."},
        format="json",
    )

    assert resp.status_code == status.HTTP_404_NOT_FOUND


@pytest.mark.django_db
def test_assignment_status_patch_rejects_completion_without_enough_approved_minutes():
    year = _mk_school_year()
    course = Course.objects.create(name="TIS", code="TIS")
    director = _mk_director(course)
    company = _mk_company(course)
    internship = _mk_internship(course, company, status_value=Internship.STATUS_ACTIVE)
    internship.required_total_minutes = 180
    internship.save(update_fields=["required_total_minutes"])

    student, profile = _mk_student("stud9", "stud9@escola.example", profile_course=course)
    enrollment = _mk_enrollment(profile, year, course, required_total_minutes=180)
    assignment = InternshipAssignment.objects.create(
        internship=internship,
        enrollment=enrollment,
        proposed_by=director,
        status=InternshipAssignment.STATUS_ACCEPTED,
    )
    TimesheetEntry.objects.create(
        internship=internship,
        student=student,
        academic_year=year.code,
        date=timezone.now().date(),
        start_time="09:00",
        end_time="10:00",
        total_minutes=60,
        status=TimesheetEntry.STATUS_APPROVED,
    )

    client = APIClient()
    client.force_authenticate(user=director)
    resp = client.patch(
        f"/api/assignments/{assignment.id}/",
        {"status": InternshipAssignment.STATUS_COMPLETED},
        format="json",
    )

    assert resp.status_code == status.HTTP_409_CONFLICT
    assignment.refresh_from_db()
    assert assignment.status == InternshipAssignment.STATUS_ACCEPTED


@pytest.mark.django_db
def test_assignment_status_patch_completion_prefers_daily_log_over_legacy_timesheet_overlap():
    year = _mk_school_year()
    course = Course.objects.create(name="TIS", code="TISX")
    director = _mk_director(course)
    company = _mk_company(course)
    internship = _mk_internship(course, company, status_value=Internship.STATUS_ACTIVE)
    internship.required_total_minutes = 600
    internship.save(update_fields=["required_total_minutes"])

    student, profile = _mk_student("stud_overlap", "stud_overlap@escola.example", profile_course=course)
    enrollment = _mk_enrollment(profile, year, course, required_total_minutes=600)
    assignment = InternshipAssignment.objects.create(
        internship=internship,
        enrollment=enrollment,
        proposed_by=director,
        status=InternshipAssignment.STATUS_ACCEPTED,
    )
    InternshipDailyLogEntry.objects.create(
        daily_log=assignment.daily_log,
        assignment=assignment,
        entry_date=timezone.localdate(),
        hours=7,
        activities_summary="Dia aprovado",
        status=InternshipDailyLogEntry.STATUS_APPROVED,
    )
    TimesheetEntry.objects.create(
        internship=internship,
        student=student,
        academic_year=year.code,
        date=timezone.localdate(),
        start_time="09:00",
        end_time="19:00",
        total_minutes=600,
        status=TimesheetEntry.STATUS_APPROVED,
    )

    client = APIClient()
    client.force_authenticate(user=director)
    resp = client.patch(
        f"/api/assignments/{assignment.id}/",
        {"status": InternshipAssignment.STATUS_COMPLETED},
        format="json",
    )

    assert resp.status_code == status.HTTP_409_CONFLICT
    assert "horas/dias/sumários pendentes" in str(resp.data)


@pytest.mark.django_db
def test_assignment_status_patch_rejects_invalid_completion_transition():
    year = _mk_school_year()
    course = Course.objects.create(name="TIS", code="TIS")
    director = _mk_director(course)
    company = _mk_company(course)
    internship = _mk_internship(course, company)

    student, profile = _mk_student("stud10", "stud10@escola.example", profile_course=course)
    enrollment = _mk_enrollment(profile, year, course)
    assignment = InternshipAssignment.objects.create(
        internship=internship,
        enrollment=enrollment,
        proposed_by=director,
        status=InternshipAssignment.STATUS_PROPOSED,
    )

    client = APIClient()
    client.force_authenticate(user=director)
    resp = client.patch(
        f"/api/assignments/{assignment.id}/",
        {"status": InternshipAssignment.STATUS_COMPLETED},
        format="json",
    )

    assert resp.status_code == status.HTTP_400_BAD_REQUEST


@pytest.mark.django_db
def test_assignment_status_patch_rejects_invalid_transition():
    year = _mk_school_year()
    course = Course.objects.create(name="TIS", code="TIS")
    director = _mk_director(course)
    company = _mk_company(course)
    internship = _mk_internship(course, company)

    student, profile = _mk_student("stud8", "stud8@escola.example", profile_course=course)
    enrollment = _mk_enrollment(profile, year, course)
    assignment = InternshipAssignment.objects.create(
        internship=internship,
        enrollment=enrollment,
        proposed_by=director,
        status=InternshipAssignment.STATUS_DECLINED,
    )

    client = APIClient()
    client.force_authenticate(user=director)
    resp = client.patch(
        f"/api/assignments/{assignment.id}/",
        {"status": InternshipAssignment.STATUS_ACCEPTED},
        format="json",
    )

    assert resp.status_code == status.HTTP_400_BAD_REQUEST
    message = (
        resp.data.get("status", [None])[0]
        or resp.data.get("detail")
        or resp.data.get("error", {}).get("detail")
        or str(resp.data)
    )
    assert "Transição inválida" in message


@pytest.mark.django_db
def test_director_in_scope_can_complete_assignment_via_complete_endpoint():
    year = _mk_school_year()
    course = Course.objects.create(name="TIS", code="TISC")
    director = _mk_director(course)
    company = _mk_company(course)
    internship = _mk_internship(course, company, status_value=Internship.STATUS_ACTIVE)

    student, profile = _mk_student("stud_complete_endpoint", "stud_complete_endpoint@escola.example", profile_course=course)
    enrollment = _mk_enrollment(profile, year, course)
    assignment = InternshipAssignment.objects.create(
        internship=internship,
        enrollment=enrollment,
        proposed_by=director,
        status=InternshipAssignment.STATUS_ACCEPTED,
    )
    _approve_all_expected_days(assignment)

    client = APIClient()
    client.force_authenticate(user=director)
    resp = client.post(f"/api/assignments/{assignment.id}/complete/", {}, format="json")

    assert resp.status_code == status.HTTP_200_OK
    assignment.refresh_from_db()
    internship.refresh_from_db()
    assert assignment.status == InternshipAssignment.STATUS_COMPLETED
    assert assignment.responded_at is not None
    assert internship.status == Internship.STATUS_COMPLETED


@pytest.mark.django_db
def test_director_out_of_scope_cannot_complete_assignment_via_complete_endpoint():
    year = _mk_school_year()
    course_a = Course.objects.create(name="TIS", code="TISO")
    course_b = Course.objects.create(name="Tur", code="TURO")
    director_a = _mk_director(course_a)
    director_b = _mk_director(course_b)
    company = _mk_company(course_b)
    internship = _mk_internship(course_b, company, status_value=Internship.STATUS_ACTIVE)

    student, profile = _mk_student("stud_complete_scope", "stud_complete_scope@escola.example", profile_course=course_b)
    enrollment = _mk_enrollment(profile, year, course_b)
    assignment = InternshipAssignment.objects.create(
        internship=internship,
        enrollment=enrollment,
        proposed_by=director_b,
        status=InternshipAssignment.STATUS_ACCEPTED,
    )

    client = APIClient()
    client.force_authenticate(user=director_a)
    resp = client.post(f"/api/assignments/{assignment.id}/complete/", {}, format="json")

    assert resp.status_code == status.HTTP_404_NOT_FOUND


@pytest.mark.django_db
def test_complete_endpoint_rejects_already_completed_assignment_with_conflict():
    year = _mk_school_year()
    course = Course.objects.create(name="TIS", code="TISD")
    director = _mk_director(course)
    company = _mk_company(course)
    internship = _mk_internship(course, company, status_value=Internship.STATUS_COMPLETED)

    student, profile = _mk_student("stud_complete_done", "stud_complete_done@escola.example", profile_course=course)
    enrollment = _mk_enrollment(profile, year, course)
    assignment = InternshipAssignment.objects.create(
        internship=internship,
        enrollment=enrollment,
        proposed_by=director,
        status=InternshipAssignment.STATUS_COMPLETED,
    )

    client = APIClient()
    client.force_authenticate(user=director)
    resp = client.post(f"/api/assignments/{assignment.id}/complete/", {}, format="json")

    assert resp.status_code == status.HTTP_409_CONFLICT


@pytest.mark.django_db
def test_complete_endpoint_rejects_invalid_status_with_conflict():
    year = _mk_school_year()
    course = Course.objects.create(name="TIS", code="TISE")
    director = _mk_director(course)
    company = _mk_company(course)
    internship = _mk_internship(course, company, status_value=Internship.STATUS_APPROVED)

    student, profile = _mk_student("stud_complete_invalid", "stud_complete_invalid@escola.example", profile_course=course)
    enrollment = _mk_enrollment(profile, year, course)
    assignment = InternshipAssignment.objects.create(
        internship=internship,
        enrollment=enrollment,
        proposed_by=director,
        status=InternshipAssignment.STATUS_PROPOSED,
    )

    client = APIClient()
    client.force_authenticate(user=director)
    resp = client.post(f"/api/assignments/{assignment.id}/complete/", {}, format="json")

    assert resp.status_code == status.HTTP_409_CONFLICT


@pytest.mark.django_db
def test_super_director_can_complete_assignment_via_complete_endpoint():
    year = _mk_school_year()
    course = Course.objects.create(name="TIS", code="TISS")
    super_director = _mk_super_director(course)
    company = _mk_company(course)
    internship = _mk_internship(course, company, status_value=Internship.STATUS_ACTIVE)

    student, profile = _mk_student("stud_complete_super", "stud_complete_super@escola.example", profile_course=course)
    enrollment = _mk_enrollment(profile, year, course)
    assignment = InternshipAssignment.objects.create(
        internship=internship,
        enrollment=enrollment,
        proposed_by=super_director,
        status=InternshipAssignment.STATUS_ACCEPTED,
    )
    _approve_all_expected_days(assignment)

    client = APIClient()
    client.force_authenticate(user=super_director)
    resp = client.post(
        f"/api/assignments/{assignment.id}/complete/",
        {},
        format="json",
        HTTP_X_ACTING_CONTEXT="super_director",
    )

    assert resp.status_code == status.HTTP_200_OK
    assignment.refresh_from_db()
    assert assignment.status == InternshipAssignment.STATUS_COMPLETED


@pytest.mark.django_db
def test_assignment_status_patch_rejects_out_of_scope_user():
    year = _mk_school_year()
    course_a = Course.objects.create(name="TIS", code="TIS")
    course_b = Course.objects.create(name="Tur", code="TUR")
    scoped_director = _mk_director(course_a)
    other_director = _mk_director(course_b)
    company = _mk_company(course_a)
    internship = _mk_internship(course_a, company)

    student, profile = _mk_student("stud9", "stud9@escola.example", profile_course=course_a)
    enrollment = _mk_enrollment(profile, year, course_a)
    assignment = InternshipAssignment.objects.create(internship=internship, enrollment=enrollment, proposed_by=scoped_director)

    client = APIClient()
    client.force_authenticate(user=other_director)
    resp = client.patch(
        f"/api/assignments/{assignment.id}/",
        {"status": InternshipAssignment.STATUS_CANCELLED},
        format="json",
    )

    assert resp.status_code == status.HTTP_404_NOT_FOUND


@pytest.mark.django_db
def test_assignment_status_patch_rejects_completed_for_out_of_scope_user():
    year = _mk_school_year()
    course_a = Course.objects.create(name="TIS", code="TIS")
    course_b = Course.objects.create(name="Tur", code="TUR")
    scoped_director = _mk_director(course_a)
    other_director = _mk_director(course_b)
    company = _mk_company(course_a)
    internship = _mk_internship(course_a, company, status_value=Internship.STATUS_ACTIVE)
    internship.required_total_minutes = 60
    internship.save(update_fields=["required_total_minutes"])

    student, profile = _mk_student("stud11", "stud11@escola.example", profile_course=course_a)
    enrollment = _mk_enrollment(profile, year, course_a, required_total_minutes=60)
    assignment = InternshipAssignment.objects.create(
        internship=internship,
        enrollment=enrollment,
        proposed_by=scoped_director,
        status=InternshipAssignment.STATUS_ACCEPTED,
    )
    TimesheetEntry.objects.create(
        internship=internship,
        student=student,
        academic_year=year.code,
        date=timezone.now().date(),
        start_time="09:00",
        end_time="10:00",
        total_minutes=60,
        status=TimesheetEntry.STATUS_APPROVED,
    )

    client = APIClient()
    client.force_authenticate(user=other_director)
    resp = client.patch(
        f"/api/assignments/{assignment.id}/",
        {"status": InternshipAssignment.STATUS_COMPLETED},
        format="json",
    )

    assert resp.status_code == status.HTTP_404_NOT_FOUND
