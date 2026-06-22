from datetime import date

import pytest
from django.db import IntegrityError
from rest_framework import status
from rest_framework.test import APIClient

from internships.models import Internship, InternshipAssignment, InternshipContinuationDecision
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
    StudentEnrollmentTransitionDecision,
    StudentProfile,
    TechnicianCourse,
    User,
)


def _mk_class_group(course, school_year, *, curricular_year=2, code="T"):
    from tests.helpers.director_scope import ensure_class_group
    return ensure_class_group(
        course,
        school_year=school_year,
        curricular_year=curricular_year,
        code=code,
    )


def _mk_school_year(code, start, end, status_value):
    return SchoolYear.objects.create(code=code, starts_on=start, ends_on=end, status=status_value)


def _mk_super_director_group(super_director, school_year, courses):
    group = OperationalGroup.objects.create(name=f"Grupo {school_year.code}", is_active=True)
    OperationalGroupMembership.objects.create(
        group=group,
        user=super_director,
        role_in_group=OperationalGroupMembership.ROLE_SUPERVISOR,
    )
    for course in courses:
        OperationalGroupCourse.objects.create(group=group, course=course)
    return group


def _mk_director_group(director, school_year, courses):
    from tests.helpers.director_scope import assign_director_to_course, ensure_operational_group

    group = ensure_operational_group(
        f"Grupo diretor {director.username} {school_year.code}",
        director=director,
    )
    for course in courses:
        assign_director_to_course(
            director,
            course,
            school_year=school_year,
            curricular_year=2,
            class_group_code=f"2A-{course.code}-{director.username}-{school_year.code}",
            group_name=group.name,
        )
    return group


def _assign_director_to_class_group(group_course, director, curricular_year, class_group):
    year, _ = CurricularYear.objects.get_or_create(
        value=curricular_year,
        defaults={"label": f"{curricular_year}.º ano", "ordering": curricular_year, "is_active": True},
    )
    return OperationalGroupCourseDirectorAssignment.objects.create(
        group_course=group_course,
        curricular_year=year,
        class_group=class_group,
        director=director,
    )


def _mk_company(name="Empresa Continuidade"):
    company_user = User.objects.create_user(
        username=f"company_{name.lower().replace(' ', '_')}",
        email=f"company_{name.lower().replace(' ', '_')}@example.com",
        role="company",
        password="pass",
    )
    return CompanyProfile.objects.create(
        user=company_user,
        nif="912345678",
        legal_name=name,
        company_email=company_user.email,
        contact_name="Contacto",
        contact_email=company_user.email,
        status=CompanyProfile.STATUS_APPROVED,
        activation_status=CompanyProfile.ACTIVATION_ACTIVE,
    )


@pytest.mark.django_db
def test_student_enrollment_unique_per_student_profile_and_school_year():
    year = _mk_school_year("2025/2026", date(2025, 9, 1), date(2026, 8, 31), "active")
    course = Course.objects.create(name="TIS", code="TIS")
    student = User.objects.create_user(username="u1", email="u1@escola.example", role="student", password="pass")
    profile = StudentProfile.objects.create(user=student, course=course, curso=course.name)

    StudentEnrollment.objects.create(student_profile=profile, school_year=year, course=course)
    with pytest.raises(IntegrityError):
        StudentEnrollment.objects.create(student_profile=profile, school_year=year, course=course)


@pytest.mark.django_db
def test_enrollments_list_defaults_to_active_school_year():
    active = _mk_school_year("2025/2026", date(2025, 9, 1), date(2026, 8, 31), "active")
    prev = _mk_school_year("2024/2025", date(2024, 9, 1), date(2025, 8, 31), "closed")
    course = Course.objects.create(name="ENG", code="ENG")

    director = User.objects.create_user(username="dir_e", email="dir_e@escola.example", role="director", password="pass")
    _mk_director_group(director, active, [course])
    _mk_director_group(director, prev, [course])

    s1 = User.objects.create_user(username="se1", email="se1@escola.example", role="student", password="pass")
    s2 = User.objects.create_user(username="se2", email="se2@escola.example", role="student", password="pass")
    p1 = StudentProfile.objects.create(user=s1, course=course, curso=course.name)
    p2 = StudentProfile.objects.create(user=s2, course=course, curso=course.name)
    cg_active = _mk_class_group(course, active, curricular_year=2, code=f"2A-{course.code}-{director.username}-{active.code}")
    cg_prev = _mk_class_group(course, prev, curricular_year=2, code=f"2A-{course.code}-{director.username}-{prev.code}")
    StudentEnrollment.objects.create(student_profile=p1, school_year=active, course=course, class_group=cg_active.code, class_group_ref=cg_active, curricular_year=2)
    StudentEnrollment.objects.create(student_profile=p2, school_year=prev, course=course, class_group=cg_prev.code, class_group_ref=cg_prev, curricular_year=2)

    client = APIClient()
    client.force_authenticate(director)
    resp = client.get("/api/enrollments/")
    assert resp.status_code == status.HTTP_200_OK
    assert resp.data["count"] == 1
    assert resp.data["results"][0]["school_year"] == "2025/2026"


@pytest.mark.django_db
def test_create_enrollment_rejects_unsupported_curricular_year():
    year = _mk_school_year("2032/2033", date(2032, 9, 1), date(2033, 8, 31), "active")
    course = Course.objects.create(name="Informática", code="INF-ENR4")
    CurricularYear.objects.update_or_create(value=4, defaults={"label": "4.º ano", "ordering": 4, "is_active": True})
    super_director = User.objects.create_user(username="sup_enr4", email="sup_enr4@escola.example", role="super_director", password="pass")
    _mk_super_director_group(super_director, year, [course])
    student = User.objects.create_user(username="stu_enr4", email="stu_enr4@escola.example", role="student", password="pass")
    class_group = _mk_class_group(course, year, curricular_year=3, code="3INF-A")

    client = APIClient()
    client.force_authenticate(super_director)
    resp = client.post(
        "/api/enrollments/",
        {
            "student_id": student.id,
            "school_year_id": year.id,
            "course": course.id,
            "class_group_ref_id": class_group.id,
            "curricular_year": 4,
            "status": StudentEnrollment.STATUS_ENROLLED,
        },
        format="json",
        HTTP_X_ACTING_CONTEXT="super_director",
    )

    assert resp.status_code == status.HTTP_400_BAD_REQUEST
    assert "curricular_year" in str(resp.data)


@pytest.mark.django_db
def test_enrollments_list_requested_school_year_for_director():
    active = _mk_school_year("2025/2026", date(2025, 9, 1), date(2026, 8, 31), "active")
    prev = _mk_school_year("2024/2025", date(2024, 9, 1), date(2025, 8, 31), "closed")
    course = Course.objects.create(name="MEC", code="MEC")

    director = User.objects.create_user(username="dir_y", email="dir_y@escola.example", role="director", password="pass")
    _mk_director_group(director, active, [course])
    _mk_director_group(director, prev, [course])

    student = User.objects.create_user(username="st_y", email="st_y@escola.example", role="student", password="pass")
    profile = StudentProfile.objects.create(user=student, course=course, curso=course.name)
    cg_prev = _mk_class_group(course, prev, curricular_year=2, code=f"2A-{course.code}-{director.username}-{prev.code}")
    StudentEnrollment.objects.create(student_profile=profile, school_year=prev, course=course, class_group=cg_prev.code, class_group_ref=cg_prev, curricular_year=2)

    client = APIClient()
    client.force_authenticate(director)
    resp = client.get("/api/enrollments/?school_year=2024/2025")
    assert resp.status_code == status.HTTP_200_OK
    assert resp.data["count"] == 1
    assert resp.data["results"][0]["school_year"] == "2024/2025"


@pytest.mark.django_db
def test_enrollments_list_technician_is_course_scoped_for_year():
    year = _mk_school_year("2025/2026", date(2025, 9, 1), date(2026, 8, 31), "active")
    course_a = Course.objects.create(name="A", code="A")
    course_b = Course.objects.create(name="B", code="B")

    technician = User.objects.create_user(
        username="tech_e",
        email="tech_e@escola.example",
        role="staff_technician",
        password="pass",
    )
    TechnicianCourse.objects.create(technician=technician, course=course_a, school_year=year, is_active=True)

    s1 = User.objects.create_user(username="ta", email="ta@escola.example", role="student", password="pass")
    s2 = User.objects.create_user(username="tb", email="tb@escola.example", role="student", password="pass")
    p1 = StudentProfile.objects.create(user=s1, course=course_a, curso=course_a.name)
    p2 = StudentProfile.objects.create(user=s2, course=course_b, curso=course_b.name)
    StudentEnrollment.objects.create(student_profile=p1, school_year=year, course=course_a)
    StudentEnrollment.objects.create(student_profile=p2, school_year=year, course=course_b)

    client = APIClient()
    client.force_authenticate(technician)
    resp = client.get("/api/enrollments/")
    assert resp.status_code == status.HTTP_200_OK
    assert resp.data["count"] == 1
    assert resp.data["results"][0]["course_name"] == "A"


@pytest.mark.django_db
def test_super_director_student_detail_returns_scoped_enrollment_history():
    active = _mk_school_year("2025/2026", date(2025, 9, 1), date(2026, 8, 31), "active")
    prev = _mk_school_year("2024/2025", date(2024, 9, 1), date(2025, 8, 31), "closed")
    course = Course.objects.create(name="GPSI", code="GPSI")
    super_director = User.objects.create_user(
        username="sup_students",
        email="sup_students@escola.example",
        role="super_director",
        password="pass",
    )
    _mk_super_director_group(super_director, active, [course])
    _mk_super_director_group(super_director, prev, [course])

    student = User.objects.create_user(username="stu_hist", email="stu_hist@escola.example", role="student", password="pass")
    profile = StudentProfile.objects.create(user=student, course=course, curso=course.name, student_number="50001")
    StudentEnrollment.objects.create(student_profile=profile, school_year=active, course=course, class_group="A", curricular_year=2)
    StudentEnrollment.objects.create(student_profile=profile, school_year=prev, course=course, class_group="B", curricular_year=1)

    client = APIClient()
    client.force_authenticate(super_director)
    resp = client.get(f"/api/students/{student.id}/", {"school_year": active.code})

    assert resp.status_code == status.HTTP_200_OK
    assert resp.data["email"] == student.email
    assert resp.data["current_enrollment"]["school_year"] == active.code
    assert len(resp.data["enrollment_history"]) == 2
    assert resp.data["enrollment_history"][0]["class_group"] in {"A", "B"}


@pytest.mark.django_db
def test_super_director_can_create_enrollment_and_sync_current_profile_fields():
    active = _mk_school_year("2025/2026", date(2025, 9, 1), date(2026, 8, 31), "active")
    course = Course.objects.create(name="GPSI", code="GPSI-CREATE")
    super_director = User.objects.create_user(
        username="sup_enr_create",
        email="sup_enr_create@escola.example",
        role="super_director",
        password="pass",
    )
    _mk_super_director_group(super_director, active, [course])
    student = User.objects.create_user(username="stu_create", email="stu_create@escola.example", role="student", password="pass")
    profile = StudentProfile.objects.create(user=student, student_number="70001")
    class_group = _mk_class_group(course, active, curricular_year=2, code="T")

    client = APIClient()
    client.force_authenticate(super_director)
    resp = client.post(
        "/api/enrollments/",
        {
            "student_id": student.id,
            "school_year_id": active.id,
            "course": course.id,
            "class_group_ref_id": class_group.id,
            "curricular_year": 2,
            "status": StudentEnrollment.STATUS_ENROLLED,
        },
        format="json",
    )

    assert resp.status_code == status.HTTP_201_CREATED
    enrollment = StudentEnrollment.objects.get(student_profile=profile, school_year=active)
    profile.refresh_from_db()
    assert enrollment.course == course
    # ``class_group`` is the cached derived code: year=2 -> "11" + turma "T".
    assert enrollment.class_group == "11T"
    assert enrollment.curricular_year == 2
    assert profile.course == course
    assert profile.class_group == "11T"
    assert profile.ano == 2
    assert profile.school_year == active.code


@pytest.mark.django_db
def test_create_enrollment_rejects_manual_class_group_text():
    active = _mk_school_year("2034/2035", date(2034, 9, 1), date(2035, 8, 31), "active")
    course = Course.objects.create(name="GPSI", code="GPSI-MANUAL")
    super_director = User.objects.create_user(
        username="sup_enr_manual",
        email="sup_enr_manual@escola.example",
        role="super_director",
        password="pass",
    )
    _mk_super_director_group(super_director, active, [course])
    student = User.objects.create_user(username="stu_manual", email="stu_manual@escola.example", role="student", password="pass")
    class_group = ClassGroup.objects.create(school_year=active, course=course, curricular_year=2, code="2A", label="2.º A")

    client = APIClient()
    client.force_authenticate(super_director)
    resp = client.post(
        "/api/enrollments/",
        {
            "student_id": student.id,
            "school_year_id": active.id,
            "course": course.id,
            "class_group": "2A",
            "class_group_ref_id": class_group.id,
            "curricular_year": 2,
            "status": StudentEnrollment.STATUS_ENROLLED,
        },
        format="json",
    )

    assert resp.status_code == status.HTTP_400_BAD_REQUEST
    assert "class_group" in resp.data["error"]["fields"]


@pytest.mark.django_db
def test_super_director_can_update_enrollment_and_preserve_other_year_history():
    active = _mk_school_year("2025/2026", date(2025, 9, 1), date(2026, 8, 31), "active")
    prev = _mk_school_year("2024/2025", date(2024, 9, 1), date(2025, 8, 31), "closed")
    course_a = Course.objects.create(name="A", code="A-UPD")
    course_b = Course.objects.create(name="B", code="B-UPD")
    super_director = User.objects.create_user(
        username="sup_enr_update",
        email="sup_enr_update@escola.example",
        role="super_director",
        password="pass",
    )
    _mk_super_director_group(super_director, active, [course_a, course_b])
    _mk_super_director_group(super_director, prev, [course_a])
    student = User.objects.create_user(username="stu_update", email="stu_update@escola.example", role="student", password="pass")
    profile = StudentProfile.objects.create(user=student, course=course_a, curso=course_a.name, class_group="OLD", ano=1, school_year=active.code)
    prev_enrollment = StudentEnrollment.objects.create(
        student_profile=profile,
        school_year=prev,
        course=course_a,
        class_group="A",
        curricular_year=1,
    )
    current_enrollment = StudentEnrollment.objects.create(
        student_profile=profile,
        school_year=active,
        course=course_a,
        class_group="B",
        curricular_year=2,
    )
    target_class_group = _mk_class_group(course_b, active, curricular_year=3, code="C")

    client = APIClient()
    client.force_authenticate(super_director)
    resp = client.patch(
        f"/api/enrollments/{current_enrollment.id}/",
        {
            "course": course_b.id,
            "class_group_ref_id": target_class_group.id,
            "curricular_year": 3,
            "status": StudentEnrollment.STATUS_SUSPENDED,
        },
        format="json",
    )

    assert resp.status_code == status.HTTP_200_OK
    current_enrollment.refresh_from_db()
    prev_enrollment.refresh_from_db()
    profile.refresh_from_db()
    assert current_enrollment.course == course_b
    # ``class_group`` mirrors the derived code on the referenced turma:
    # year=3 -> "12" + base "C".
    assert current_enrollment.class_group == "12C"
    assert current_enrollment.curricular_year == 3
    assert current_enrollment.status == StudentEnrollment.STATUS_SUSPENDED
    assert prev_enrollment.course == course_a
    assert prev_enrollment.class_group == "A"
    assert profile.course == course_b
    assert profile.class_group == "12C"
    assert profile.ano == 3


@pytest.mark.django_db
def test_enrollment_detail_requires_matching_school_year_context():
    active = _mk_school_year("2025/2026", date(2025, 9, 1), date(2026, 8, 31), "active")
    prev = _mk_school_year("2024/2025", date(2024, 9, 1), date(2025, 8, 31), "closed")
    course = Course.objects.create(name="GPSI", code="GPSI-DETAIL")
    super_director = User.objects.create_user(
        username="sup_enr_detail",
        email="sup_enr_detail@escola.example",
        role="super_director",
        password="pass",
    )
    _mk_super_director_group(super_director, active, [course])
    _mk_super_director_group(super_director, prev, [course])
    student = User.objects.create_user(username="stu_detail_enr", email="stu_detail_enr@escola.example", role="student", password="pass")
    profile = StudentProfile.objects.create(user=student, course=course, curso=course.name)
    current_enrollment = StudentEnrollment.objects.create(
        student_profile=profile,
        school_year=active,
        course=course,
        class_group="A",
        curricular_year=2,
    )
    previous_enrollment = StudentEnrollment.objects.create(
        student_profile=profile,
        school_year=prev,
        course=course,
        class_group="B",
        curricular_year=1,
    )

    client = APIClient()
    client.force_authenticate(super_director)

    current_resp = client.get(f"/api/enrollments/{current_enrollment.id}/")
    assert current_resp.status_code == status.HTTP_200_OK
    assert current_resp.data["id"] == current_enrollment.id

    blocked_resp = client.get(f"/api/enrollments/{previous_enrollment.id}/")
    assert blocked_resp.status_code == status.HTTP_404_NOT_FOUND

    previous_resp = client.get(
        f"/api/enrollments/{previous_enrollment.id}/",
        {"school_year": prev.code},
    )
    assert previous_resp.status_code == status.HTTP_200_OK
    assert previous_resp.data["id"] == previous_enrollment.id


@pytest.mark.django_db
def test_create_enrollment_rejects_duplicate_student_school_year():
    active = _mk_school_year("2025/2026", date(2025, 9, 1), date(2026, 8, 31), "active")
    course = Course.objects.create(name="GPSI", code="GPSI-DUP")
    super_director = User.objects.create_user(
        username="sup_enr_dup",
        email="sup_enr_dup@escola.example",
        role="super_director",
        password="pass",
    )
    _mk_super_director_group(super_director, active, [course])
    student = User.objects.create_user(username="stu_dup", email="stu_dup@escola.example", role="student", password="pass")
    profile = StudentProfile.objects.create(user=student, course=course, curso=course.name)
    StudentEnrollment.objects.create(student_profile=profile, school_year=active, course=course)
    class_group = _mk_class_group(course, active, curricular_year=2, code="T")

    client = APIClient()
    client.force_authenticate(super_director)
    resp = client.post(
        "/api/enrollments/",
        {
            "student_id": student.id,
            "school_year_id": active.id,
            "course": course.id,
            "class_group_ref_id": class_group.id,
            "curricular_year": 2,
            "status": StudentEnrollment.STATUS_ENROLLED,
        },
        format="json",
    )

    assert resp.status_code == status.HTTP_400_BAD_REQUEST
    assert "school_year_id" in resp.data["error"]["fields"]


@pytest.mark.django_db
def test_super_director_can_enroll_into_any_course_globally():
    # Updated contract: ``super_director`` has global access. A SuperDC who
    # supervises group A must still be able to enroll a student into a
    # course covered by an unrelated group, because the SuperDC scope no
    # longer depends on supervisor memberships.
    active = _mk_school_year("2025/2026", date(2025, 9, 1), date(2026, 8, 31), "active")
    course_a = Course.objects.create(name="GPSI", code="GPSI-SCOPE")
    course_b = Course.objects.create(name="MEC", code="MEC-SCOPE")
    super_director = User.objects.create_user(
        username="sup_enr_scope",
        email="sup_enr_scope@escola.example",
        role="super_director",
        password="pass",
    )
    _mk_super_director_group(super_director, active, [course_a])
    student = User.objects.create_user(username="stu_scope", email="stu_scope@escola.example", role="student", password="pass")
    StudentProfile.objects.create(user=student)
    target_class_group = _mk_class_group(course_b, active, curricular_year=1, code="T")

    client = APIClient()
    client.force_authenticate(super_director)
    resp = client.post(
        "/api/enrollments/",
        {
            "student_id": student.id,
            "school_year_id": active.id,
            "course": course_b.id,
            "class_group_ref_id": target_class_group.id,
            "curricular_year": 1,
            "status": StudentEnrollment.STATUS_ENROLLED,
        },
        format="json",
    )

    assert resp.status_code == status.HTTP_201_CREATED, resp.data


@pytest.mark.django_db
def test_super_director_can_renew_enrollment_with_approved_internship_continuation():
    previous_year = _mk_school_year("2025/2026", date(2025, 9, 1), date(2026, 8, 31), "closed")
    next_year = _mk_school_year("2026/2027", date(2026, 9, 1), date(2027, 8, 31), "active")
    course = Course.objects.create(name="Informática", code="INF-RENEW")
    super_director = User.objects.create_user(
        username="sup_enr_renew",
        email="sup_enr_renew@escola.example",
        role="super_director",
        password="pass",
    )
    _mk_super_director_group(super_director, previous_year, [course])
    _mk_super_director_group(super_director, next_year, [course])
    student = User.objects.create_user(username="stu_renew", email="stu_renew@escola.example", role="student", password="pass")
    profile = StudentProfile.objects.create(user=student, course=course, curso=course.name, school_year=previous_year.code)
    previous_enrollment = StudentEnrollment.objects.create(
        student_profile=profile,
        school_year=previous_year,
        course=course,
        class_group="1A",
        curricular_year=1,
    )
    target_class_group = _mk_class_group(course, next_year, curricular_year=2, code="2A")
    internship = Internship.objects.create(
        company=_mk_company("Empresa Renovacao"),
        course=course,
        school_year=previous_year,
        title="Estágio fase 1",
        description="Continuidade",
        slots=1,
        status=Internship.STATUS_ACTIVE,
    )
    assignment = InternshipAssignment.objects.create(
        internship=internship,
        enrollment=previous_enrollment,
        status=InternshipAssignment.STATUS_COMPLETED,
        proposed_by=super_director,
    )

    client = APIClient()
    client.force_authenticate(super_director)
    resp = client.post(
        "/api/enrollments/renew/",
        {
            "student_id": student.id,
            "previous_enrollment_id": previous_enrollment.id,
            "school_year_id": next_year.id,
            "course": course.id,
            "class_group_ref_id": target_class_group.id,
            "curricular_year": 2,
            "status": StudentEnrollment.STATUS_ENROLLED,
            "continuation_assignment_id": str(assignment.id),
            "continuation_status": "approved",
            "continuation_note": "Abrir continuidade da segunda fase.",
        },
        format="json",
    )

    assert resp.status_code == status.HTTP_201_CREATED
    next_enrollment = StudentEnrollment.objects.get(student_profile=profile, school_year=next_year)
    decision = InternshipContinuationDecision.objects.get(next_enrollment=next_enrollment)
    profile.refresh_from_db()
    assert next_enrollment.curricular_year == 2
    # Derived code: year=2 -> "11" + base "A" (stripped from "2A" by the helper).
    assert next_enrollment.class_group == "11A"
    assert next_enrollment.class_group_ref == target_class_group
    assert decision.previous_enrollment == previous_enrollment
    assert decision.previous_assignment == assignment
    assert decision.status == InternshipContinuationDecision.STATUS_APPROVED
    assert decision.decided_by == super_director
    assert profile.school_year == next_year.code
    assert profile.ano == 2


@pytest.mark.django_db
def test_director_can_renew_failed_student_without_internship_continuation_in_allowed_curricular_year():
    from tests.helpers.director_scope import assign_director_to_course

    previous_year = _mk_school_year("2025/2026", date(2025, 9, 1), date(2026, 8, 31), "closed")
    next_year = _mk_school_year("2026/2027", date(2026, 9, 1), date(2027, 8, 31), "active")
    course = Course.objects.create(name="Informática", code="INF-FAIL")
    director = User.objects.create_user(
        username="dir_enr_renew",
        email="dir_enr_renew@escola.example",
        role="director",
        password="pass",
    )
    previous_class_group = _mk_class_group(course, previous_year, curricular_year=2, code="2A")
    target_class_group = _mk_class_group(course, next_year, curricular_year=2, code="2B")
    assign_director_to_course(
        director,
        course,
        school_year=previous_year,
        curricular_year=2,
        class_group=previous_class_group,
        group_name="Grupo INF-FAIL anterior",
    )
    assign_director_to_course(
        director,
        course,
        school_year=next_year,
        curricular_year=2,
        class_group=target_class_group,
        group_name="Grupo INF-FAIL próximo",
    )
    student = User.objects.create_user(username="stu_fail", email="stu_fail@escola.example", role="student", password="pass")
    profile = StudentProfile.objects.create(user=student, course=course, curso=course.name, school_year=previous_year.code)
    previous_enrollment = StudentEnrollment.objects.create(
        student_profile=profile,
        school_year=previous_year,
        course=course,
        class_group="2A",
        class_group_ref=previous_class_group,
        curricular_year=2,
    )

    client = APIClient()
    client.force_authenticate(director)
    resp = client.post(
        "/api/enrollments/renew/",
        {
            "student_id": student.id,
            "previous_enrollment_id": previous_enrollment.id,
            "school_year_id": next_year.id,
            "course": course.id,
            "class_group_ref_id": target_class_group.id,
            "curricular_year": 2,
            "status": StudentEnrollment.STATUS_ENROLLED,
            "continuation_status": "rejected",
            "continuation_note": "Aluno repete o ano; não abrir continuidade automática.",
        },
        format="json",
        HTTP_X_ACTING_CONTEXT="director",
    )

    assert resp.status_code == status.HTTP_201_CREATED
    next_enrollment = StudentEnrollment.objects.get(student_profile=profile, school_year=next_year)
    decision = InternshipContinuationDecision.objects.get(next_enrollment=next_enrollment)
    assert next_enrollment.curricular_year == 2
    assert next_enrollment.class_group == "11B"
    assert next_enrollment.class_group_ref == target_class_group
    assert decision.status == InternshipContinuationDecision.STATUS_REJECTED
    assert decision.previous_assignment is None


@pytest.mark.django_db
def test_director_cannot_renew_enrollment_outside_next_curricular_year_scope():
    from tests.helpers.director_scope import assign_director_to_course

    previous_year = _mk_school_year("2025/2026", date(2025, 9, 1), date(2026, 8, 31), "closed")
    next_year = _mk_school_year("2026/2027", date(2026, 9, 1), date(2027, 8, 31), "active")
    course = Course.objects.create(name="Informática", code="INF-BLOCK")
    director = User.objects.create_user(
        username="dir_enr_block",
        email="dir_enr_block@escola.example",
        role="director",
        password="pass",
    )
    previous_class_group = _mk_class_group(course, previous_year, curricular_year=2, code="2A")
    next_year_class_group = _mk_class_group(course, next_year, curricular_year=2, code="2A-next")
    assign_director_to_course(
        director,
        course,
        school_year=previous_year,
        curricular_year=2,
        class_group=previous_class_group,
        group_name="Grupo bloqueio anterior",
    )
    assign_director_to_course(
        director,
        course,
        school_year=next_year,
        curricular_year=2,
        class_group=next_year_class_group,
        group_name="Grupo bloqueio próximo",
    )
    student = User.objects.create_user(username="stu_block", email="stu_block@escola.example", role="student", password="pass")
    profile = StudentProfile.objects.create(user=student, course=course, curso=course.name)
    previous_enrollment = StudentEnrollment.objects.create(
        student_profile=profile,
        school_year=previous_year,
        course=course,
        class_group="2A",
        class_group_ref=previous_class_group,
        curricular_year=2,
    )
    target_class_group = _mk_class_group(course, next_year, curricular_year=3, code="3A")

    client = APIClient()
    client.force_authenticate(director)
    resp = client.post(
        "/api/enrollments/renew/",
        {
            "student_id": student.id,
            "previous_enrollment_id": previous_enrollment.id,
            "school_year_id": next_year.id,
            "course": course.id,
            "class_group_ref_id": target_class_group.id,
            "curricular_year": 3,
            "status": StudentEnrollment.STATUS_ENROLLED,
        },
        format="json",
        HTTP_X_ACTING_CONTEXT="director",
    )

    assert resp.status_code == status.HTTP_400_BAD_REQUEST
    assert "curricular_year" in resp.data["error"]["fields"]
    assert not StudentEnrollment.objects.filter(student_profile=profile, school_year=next_year).exists()


@pytest.mark.django_db
def test_director_previews_and_confirms_bulk_year_transition_for_allowed_target_scope():
    from tests.helpers.director_scope import assign_director_to_course

    previous_year = _mk_school_year("2025/2026", date(2025, 9, 1), date(2026, 8, 31), "closed")
    next_year = _mk_school_year("2026/2027", date(2026, 9, 1), date(2027, 8, 31), "active")
    course = Course.objects.create(name="Informática", code="INF-BULK")
    director = User.objects.create_user(
        username="dir_bulk_transition",
        email="dir_bulk_transition@escola.example",
        role="director",
        password="pass",
    )
    source_class_group = _mk_class_group(course, previous_year, curricular_year=2, code="INF-A")
    target_class_group = _mk_class_group(course, next_year, curricular_year=3, code="INF-A")
    assign_director_to_course(
        director,
        course,
        school_year=previous_year,
        curricular_year=2,
        class_group=source_class_group,
        group_name="Grupo bulk anterior",
    )
    assign_director_to_course(
        director,
        course,
        school_year=next_year,
        curricular_year=3,
        class_group=target_class_group,
        group_name="Grupo bulk próximo",
    )

    students = []
    for index in range(2):
        student = User.objects.create_user(
            username=f"stu_bulk_{index}",
            email=f"stu_bulk_{index}@escola.example",
            role="student",
            password="pass",
        )
        profile = StudentProfile.objects.create(user=student, course=course, curso=course.name)
        enrollment = StudentEnrollment.objects.create(
            student_profile=profile,
            school_year=previous_year,
            course=course,
            class_group="12INF-A",
            class_group_ref=source_class_group,
            curricular_year=2,
        )
        students.append((student, profile, enrollment))

    existing_student = User.objects.create_user(
        username="stu_bulk_existing",
        email="stu_bulk_existing@escola.example",
        role="student",
        password="pass",
    )
    existing_profile = StudentProfile.objects.create(user=existing_student, course=course, curso=course.name)
    existing_previous = StudentEnrollment.objects.create(
        student_profile=existing_profile,
        school_year=previous_year,
        course=course,
        class_group="12INF-A",
        class_group_ref=source_class_group,
        curricular_year=2,
    )
    StudentEnrollment.objects.create(
        student_profile=existing_profile,
        school_year=next_year,
        course=course,
        class_group="13INF-A",
        class_group_ref=target_class_group,
        curricular_year=3,
    )

    client = APIClient()
    client.force_authenticate(director)
    preview = client.get(
        "/api/enrollments/transitions/",
        {
            "source_school_year": previous_year.code,
            "target_school_year": next_year.code,
            "course_id": course.id,
            "curricular_year": 2,
            "class_group": "12INF-A",
        },
        HTTP_X_ACTING_CONTEXT="director",
    )

    assert preview.status_code == status.HTTP_200_OK
    assert preview.data["count"] == 3
    assert preview.data["eligible_count"] == 2
    assert all(row["suggested_action"] == "progress" for row in preview.data["results"])
    assert any(row["previous_enrollment_id"] == existing_previous.id and not row["eligible"] for row in preview.data["results"])
    transitions = [
        {"previous_enrollment_id": row["previous_enrollment_id"], "action": "progress"}
        for row in preview.data["results"]
        if row["eligible"]
    ]

    confirm = client.post(
        "/api/enrollments/transitions/",
        {
            "source_school_year": previous_year.code,
            "target_school_year": next_year.code,
            "course_id": course.id,
            "curricular_year": 2,
            "class_group": "12INF-A",
            "target_class_group_id": target_class_group.id,
            "transitions": transitions,
        },
        format="json",
        HTTP_X_ACTING_CONTEXT="director",
    )

    assert confirm.status_code == status.HTTP_200_OK
    assert confirm.data["created_count"] == 2
    assert confirm.data["skipped_count"] == 0
    for _student, profile, _previous in students:
        next_enrollment = StudentEnrollment.objects.get(student_profile=profile, school_year=next_year)
        assert next_enrollment.curricular_year == 3
        # Derived code for year=3 + base "INF-A" -> "12INF-A".
        assert next_enrollment.class_group == "12INF-A"
        assert next_enrollment.class_group_ref == target_class_group


@pytest.mark.django_db
def test_director_bulk_year_transition_confirm_rejects_target_curricular_year_outside_scope():
    previous_year = _mk_school_year("2025/2026", date(2025, 9, 1), date(2026, 8, 31), "closed")
    next_year = _mk_school_year("2026/2027", date(2026, 9, 1), date(2027, 8, 31), "active")
    course = Course.objects.create(name="Informática", code="INF-BULK-BLOCK")
    year_two, _ = CurricularYear.objects.get_or_create(value=2, defaults={"label": "2.º ano", "ordering": 2})
    director = User.objects.create_user(
        username="dir_bulk_block",
        email="dir_bulk_block@escola.example",
        role="director",
        password="pass",
    )
    target_link = OperationalGroupCourse.objects.create(
        group=_mk_director_group(director, next_year, []),
        course=course,
    )
    target_link.curricular_years.add(year_two)
    source_link = OperationalGroupCourse.objects.create(
        group=_mk_director_group(director, previous_year, []),
        course=course,
    )
    source_link.curricular_years.add(year_two)
    target_class_group = _mk_class_group(course, next_year, curricular_year=3, code="3INF-A")
    student = User.objects.create_user(username="stu_target_block", email="stu_target_block@escola.example", role="student", password="pass")
    profile = StudentProfile.objects.create(user=student, course=course, curso=course.name)
    enrollment = StudentEnrollment.objects.create(
        student_profile=profile,
        school_year=previous_year,
        course=course,
        class_group="2INF-A",
        curricular_year=2,
    )

    client = APIClient()
    client.force_authenticate(director)
    resp = client.post(
        "/api/enrollments/transitions/",
        {
            "source_school_year": previous_year.code,
            "target_school_year": next_year.code,
            "course_id": course.id,
            "curricular_year": 2,
            "transitions": [
                {
                    "previous_enrollment_id": enrollment.id,
                    "action": "progress",
                    "target_class_group_id": target_class_group.id,
                }
            ],
        },
        format="json",
        HTTP_X_ACTING_CONTEXT="director",
    )

    assert resp.status_code == status.HTTP_403_FORBIDDEN
    assert not StudentEnrollment.objects.filter(student_profile=profile, school_year=next_year).exists()


@pytest.mark.django_db
def test_final_year_student_previews_and_confirms_completion_without_new_enrollment():
    from tests.helpers.director_scope import assign_director_to_course

    previous_year = _mk_school_year("2026/2027", date(2026, 9, 1), date(2027, 8, 31), "closed")
    next_year = _mk_school_year("2027/2028", date(2027, 9, 1), date(2028, 8, 31), "active")
    course = Course.objects.create(name="Informática", code="INF-FINAL", final_curricular_year=3)
    director = User.objects.create_user(username="dir_final", email="dir_final@escola.example", role="director", password="pass")
    source_class_group = _mk_class_group(course, previous_year, curricular_year=3, code="3INF-A")
    next_year_class_group = _mk_class_group(course, next_year, curricular_year=3, code="3INF-A-next")
    assign_director_to_course(
        director,
        course,
        school_year=previous_year,
        curricular_year=3,
        class_group=source_class_group,
        group_name="Grupo final anterior",
    )
    assign_director_to_course(
        director,
        course,
        school_year=next_year,
        curricular_year=3,
        class_group=next_year_class_group,
        group_name="Grupo final próximo",
    )
    student = User.objects.create_user(username="stu_final", email="stu_final@escola.example", role="student", password="pass")
    profile = StudentProfile.objects.create(user=student, course=course, curso=course.name)
    enrollment = StudentEnrollment.objects.create(
        student_profile=profile,
        school_year=previous_year,
        course=course,
        class_group="3INF-A",
        class_group_ref=source_class_group,
        curricular_year=3,
    )

    client = APIClient()
    client.force_authenticate(director)
    preview = client.get(
        "/api/enrollments/transitions/",
        {
            "source_school_year": previous_year.code,
            "target_school_year": next_year.code,
            "course_id": course.id,
            "curricular_year": 3,
        },
        HTTP_X_ACTING_CONTEXT="director",
    )

    assert preview.status_code == status.HTTP_200_OK
    row = preview.data["results"][0]
    assert row["suggested_action"] == "complete"
    assert row["target_curricular_year"] is None
    assert "complete" in row["allowed_actions"]

    confirm = client.post(
        "/api/enrollments/transitions/",
        {
            "source_school_year": previous_year.code,
            "target_school_year": next_year.code,
            "course_id": course.id,
            "curricular_year": 3,
            "transitions": [{"previous_enrollment_id": enrollment.id, "action": "complete"}],
        },
        format="json",
        HTTP_X_ACTING_CONTEXT="director",
    )

    assert confirm.status_code == status.HTTP_200_OK
    assert confirm.data["created_count"] == 0
    assert confirm.data["completed_count"] == 1
    assert not StudentEnrollment.objects.filter(student_profile=profile, school_year=next_year).exists()
    enrollment.refresh_from_db()
    assert enrollment.status == StudentEnrollment.STATUS_COMPLETED


@pytest.mark.django_db
def test_transition_does_not_progress_third_year_to_unsupported_fourth_year():
    from tests.helpers.director_scope import assign_director_to_course

    previous_year = _mk_school_year("2027/2028", date(2027, 9, 1), date(2028, 8, 31), "closed")
    next_year = _mk_school_year("2028/2029", date(2028, 9, 1), date(2029, 8, 31), "active")
    course = Course.objects.create(name="Informática", code="INF-NO4", final_curricular_year=4)
    director = User.objects.create_user(username="dir_no_fourth", email="dir_no_fourth@escola.example", role="director", password="pass")
    source_class_group = _mk_class_group(course, previous_year, curricular_year=3, code="3INF-A")
    assign_director_to_course(
        director,
        course,
        school_year=previous_year,
        curricular_year=3,
        class_group=source_class_group,
        group_name="Grupo no4 anterior",
    )
    student = User.objects.create_user(username="stu_no_fourth", email="stu_no_fourth@escola.example", role="student", password="pass")
    profile = StudentProfile.objects.create(user=student, course=course, curso=course.name)
    StudentEnrollment.objects.create(
        student_profile=profile,
        school_year=previous_year,
        course=course,
        class_group="3INF-A",
        class_group_ref=source_class_group,
        curricular_year=3,
    )

    client = APIClient()
    client.force_authenticate(director)
    preview = client.get(
        "/api/enrollments/transitions/",
        {
            "source_school_year": previous_year.code,
            "target_school_year": next_year.code,
            "course_id": course.id,
            "curricular_year": 3,
        },
        HTTP_X_ACTING_CONTEXT="director",
    )

    assert preview.status_code == status.HTTP_200_OK
    row = preview.data["results"][0]
    assert row["suggested_action"] == "complete"
    assert row["target_curricular_year"] is None


@pytest.mark.django_db
def test_retain_action_creates_destination_enrollment_in_same_curricular_year():
    from tests.helpers.director_scope import assign_director_to_course

    previous_year = _mk_school_year("2026/2027", date(2026, 9, 1), date(2027, 8, 31), "closed")
    next_year = _mk_school_year("2027/2028", date(2027, 9, 1), date(2028, 8, 31), "active")
    course = Course.objects.create(name="Informática", code="INF-RETAIN", final_curricular_year=3)
    director = User.objects.create_user(username="dir_retain", email="dir_retain@escola.example", role="director", password="pass")
    source_class_group = _mk_class_group(course, previous_year, curricular_year=3, code="3INF-A")
    target_class_group = _mk_class_group(course, next_year, curricular_year=3, code="3INF-B")
    assign_director_to_course(
        director,
        course,
        school_year=previous_year,
        curricular_year=3,
        class_group=source_class_group,
        group_name="Grupo retain anterior",
    )
    assign_director_to_course(
        director,
        course,
        school_year=next_year,
        curricular_year=3,
        class_group=target_class_group,
        group_name="Grupo retain próximo",
    )
    student = User.objects.create_user(username="stu_retain", email="stu_retain@escola.example", role="student", password="pass")
    profile = StudentProfile.objects.create(user=student, course=course, curso=course.name)
    enrollment = StudentEnrollment.objects.create(
        student_profile=profile,
        school_year=previous_year,
        course=course,
        class_group="3INF-A",
        class_group_ref=source_class_group,
        curricular_year=3,
    )

    client = APIClient()
    client.force_authenticate(director)
    confirm = client.post(
        "/api/enrollments/transitions/",
        {
            "source_school_year": previous_year.code,
            "target_school_year": next_year.code,
            "course_id": course.id,
            "curricular_year": 3,
            "target_class_group_id": target_class_group.id,
            "transitions": [{"previous_enrollment_id": enrollment.id, "action": "retain"}],
        },
        format="json",
        HTTP_X_ACTING_CONTEXT="director",
    )

    assert confirm.status_code == status.HTTP_200_OK
    next_enrollment = StudentEnrollment.objects.get(student_profile=profile, school_year=next_year)
    assert next_enrollment.curricular_year == 3
    # Derived: year=3 + base "INF-B" -> "12INF-B".
    assert next_enrollment.class_group == "12INF-B"
    assert next_enrollment.class_group_ref == target_class_group
    enrollment.refresh_from_db()
    assert enrollment.status == StudentEnrollment.STATUS_COMPLETED


@pytest.mark.django_db
def test_per_student_transition_decisions_create_expected_enrollments_and_audit_rows():
    previous_year = _mk_school_year("2028/2029", date(2028, 9, 1), date(2029, 8, 31), "closed")
    next_year = _mk_school_year("2029/2030", date(2029, 9, 1), date(2030, 8, 31), "active")
    course = Course.objects.create(name="Informática", code="INF-DECISIONS", final_curricular_year=3)
    director = User.objects.create_user(username="dir_decisions", email="dir_decisions@escola.example", role="director", password="pass")
    source_link = OperationalGroupCourse.objects.create(group=_mk_director_group(director, previous_year, []), course=course)
    target_link = OperationalGroupCourse.objects.create(group=_mk_director_group(director, next_year, []), course=course)
    source_class = _mk_class_group(course, previous_year, curricular_year=2, code="11INF-A")
    target_progress = _mk_class_group(course, next_year, curricular_year=3, code="12INF-A")
    target_change = _mk_class_group(course, next_year, curricular_year=3, code="12INF-B")
    target_retain = _mk_class_group(course, next_year, curricular_year=2, code="11INF-R")
    _assign_director_to_class_group(source_link, director, 2, source_class)
    _assign_director_to_class_group(target_link, director, 3, target_progress)
    _assign_director_to_class_group(target_link, director, 3, target_change)
    _assign_director_to_class_group(target_link, director, 2, target_retain)

    enrollments = {}
    for slug in ["progress", "change", "retain", "transfer", "skip"]:
        student = User.objects.create_user(username=f"stu_decision_{slug}", email=f"stu_decision_{slug}@escola.example", role="student", password="pass")
        profile = StudentProfile.objects.create(user=student, course=course, curso=course.name)
        enrollments[slug] = StudentEnrollment.objects.create(
            student_profile=profile,
            school_year=previous_year,
            course=course,
            class_group=source_class.code,
            class_group_ref=source_class,
            curricular_year=2,
        )
    profile_count_before = StudentProfile.objects.count()

    client = APIClient()
    client.force_authenticate(director)
    response = client.post(
        "/api/enrollments/transitions/",
        {
            "source_school_year": previous_year.code,
            "target_school_year": next_year.code,
            "course_id": course.id,
            "curricular_year": 2,
            "source_class_group_id": source_class.id,
            "decisions": [
                {"enrollment_id": enrollments["progress"].id, "action": "progress", "target_class_group_id": target_progress.id},
                {"enrollment_id": enrollments["change"].id, "action": "change_class", "target_class_group_id": target_change.id, "note": "Muda para a turma B."},
                {"enrollment_id": enrollments["retain"].id, "action": "retain", "target_class_group_id": target_retain.id},
                {"enrollment_id": enrollments["transfer"].id, "action": "transfer_out", "note": "Transferido para outra escola."},
                {"enrollment_id": enrollments["skip"].id, "action": "do_not_enroll", "note": "Não renova matrícula."},
            ],
        },
        format="json",
        HTTP_X_ACTING_CONTEXT="director",
    )

    assert response.status_code == status.HTTP_200_OK
    assert response.data["created_count"] == 3
    assert response.data["completed_count"] == 2
    assert StudentProfile.objects.count() == profile_count_before
    assert StudentEnrollmentTransitionDecision.objects.count() == 5

    progress_next = StudentEnrollment.objects.get(student_profile=enrollments["progress"].student_profile, school_year=next_year)
    assert progress_next.curricular_year == 3
    assert progress_next.class_group_ref == target_progress
    change_next = StudentEnrollment.objects.get(student_profile=enrollments["change"].student_profile, school_year=next_year)
    assert change_next.curricular_year == 3
    assert change_next.class_group_ref == target_change
    retain_next = StudentEnrollment.objects.get(student_profile=enrollments["retain"].student_profile, school_year=next_year)
    assert retain_next.curricular_year == 2
    assert retain_next.class_group_ref == target_retain

    enrollments["transfer"].refresh_from_db()
    enrollments["skip"].refresh_from_db()
    assert enrollments["transfer"].status == StudentEnrollment.STATUS_TRANSFERRED_OUT
    assert enrollments["skip"].status == StudentEnrollment.STATUS_NOT_ENROLLED_NEXT_YEAR
    assert not StudentEnrollment.objects.filter(student_profile=enrollments["transfer"].student_profile, school_year=next_year).exists()
    assert not StudentEnrollment.objects.filter(student_profile=enrollments["skip"].student_profile, school_year=next_year).exists()
    assert StudentEnrollmentTransitionDecision.objects.filter(
        source_enrollment=enrollments["change"],
        target_enrollment=change_next,
        action=StudentEnrollmentTransitionDecision.ACTION_CHANGE_CLASS,
        note="Muda para a turma B.",
    ).exists()


@pytest.mark.django_db
def test_transition_preview_accepts_source_class_group_id_filter():
    previous_year = _mk_school_year("2030/2031", date(2030, 9, 1), date(2031, 8, 31), "closed")
    next_year = _mk_school_year("2031/2032", date(2031, 9, 1), date(2032, 8, 31), "active")
    course = Course.objects.create(name="Informática", code="INF-SOURCE-ID", final_curricular_year=3)
    director = User.objects.create_user(username="dir_source_id", email="dir_source_id@escola.example", role="director", password="pass")
    source_link = OperationalGroupCourse.objects.create(group=_mk_director_group(director, previous_year, []), course=course)
    target_link = OperationalGroupCourse.objects.create(group=_mk_director_group(director, next_year, []), course=course)
    source_class_a = _mk_class_group(course, previous_year, curricular_year=2, code="11INF-A")
    source_class_b = _mk_class_group(course, previous_year, curricular_year=2, code="11INF-B")
    target_class = _mk_class_group(course, next_year, curricular_year=3, code="12INF-A")
    _assign_director_to_class_group(source_link, director, 2, source_class_a)
    _assign_director_to_class_group(target_link, director, 3, target_class)

    for slug, class_group in [("a", source_class_a), ("b", source_class_b)]:
        student = User.objects.create_user(username=f"stu_source_id_{slug}", email=f"stu_source_id_{slug}@escola.example", role="student", password="pass")
        profile = StudentProfile.objects.create(user=student, course=course, curso=course.name)
        StudentEnrollment.objects.create(
            student_profile=profile,
            school_year=previous_year,
            course=course,
            class_group=class_group.code,
            class_group_ref=class_group,
            curricular_year=2,
        )

    client = APIClient()
    client.force_authenticate(director)
    response = client.get(
        "/api/enrollments/transitions/",
        {
            "source_school_year": previous_year.code,
            "target_school_year": next_year.code,
            "course_id": course.id,
            "curricular_year": 2,
            "source_class_group_id": source_class_a.id,
        },
        HTTP_X_ACTING_CONTEXT="director",
    )

    assert response.status_code == status.HTTP_200_OK
    assert response.data["count"] == 1
    assert response.data["results"][0]["source_class_group_id"] == source_class_a.id
    assert {item["id"] for item in response.data["source_class_groups"]} == {source_class_a.id}


@pytest.mark.django_db
def test_transition_preview_filters_source_students_by_assigned_class_group():
    previous_year = _mk_school_year("2025/2026", date(2025, 9, 1), date(2026, 8, 31), "closed")
    next_year = _mk_school_year("2026/2027", date(2026, 9, 1), date(2027, 8, 31), "active")
    course = Course.objects.create(name="Informática", code="INF-SOURCE-SCOPE", final_curricular_year=3)
    director = User.objects.create_user(username="dir_source_scope", email="dir_source_scope@escola.example", role="director", password="pass")
    source_link = OperationalGroupCourse.objects.create(group=_mk_director_group(director, previous_year, []), course=course)
    target_link = OperationalGroupCourse.objects.create(group=_mk_director_group(director, next_year, []), course=course)
    source_class_a = _mk_class_group(course, previous_year, curricular_year=2, code="11INF-A")
    source_class_b = _mk_class_group(course, previous_year, curricular_year=2, code="11INF-B")
    target_class_a = _mk_class_group(course, next_year, curricular_year=3, code="12INF-A")
    _assign_director_to_class_group(source_link, director, 2, source_class_a)
    _assign_director_to_class_group(target_link, director, 3, target_class_a)

    for slug, class_group in [("a", source_class_a), ("b", source_class_b)]:
        student = User.objects.create_user(username=f"stu_source_scope_{slug}", email=f"stu_source_scope_{slug}@escola.example", role="student", password="pass")
        profile = StudentProfile.objects.create(user=student, course=course, curso=course.name)
        StudentEnrollment.objects.create(
            student_profile=profile,
            school_year=previous_year,
            course=course,
            class_group=class_group.code,
            class_group_ref=class_group,
            curricular_year=2,
        )

    client = APIClient()
    client.force_authenticate(director)
    preview = client.get(
        "/api/enrollments/transitions/",
        {
            "source_school_year": previous_year.code,
            "target_school_year": next_year.code,
            "course_id": course.id,
            "curricular_year": 2,
        },
        HTTP_X_ACTING_CONTEXT="director",
    )

    assert preview.status_code == status.HTTP_200_OK
    assert preview.data["count"] == 1
    assert preview.data["results"][0]["source_class_group"] == "11INF-A"


@pytest.mark.django_db
def test_transition_confirm_rejects_destination_class_group_from_source_school_year():
    previous_year = _mk_school_year("2025/2026", date(2025, 9, 1), date(2026, 8, 31), "closed")
    next_year = _mk_school_year("2026/2027", date(2026, 9, 1), date(2027, 8, 31), "active")
    course = Course.objects.create(name="Informática", code="INF-WRONG-YEAR", final_curricular_year=3)
    director = User.objects.create_user(username="dir_wrong_year", email="dir_wrong_year@escola.example", role="director", password="pass")
    source_link = OperationalGroupCourse.objects.create(group=_mk_director_group(director, previous_year, []), course=course)
    target_link = OperationalGroupCourse.objects.create(group=_mk_director_group(director, next_year, []), course=course)
    source_class_group = _mk_class_group(course, previous_year, curricular_year=2, code="11INF-A")
    target_class_group = _mk_class_group(course, next_year, curricular_year=3, code="12INF-A")
    _assign_director_to_class_group(source_link, director, 2, source_class_group)
    _assign_director_to_class_group(target_link, director, 3, target_class_group)
    student = User.objects.create_user(username="stu_wrong_year", email="stu_wrong_year@escola.example", role="student", password="pass")
    profile = StudentProfile.objects.create(user=student, course=course, curso=course.name)
    enrollment = StudentEnrollment.objects.create(
        student_profile=profile,
        school_year=previous_year,
        course=course,
        class_group=source_class_group.code,
        class_group_ref=source_class_group,
        curricular_year=2,
    )

    client = APIClient()
    client.force_authenticate(director)
    resp = client.post(
        "/api/enrollments/transitions/",
        {
            "source_school_year": previous_year.code,
            "target_school_year": next_year.code,
            "course_id": course.id,
            "curricular_year": 2,
            "transitions": [
                {
                    "previous_enrollment_id": enrollment.id,
                    "action": "progress",
                    "target_class_group_id": source_class_group.id,
                }
            ],
        },
        format="json",
        HTTP_X_ACTING_CONTEXT="director",
    )

    assert resp.status_code == status.HTTP_400_BAD_REQUEST
    assert "target_class_group_id" in resp.data["error"]["fields"]
    assert not StudentEnrollment.objects.filter(student_profile=profile, school_year=next_year).exists()


@pytest.mark.django_db
def test_transition_confirm_rejects_destination_class_group_with_wrong_curricular_year():
    previous_year = _mk_school_year("2025/2026", date(2025, 9, 1), date(2026, 8, 31), "closed")
    next_year = _mk_school_year("2026/2027", date(2026, 9, 1), date(2027, 8, 31), "active")
    course = Course.objects.create(name="Informática", code="INF-WRONG-CY", final_curricular_year=3)
    director = User.objects.create_user(username="dir_wrong_cy", email="dir_wrong_cy@escola.example", role="director", password="pass")
    source_link = OperationalGroupCourse.objects.create(group=_mk_director_group(director, previous_year, []), course=course)
    target_link = OperationalGroupCourse.objects.create(group=_mk_director_group(director, next_year, []), course=course)
    source_class_group = _mk_class_group(course, previous_year, curricular_year=2, code="11INF-A")
    wrong_target_class_group = _mk_class_group(course, next_year, curricular_year=2, code="11INF-A")
    _assign_director_to_class_group(source_link, director, 2, source_class_group)
    _assign_director_to_class_group(target_link, director, 2, wrong_target_class_group)
    student = User.objects.create_user(username="stu_wrong_cy", email="stu_wrong_cy@escola.example", role="student", password="pass")
    profile = StudentProfile.objects.create(user=student, course=course, curso=course.name)
    enrollment = StudentEnrollment.objects.create(
        student_profile=profile,
        school_year=previous_year,
        course=course,
        class_group=source_class_group.code,
        class_group_ref=source_class_group,
        curricular_year=2,
    )

    client = APIClient()
    client.force_authenticate(director)
    resp = client.post(
        "/api/enrollments/transitions/",
        {
            "source_school_year": previous_year.code,
            "target_school_year": next_year.code,
            "course_id": course.id,
            "curricular_year": 2,
            "transitions": [
                {
                    "previous_enrollment_id": enrollment.id,
                    "action": "progress",
                    "target_class_group_id": wrong_target_class_group.id,
                }
            ],
        },
        format="json",
        HTTP_X_ACTING_CONTEXT="director",
    )

    assert resp.status_code == status.HTTP_400_BAD_REQUEST
    assert "target_class_group_id" in resp.data["error"]["fields"]
    assert not StudentEnrollment.objects.filter(student_profile=profile, school_year=next_year).exists()


@pytest.mark.django_db
def test_transition_preview_suggests_target_class_group_via_turma_continuity():
    """When the same Turma exists in target year at curricular_year+1, suggest it."""
    previous_year = _mk_school_year("2050/2051", date(2050, 9, 1), date(2051, 8, 31), "closed")
    next_year = _mk_school_year("2051/2052", date(2051, 9, 1), date(2052, 8, 31), "active")
    course = Course.objects.create(name="Informática", code="INF-CONT", final_curricular_year=3)
    director = User.objects.create_user(
        username="dir_cont", email="dir_cont@escola.example", role="director", password="pass"
    )
    source_link = OperationalGroupCourse.objects.create(
        group=_mk_director_group(director, previous_year, []), course=course
    )
    target_link = OperationalGroupCourse.objects.create(
        group=_mk_director_group(director, next_year, []), course=course
    )
    # Same code in both years => same Turma identity (Phase 1 invariant).
    source_class = _mk_class_group(course, previous_year, curricular_year=2, code="A")
    target_class = _mk_class_group(course, next_year, curricular_year=3, code="A")
    assert source_class.turma_id == target_class.turma_id
    _assign_director_to_class_group(source_link, director, 2, source_class)
    _assign_director_to_class_group(target_link, director, 3, target_class)

    student = User.objects.create_user(
        username="stu_cont", email="stu_cont@escola.example", role="student", password="pass"
    )
    profile = StudentProfile.objects.create(user=student, course=course, curso=course.name)
    StudentEnrollment.objects.create(
        student_profile=profile,
        school_year=previous_year,
        course=course,
        class_group=source_class.code,
        class_group_ref=source_class,
        curricular_year=2,
    )

    client = APIClient()
    client.force_authenticate(director)
    resp = client.get(
        "/api/enrollments/transitions/",
        {
            "source_school_year": previous_year.code,
            "target_school_year": next_year.code,
            "course_id": course.id,
            "curricular_year": 2,
            "source_class_group_id": source_class.id,
        },
        HTTP_X_ACTING_CONTEXT="director",
    )
    assert resp.status_code == status.HTTP_200_OK, resp.data
    assert resp.data["count"] == 1
    candidate = resp.data["results"][0]
    assert candidate["suggested_target_class_group_id"] == target_class.id
    assert candidate["source_turma_id"] == source_class.turma_id

