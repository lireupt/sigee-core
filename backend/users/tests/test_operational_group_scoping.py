from datetime import date, time

import pytest
from core.policies.scopes import apply_director_scope, can_manage_course
from rest_framework import status
from rest_framework.test import APIClient

from internships.models import Internship, InternshipAssignment, TimesheetEntry
from users.models import (
    CompanyCourse,
    CompanyProfile,
    ClassGroup,
    Course,
    CurricularYear,
    DirectorCourse,
    DirectorProfile,
    OperationalGroup,
    OperationalGroupCourse,
    OperationalGroupCourseDirectorAssignment,
    OperationalGroupMembership,
    SchoolResponsibility,
    SchoolYear,
    StudentEnrollment,
    StudentProfile,
    User,
)
from users.utils.course_scopes import (
    get_director_course_ids,
    get_director_group_ids,
    get_super_director_course_ids,
    get_super_director_group_ids,
)


def _mk_group(name, school_year, super_director=None, directors=None, courses=None):
    group = OperationalGroup.objects.create(name=name, is_active=True)
    if super_director:
        OperationalGroupMembership.objects.create(
            group=group,
            user=super_director,
            role_in_group=OperationalGroupMembership.ROLE_SUPERVISOR,
        )
    for director in directors or []:
        OperationalGroupMembership.objects.create(
            group=group,
            user=director,
            role_in_group=OperationalGroupMembership.ROLE_DIRECTOR,
        )
    course_list = list(courses or [])
    for course in course_list:
        OperationalGroupCourse.objects.create(group=group, course=course)
    # Provision a default per-class assignment per director/course so the
    # tests that rely on coordination-area membership keep working under the
    # strict scope model (which requires an explicit
    # ``OperationalGroupCourseDirectorAssignment`` row).
    for director in directors or []:
        for course in course_list:
            year, _ = CurricularYear.objects.update_or_create(
                value=2,
                defaults={"label": "2.º ano", "ordering": 2, "is_active": True},
            )
            link = OperationalGroupCourse.objects.get(group=group, course=course)
            from tests.helpers.director_scope import ensure_class_group
            class_group = ensure_class_group(
                course,
                school_year=school_year,
                curricular_year=2,
                code=f"2A-{course.code}-{director.username}",
            )
            OperationalGroupCourseDirectorAssignment.objects.get_or_create(
                group_course=link,
                curricular_year=year,
                class_group=class_group,
                director=director,
                defaults={
                    "status": OperationalGroupCourseDirectorAssignment.STATUS_ACTIVE,
                    "is_active": True,
                },
            )
    return group


def _grant_school_responsibility(user, code):
    return SchoolResponsibility.objects.create(
        user=user,
        responsibility=code,
        is_active=True,
    )


def _set_course_curricular_years(group, course, values):
    link = OperationalGroupCourse.objects.get(group=group, course=course)
    link.curricular_years.set(CurricularYear.objects.filter(value__in=values))
    return link


def _assign_course_year_director(group, course, curricular_year_value, director, class_group=None):
    year, _ = CurricularYear.objects.update_or_create(
        value=curricular_year_value,
        defaults={"label": f"{curricular_year_value}.º ano", "ordering": curricular_year_value, "is_active": True},
    )
    link, _ = OperationalGroupCourse.objects.get_or_create(group=group, course=course)
    link.curricular_years.add(year)
    OperationalGroupMembership.objects.get_or_create(
        group=group,
        user=director,
        role_in_group=OperationalGroupMembership.ROLE_DIRECTOR,
    )
    return OperationalGroupCourseDirectorAssignment.objects.create(
        group_course=link,
        curricular_year=year,
        class_group=class_group,
        director=director,
        status=OperationalGroupCourseDirectorAssignment.STATUS_ACTIVE,
        is_active=True,
    )


def _mk_class_group(course, school_year, curricular_year, code):
    return ClassGroup.objects.create(
        school_year=school_year,
        course=course,
        curricular_year=curricular_year,
        code=code,
        label=f"{curricular_year}.º {code}",
    )


def _mk_enrollment(course, school_year, slug, curricular_year, class_group_code=None, class_group_ref=None):
    user = User.objects.create_user(
        username=f"student_scope_{slug}",
        email=f"student_scope_{slug}@escola.example",
        password="pass",
        role="student",
    )
    profile = StudentProfile.objects.create(user=user, course=course)
    return StudentEnrollment.objects.create(
        student_profile=profile,
        school_year=school_year,
        course=course,
        class_group=class_group_code or getattr(class_group_ref, "code", "") or f"{curricular_year}A",
        class_group_ref=class_group_ref,
        curricular_year=curricular_year,
    )


@pytest.mark.django_db
def test_super_director_without_groups_still_has_global_scope():
    # Regression: ``super_director`` is a platform-global responsibility.
    # A SuperDC without any ``OperationalGroupMembership(supervisor)`` rows
    # must still see every course/turma/student. Memberships only narrow the
    # ``director`` acting context.
    school_year = SchoolYear.objects.create(
        code="2025/2026",
        starts_on=date(2025, 9, 1),
        ends_on=date(2026, 7, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    super_director = User.objects.create_user(
        username="sup_empty",
        email="sup_empty@escola.example",
        password="pass",
        role="super_director",
    )
    course = Course.objects.create(name="TGPSI", code="GPSI")
    student = User.objects.create_user(username="stu_empty", email="a90001@escola.example", password="pass", role="student")
    profile = StudentProfile.objects.create(user=student, course=course)
    StudentEnrollment.objects.create(student_profile=profile, school_year=school_year, course=course)

    client = APIClient()
    client.force_authenticate(super_director)

    resp = client.get("/api/enrollments/", {"school_year": school_year.code})

    assert resp.status_code == status.HTTP_200_OK
    assert resp.data["count"] == 1
    # The legacy helpers still expose the (empty) coordination areas for UI
    # filters, but they no longer gate authorization.
    assert get_super_director_group_ids(super_director, school_year=school_year.code) == set()
    assert get_super_director_course_ids(super_director, school_year=school_year.code) == set()


@pytest.mark.django_db
def test_super_director_sees_all_operational_endpoints_globally():
    school_year = SchoolYear.objects.create(
        code="2025/2026",
        starts_on=date(2025, 9, 1),
        ends_on=date(2026, 7, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    super_director = User.objects.create_user(
        username="sup_scope",
        email="sup_scope@escola.example",
        password="pass",
        role="super_director",
    )
    course_a = Course.objects.create(name="TGPSI", code="GPSI")
    course_b = Course.objects.create(name="TMEC", code="MEC")
    _mk_group("Grupo A", school_year, super_director=super_director, courses=[course_a])

    company_user = User.objects.create_user(username="comp_scope", email="comp_scope@example.com", password="pass", role="company")
    company = CompanyProfile.objects.create(
        user=company_user,
        nif="509121212",
        legal_name="Scoped Company",
        company_email="comp_scope@example.com",
        contact_name="Contact",
        contact_email="contact@example.com",
        status=CompanyProfile.STATUS_APPROVED,
        activation_status=CompanyProfile.ACTIVATION_ACTIVE,
    )
    CompanyCourse.objects.create(company=company, course=course_a, is_active=True)
    CompanyCourse.objects.create(company=company, course=course_b, is_active=True)

    student_a = User.objects.create_user(username="stu_scope_a", email="a91001@escola.example", password="pass", role="student")
    student_b = User.objects.create_user(username="stu_scope_b", email="a91002@escola.example", password="pass", role="student")
    profile_a = StudentProfile.objects.create(user=student_a, course=course_a)
    profile_b = StudentProfile.objects.create(user=student_b, course=course_b)
    enrollment_a = StudentEnrollment.objects.create(student_profile=profile_a, school_year=school_year, course=course_a)
    enrollment_b = StudentEnrollment.objects.create(student_profile=profile_b, school_year=school_year, course=course_b)

    internship_a = Internship.objects.create(
        company=company,
        course=course_a,
        title="Scoped Internship A",
        description="A",
        status=Internship.STATUS_ACTIVE,
        start_date=date(2025, 10, 1),
        end_date=date(2026, 5, 31),
    )
    internship_b = Internship.objects.create(
        company=company,
        course=course_b,
        title="Scoped Internship B",
        description="B",
        status=Internship.STATUS_ACTIVE,
        start_date=date(2025, 10, 1),
        end_date=date(2026, 5, 31),
    )
    assignment_a = InternshipAssignment.objects.create(
        internship=internship_a,
        enrollment=enrollment_a,
        status=InternshipAssignment.STATUS_PROPOSED,
        proposed_by=super_director,
    )
    InternshipAssignment.objects.create(
        internship=internship_b,
        enrollment=enrollment_b,
        status=InternshipAssignment.STATUS_PROPOSED,
        proposed_by=super_director,
    )
    TimesheetEntry.objects.create(
        internship=internship_a,
        student=student_a,
        academic_year=school_year.code,
        date=date(2025, 10, 12),
        start_time=time(9, 0),
        end_time=time(12, 0),
        total_minutes=180,
        status=TimesheetEntry.STATUS_SUBMITTED,
    )
    TimesheetEntry.objects.create(
        internship=internship_b,
        student=student_b,
        academic_year=school_year.code,
        date=date(2025, 10, 13),
        start_time=time(9, 0),
        end_time=time(12, 0),
        total_minutes=180,
        status=TimesheetEntry.STATUS_SUBMITTED,
    )

    client = APIClient()
    client.force_authenticate(super_director)

    enrollments = client.get("/api/enrollments/", {"school_year": school_year.code})
    companies = client.get("/api/companies/", {"school_year": school_year.code})
    assignments = client.get("/api/assignments/", {"school_year": school_year.code})
    timesheets = client.get("/api/timesheets/", {"school_year": school_year.code})

    # SuperDC is platform-global: both course A (supervised) and course B
    # (not supervised) are in scope.
    assert enrollments.status_code == status.HTTP_200_OK
    assert enrollments.data["count"] == 2
    enrollment_course_ids = {item["course"] for item in enrollments.data["results"]}
    assert enrollment_course_ids == {course_a.id, course_b.id}

    assert companies.status_code == status.HTTP_200_OK
    # The company services both courses; SuperDC sees it once regardless.
    assert companies.data["count"] >= 1

    assert assignments.status_code == status.HTTP_200_OK
    assert assignments.data["count"] == 2

    assert timesheets.status_code == status.HTTP_200_OK
    assert timesheets.data["count"] == 2


@pytest.mark.django_db
def test_director_group_scope_is_used_when_available():
    school_year = SchoolYear.objects.create(
        code="2025/2026",
        starts_on=date(2025, 9, 1),
        ends_on=date(2026, 7, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    director = User.objects.create_user(username="dir_scope", email="dir_scope@escola.example", password="pass", role="director")
    DirectorProfile.objects.create(user=director)
    course_a = Course.objects.create(name="A", code="A")
    course_b = Course.objects.create(name="B", code="B")
    _mk_group("Grupo diretor", school_year, directors=[director], courses=[course_a])

    # The director's OGCDA defaults to ``2A-A-dir_scope``; route enrollment_a
    # there so the strict per-class scope returns it. enrollment_b stays
    # outside the director's class scope.
    class_group_a = ClassGroup.objects.get(course=course_a, school_year=school_year, turma__code=f"A-{course_a.code}-{director.username}")
    student_a = User.objects.create_user(username="stu_dir_a", email="a92001@escola.example", password="pass", role="student")
    student_b = User.objects.create_user(username="stu_dir_b", email="a92002@escola.example", password="pass", role="student")
    profile_a = StudentProfile.objects.create(user=student_a, course=course_a)
    profile_b = StudentProfile.objects.create(user=student_b, course=course_b)
    StudentEnrollment.objects.create(
        student_profile=profile_a,
        school_year=school_year,
        course=course_a,
        class_group=class_group_a.code,
        class_group_ref=class_group_a,
        curricular_year=2,
    )
    StudentEnrollment.objects.create(student_profile=profile_b, school_year=school_year, course=course_b)

    client = APIClient()
    client.force_authenticate(director)
    resp = client.get("/api/enrollments/", {"school_year": school_year.code})

    assert resp.status_code == status.HTTP_200_OK
    assert resp.data["count"] == 1
    assert resp.data["results"][0]["course"] == course_a.id
    assert get_director_course_ids(director, school_year=school_year.code) == {course_a.id}


@pytest.mark.skip(
    reason=(
        "Legacy ``DirectorCourse`` fallback removed: scope is now resolved "
        "strictly from OperationalGroupCourseDirectorAssignment rows."
    )
)
@pytest.mark.django_db
def test_director_scope_falls_back_to_legacy_director_course_only_when_no_group_scope_exists():
    pass


@pytest.mark.django_db
def test_director_group_scope_is_permanent_across_school_years():
    year_a = SchoolYear.objects.create(
        code="2025/2026",
        starts_on=date(2025, 9, 1),
        ends_on=date(2026, 7, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    year_b = SchoolYear.objects.create(
        code="2026/2027",
        starts_on=date(2026, 9, 1),
        ends_on=date(2027, 7, 31),
        status=SchoolYear.STATUS_PLANNED,
    )
    director = User.objects.create_user(
        username="dir_year_scope",
        email="dir_year_scope@escola.example",
        password="pass",
        role="director",
    )
    DirectorProfile.objects.create(user=director)
    course_a = Course.objects.create(name="Ano A", code="AA")
    _mk_group("Grupo A", year_a, directors=[director], courses=[course_a])

    # Coordination areas are permanent: the same group covers the director
    # for every school year that asks. Annual narrowing is now done downstream
    # via ClassGroup / StudentEnrollment, not via the group itself.
    assert get_director_course_ids(director, school_year=year_a.code) == {course_a.id}
    assert get_director_course_ids(director, school_year=year_b.code) == {course_a.id}


@pytest.mark.django_db
def test_permission_helpers_follow_group_first_director_resolution():
    school_year = SchoolYear.objects.create(
        code="2025/2026",
        starts_on=date(2025, 9, 1),
        ends_on=date(2026, 7, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    director = User.objects.create_user(
        username="dir_perm_scope",
        email="dir_perm_scope@escola.example",
        password="pass",
        role="director",
    )
    DirectorProfile.objects.create(user=director)
    course_a = Course.objects.create(name="Scoped", code="SC")
    course_b = Course.objects.create(name="Legacy", code="LG")
    _mk_group("Grupo Scoped", school_year, directors=[director], courses=[course_a])

    scoped_qs = apply_director_scope(
        Course.objects.all(),
        director,
        "id",
        school_year=school_year.code,
        acting_context="director",
    )

    assert list(scoped_qs.values_list("id", flat=True)) == [course_a.id]
    assert can_manage_course(director, course_a.id, school_year=school_year.code, acting_context="director") is True
    assert can_manage_course(director, course_b.id, school_year=school_year.code, acting_context="director") is False


@pytest.mark.django_db
def test_super_director_group_scope_unions_multiple_courses():
    year = SchoolYear.objects.create(
        code="2025/2026",
        starts_on=date(2025, 9, 1),
        ends_on=date(2026, 7, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    super_director = User.objects.create_user(
        username="sup_union",
        email="sup_union@escola.example",
        password="pass",
        role="super_director",
    )
    course_a = Course.objects.create(name="A", code="A")
    course_b = Course.objects.create(name="B", code="B")
    course_c = Course.objects.create(name="C", code="C")
    director = User.objects.create_user(username="dir_union", email="dir_union@escola.example", password="pass", role="director")

    _mk_group("Coord A", year, super_director=super_director, directors=[director], courses=[course_a])
    _mk_group("Coord B", year, super_director=super_director, directors=[director], courses=[course_b])
    _mk_group("Coord C", year, super_director=super_director, directors=[director], courses=[course_c])

    # All three coordination areas are permanent and grant scope regardless of
    # school year — the union covers every course they coordinate.
    assert get_super_director_course_ids(super_director) == {course_a.id, course_b.id, course_c.id}


@pytest.mark.django_db
def test_director_can_belong_to_multiple_groups_without_duplicate_listing():
    school_year = SchoolYear.objects.create(
        code="2025/2026",
        starts_on=date(2025, 9, 1),
        ends_on=date(2026, 7, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    super_director = User.objects.create_user(
        username="sup_dirs",
        email="sup_dirs@escola.example",
        password="pass",
        role="super_director",
    )
    director = User.objects.create_user(username="dir_multi", email="dir_multi@escola.example", password="pass", role="director")
    DirectorProfile.objects.create(user=director)
    course_a = Course.objects.create(name="A", code="A")
    course_b = Course.objects.create(name="B", code="B")

    _mk_group("Grupo 1", school_year, super_director=super_director, directors=[director], courses=[course_a])
    _mk_group("Grupo 2", school_year, super_director=super_director, directors=[director], courses=[course_b])


@pytest.mark.django_db
def test_dual_responsibility_user_can_switch_backend_scope_with_valid_acting_context_header():
    school_year = SchoolYear.objects.create(
        code="2025/2026",
        starts_on=date(2025, 9, 1),
        ends_on=date(2026, 7, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    course_super = Course.objects.create(name="Turismo", code="TUR")
    course_director = Course.objects.create(name="GPSI", code="GPSI")
    user = User.objects.create_user(
        username="dual_scope",
        email="dual_scope@escola.example",
        password="pass",
        role="super_director",
    )
    DirectorProfile.objects.create(user=user)
    _mk_group("Grupo Diretor GPSI", school_year, directors=[user], courses=[course_director])
    _mk_group("Grupo Super", school_year, super_director=user, courses=[course_super])
    _grant_school_responsibility(user, SchoolResponsibility.RESPONSIBILITY_SUPER_DIRECTOR)
    _grant_school_responsibility(user, SchoolResponsibility.RESPONSIBILITY_DIRECTOR)
    director_class_group = ClassGroup.objects.get(
        course=course_director,
        school_year=school_year,
        turma__code=f"A-{course_director.code}-{user.username}",
    )

    company_super_user = User.objects.create_user(
        username="comp_super",
        email="comp_super@example.com",
        password="pass",
        role="company",
    )
    company_super = CompanyProfile.objects.create(
        user=company_super_user,
        nif="509331111",
        legal_name="Hotel Turismo",
        company_email="comp_super@example.com",
        contact_name="Contacto",
        contact_email="contacto_super@example.com",
        status=CompanyProfile.STATUS_APPROVED,
        activation_status=CompanyProfile.ACTIVATION_ACTIVE,
    )
    CompanyCourse.objects.create(company=company_super, course=course_super, is_active=True)

    company_director_user = User.objects.create_user(
        username="comp_dir",
        email="comp_dir@example.com",
        password="pass",
        role="company",
    )
    company_director = CompanyProfile.objects.create(
        user=company_director_user,
        nif="509331112",
        legal_name="Software GPSI",
        company_email="comp_dir@example.com",
        contact_name="Contacto",
        contact_email="contacto_dir@example.com",
        status=CompanyProfile.STATUS_APPROVED,
        activation_status=CompanyProfile.ACTIVATION_ACTIVE,
    )
    CompanyCourse.objects.create(company=company_director, course=course_director, is_active=True)

    student_super = User.objects.create_user(
        username="stu_super",
        email="a93001@escola.example",
        password="pass",
        role="student",
    )
    student_director = User.objects.create_user(
        username="stu_director",
        email="a93002@escola.example",
        password="pass",
        role="student",
    )
    profile_super = StudentProfile.objects.create(user=student_super, course=course_super)
    profile_director = StudentProfile.objects.create(user=student_director, course=course_director)
    enrollment_super = StudentEnrollment.objects.create(
        student_profile=profile_super,
        school_year=school_year,
        course=course_super,
    )
    enrollment_director = StudentEnrollment.objects.create(
        student_profile=profile_director,
        school_year=school_year,
        course=course_director,
        class_group=director_class_group.code,
        class_group_ref=director_class_group,
        curricular_year=2,
    )

    internship_super = Internship.objects.create(
        company=company_super,
        course=course_super,
        school_year=school_year,
        title="Estágio Turismo",
        description="Turismo",
        status=Internship.STATUS_ACTIVE,
    )
    internship_director = Internship.objects.create(
        company=company_director,
        course=course_director,
        school_year=school_year,
        title="Estágio GPSI",
        description="GPSI",
        status=Internship.STATUS_ACTIVE,
    )
    assignment_super = InternshipAssignment.objects.create(
        internship=internship_super,
        enrollment=enrollment_super,
        status=InternshipAssignment.STATUS_PROPOSED,
        proposed_by=user,
    )
    assignment_director = InternshipAssignment.objects.create(
        internship=internship_director,
        enrollment=enrollment_director,
        status=InternshipAssignment.STATUS_PROPOSED,
        proposed_by=user,
    )

    client = APIClient()
    client.force_authenticate(user)

    legacy_companies = client.get("/api/companies/", {"school_year": school_year.code})
    legacy_internships = client.get("/api/internships/", {"school_year": school_year.code})
    legacy_assignments = client.get("/api/assignments/", {"school_year": school_year.code})
    legacy_enrollments = client.get("/api/enrollments/", {"school_year": school_year.code})

    # Legacy fallback (no header) -> ``derive_legacy_acting_context`` resolves
    # the user as ``super_director`` because that is their ``User.role``. As a
    # platform-global responsibility, SuperDC sees every course's data.
    assert legacy_companies.status_code == status.HTTP_200_OK
    assert {item["legal_name"] for item in legacy_companies.data["results"]} == {"Hotel Turismo", "Software GPSI"}
    assert {item["title"] for item in legacy_internships.data["results"]} == {"Estágio Turismo", "Estágio GPSI"}
    assert {item["id"] for item in legacy_assignments.data["results"]} == {str(assignment_super.id), str(assignment_director.id)}
    assert {item["course"] for item in legacy_enrollments.data["results"]} == {course_super.id, course_director.id}

    director_headers = {"HTTP_X_ACTING_CONTEXT": "director"}
    director_companies = client.get("/api/companies/", {"school_year": school_year.code}, **director_headers)
    director_internships = client.get("/api/internships/", {"school_year": school_year.code}, **director_headers)
    director_assignments = client.get("/api/assignments/", {"school_year": school_year.code}, **director_headers)
    director_enrollments = client.get("/api/enrollments/", {"school_year": school_year.code}, **director_headers)

    # Switching to ``director`` context narrows to the user's explicit DC
    # course assignment (course_director only).
    assert director_companies.status_code == status.HTTP_200_OK
    assert {item["legal_name"] for item in director_companies.data["results"]} == {"Software GPSI"}
    assert {item["title"] for item in director_internships.data["results"]} == {"Estágio GPSI"}
    assert {item["id"] for item in director_assignments.data["results"]} == {str(assignment_director.id)}
    assert {item["course"] for item in director_enrollments.data["results"]} == {course_director.id}

    super_headers = {"HTTP_X_ACTING_CONTEXT": "super_director"}
    super_companies = client.get("/api/companies/", {"school_year": school_year.code}, **super_headers)
    super_internships = client.get("/api/internships/", {"school_year": school_year.code}, **super_headers)
    super_assignments = client.get("/api/assignments/", {"school_year": school_year.code}, **super_headers)
    super_enrollments = client.get("/api/enrollments/", {"school_year": school_year.code}, **super_headers)

    # SuperDC context -> global scope (every course, regardless of which
    # operational groups the user happens to supervise).
    assert super_companies.status_code == status.HTTP_200_OK
    assert {item["legal_name"] for item in super_companies.data["results"]} == {"Hotel Turismo", "Software GPSI"}
    assert {item["title"] for item in super_internships.data["results"]} == {"Estágio Turismo", "Estágio GPSI"}
    assert {item["id"] for item in super_assignments.data["results"]} == {str(assignment_super.id), str(assignment_director.id)}
    assert {item["course"] for item in super_enrollments.data["results"]} == {course_super.id, course_director.id}


@pytest.mark.django_db
def test_invalid_acting_context_header_falls_back_to_legacy_scope_without_escalation():
    school_year = SchoolYear.objects.create(
        code="2025/2026",
        starts_on=date(2025, 9, 1),
        ends_on=date(2026, 7, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    course = Course.objects.create(name="Turismo", code="TUR")
    user = User.objects.create_user(
        username="sup_fallback",
        email="sup_fallback@escola.example",
        password="pass",
        role="super_director",
    )
    _mk_group("Grupo Fallback", school_year, super_director=user, courses=[course])
    _grant_school_responsibility(user, SchoolResponsibility.RESPONSIBILITY_SUPER_DIRECTOR)

    company_user = User.objects.create_user(
        username="comp_fallback",
        email="comp_fallback@example.com",
        password="pass",
        role="company",
    )
    company = CompanyProfile.objects.create(
        user=company_user,
        nif="509331113",
        legal_name="Empresa Fallback",
        company_email="comp_fallback@example.com",
        contact_name="Contacto",
        contact_email="contacto_fallback@example.com",
        status=CompanyProfile.STATUS_APPROVED,
        activation_status=CompanyProfile.ACTIVATION_ACTIVE,
    )
    CompanyCourse.objects.create(company=company, course=course, is_active=True)

    client = APIClient()
    client.force_authenticate(user)
    response = client.get(
        "/api/companies/",
        {"school_year": school_year.code},
        HTTP_X_ACTING_CONTEXT="director",
    )

    assert response.status_code == status.HTTP_200_OK
    assert {item["legal_name"] for item in response.data["results"]} == {"Empresa Fallback"}


@pytest.mark.django_db
def test_dual_responsibility_timesheets_follow_selected_acting_context_without_union():
    school_year = SchoolYear.objects.create(
        code="2025/2026",
        starts_on=date(2025, 9, 1),
        ends_on=date(2026, 7, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    course_super = Course.objects.create(name="Turismo", code="TUR")
    course_director = Course.objects.create(name="GPSI", code="GPSI")
    user = User.objects.create_user(
        username="dual_timesheets",
        email="dual_timesheets@escola.example",
        password="pass",
        role="super_director",
    )
    DirectorProfile.objects.create(user=user)
    _mk_group("Grupo Diretor GPSI TS", school_year, directors=[user], courses=[course_director])
    _mk_group("Grupo Turismo TS", school_year, super_director=user, courses=[course_super])
    _grant_school_responsibility(user, SchoolResponsibility.RESPONSIBILITY_SUPER_DIRECTOR)
    _grant_school_responsibility(user, SchoolResponsibility.RESPONSIBILITY_DIRECTOR)
    director_class_group = ClassGroup.objects.get(
        course=course_director,
        school_year=school_year,
        turma__code=f"A-{course_director.code}-{user.username}",
    )

    company_user = User.objects.create_user(username="comp_ts", email="comp_ts@example.com", password="pass", role="company")
    company = CompanyProfile.objects.create(
        user=company_user,
        nif="509331114",
        legal_name="Empresa TS",
        company_email="comp_ts@example.com",
        contact_name="Contacto",
        contact_email="contacto_ts@example.com",
        status=CompanyProfile.STATUS_APPROVED,
        activation_status=CompanyProfile.ACTIVATION_ACTIVE,
    )
    CompanyCourse.objects.create(company=company, course=course_super, is_active=True)
    CompanyCourse.objects.create(company=company, course=course_director, is_active=True)

    student_super = User.objects.create_user(username="stu_ts_super", email="a93003@escola.example", password="pass", role="student")
    student_director = User.objects.create_user(username="stu_ts_dir", email="a93004@escola.example", password="pass", role="student")
    profile_super = StudentProfile.objects.create(user=student_super, course=course_super)
    profile_director = StudentProfile.objects.create(user=student_director, course=course_director)
    enrollment_super = StudentEnrollment.objects.create(student_profile=profile_super, school_year=school_year, course=course_super)
    enrollment_director = StudentEnrollment.objects.create(
        student_profile=profile_director,
        school_year=school_year,
        course=course_director,
        class_group=director_class_group.code,
        class_group_ref=director_class_group,
        curricular_year=2,
    )

    internship_super = Internship.objects.create(
        company=company,
        course=course_super,
        school_year=school_year,
        title="TS Turismo",
        description="TS",
        status=Internship.STATUS_ACTIVE,
    )
    internship_director = Internship.objects.create(
        company=company,
        course=course_director,
        school_year=school_year,
        title="TS GPSI",
        description="TS",
        status=Internship.STATUS_ACTIVE,
    )
    InternshipAssignment.objects.create(
        internship=internship_super,
        enrollment=enrollment_super,
        status=InternshipAssignment.STATUS_ACCEPTED,
        proposed_by=user,
    )
    InternshipAssignment.objects.create(
        internship=internship_director,
        enrollment=enrollment_director,
        status=InternshipAssignment.STATUS_ACCEPTED,
        proposed_by=user,
    )
    TimesheetEntry.objects.create(
        internship=internship_super,
        student=student_super,
        academic_year=school_year.code,
        date=date(2025, 10, 14),
        start_time=time(9, 0),
        end_time=time(12, 0),
        total_minutes=180,
        status=TimesheetEntry.STATUS_SUBMITTED,
    )
    TimesheetEntry.objects.create(
        internship=internship_director,
        student=student_director,
        academic_year=school_year.code,
        date=date(2025, 10, 15),
        start_time=time(9, 0),
        end_time=time(12, 0),
        total_minutes=180,
        status=TimesheetEntry.STATUS_SUBMITTED,
    )

    client = APIClient()
    client.force_authenticate(user)

    legacy = client.get("/api/timesheets/", {"school_year": school_year.code})
    director = client.get("/api/timesheets/", {"school_year": school_year.code}, HTTP_X_ACTING_CONTEXT="director")
    supervisor = client.get("/api/timesheets/", {"school_year": school_year.code}, HTTP_X_ACTING_CONTEXT="super_director")

    assert legacy.status_code == status.HTTP_200_OK
    assert director.status_code == status.HTTP_200_OK
    assert supervisor.status_code == status.HTTP_200_OK
    # Legacy fallback and ``super_director`` context -> global scope, both
    # courses' timesheets are visible. Only ``director`` context narrows.
    assert {str(item["internship"]) for item in legacy.data["results"]} == {str(internship_super.id), str(internship_director.id)}
    assert {str(item["internship"]) for item in director.data["results"]} == {str(internship_director.id)}
    assert {str(item["internship"]) for item in supervisor.data["results"]} == {str(internship_super.id), str(internship_director.id)}


@pytest.mark.django_db
def test_director_cannot_access_super_director_endpoint_with_forged_header():
    school_year = SchoolYear.objects.create(
        code="2025/2026",
        starts_on=date(2025, 9, 1),
        ends_on=date(2026, 7, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    director = User.objects.create_user(
        username="dir_no_escalate",
        email="dir_no_escalate@escola.example",
        password="pass",
        role="director",
    )
    DirectorProfile.objects.create(user=director)
    _grant_school_responsibility(director, SchoolResponsibility.RESPONSIBILITY_DIRECTOR)
    course = Course.objects.create(name="Turismo", code="TUR")
    _mk_group("Grupo Diretor", school_year, directors=[director], courses=[course])

    client = APIClient()
    client.force_authenticate(director)
    response = client.get("/api/directors/", HTTP_X_ACTING_CONTEXT="super_director")

    assert response.status_code == status.HTTP_403_FORBIDDEN


@pytest.mark.skip(
    reason=(
        "Obsolete: empty ``curricular_years`` on OperationalGroupCourse no "
        "longer grants course-wide scope. Per-class assignments are now strict."
    )
)
@pytest.mark.django_db
def test_empty_course_curricular_year_scope_allows_director_all_years_of_schooling():
    school_year = SchoolYear.objects.create(
        code="2032/2033",
        starts_on=date(2032, 9, 1),
        ends_on=date(2033, 7, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    director = User.objects.create_user(
        username="dir_all_schooling_years",
        email="dir_all_schooling_years@escola.example",
        password="pass",
        role="director",
    )
    DirectorProfile.objects.create(user=director)
    course = Course.objects.create(name="Informática", code="INF")
    _mk_group("Informática todos os anos", school_year, directors=[director], courses=[course])
    first = _mk_enrollment(course, school_year, "all_first", 1)
    second = _mk_enrollment(course, school_year, "all_second", 2)

    client = APIClient()
    client.force_authenticate(director)

    resp = client.get("/api/enrollments/", {"school_year": school_year.code})

    assert resp.status_code == status.HTTP_200_OK
    assert {item["id"] for item in resp.data["results"]} == {first.id, second.id}


@pytest.mark.skip(
    reason=(
        "Obsolete: curricular_year filtering via OperationalGroupCourse is "
        "replaced by per-OGCDA curricular_year + class_group enforcement."
    )
)
@pytest.mark.django_db
def test_director_curricular_year_scope_with_single_year_allows_only_that_year():
    school_year = SchoolYear.objects.create(
        code="2033/2034",
        starts_on=date(2033, 9, 1),
        ends_on=date(2034, 7, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    CurricularYear.objects.update_or_create(value=2, defaults={"label": "2.º ano", "ordering": 2})
    director = User.objects.create_user(
        username="dir_second_year_only",
        email="dir_second_year_only@escola.example",
        password="pass",
        role="director",
    )
    DirectorProfile.objects.create(user=director)
    course = Course.objects.create(name="Informática", code="INF")
    group = _mk_group("Informática 2.º ano", school_year, directors=[director], courses=[course])
    _set_course_curricular_years(group, course, [2])
    _mk_enrollment(course, school_year, "single_first", 1)
    second = _mk_enrollment(course, school_year, "single_second", 2)

    client = APIClient()
    client.force_authenticate(director)

    resp = client.get("/api/enrollments/", {"school_year": school_year.code})

    assert resp.status_code == status.HTTP_200_OK
    assert {item["id"] for item in resp.data["results"]} == {second.id}


@pytest.mark.skip(
    reason=(
        "Obsolete: curricular_year filtering via OperationalGroupCourse is "
        "replaced by per-OGCDA curricular_year + class_group enforcement."
    )
)
@pytest.mark.django_db
def test_director_curricular_year_scope_with_multiple_years_allows_only_those_years():
    school_year = SchoolYear.objects.create(
        code="2034/2035",
        starts_on=date(2034, 9, 1),
        ends_on=date(2035, 7, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    CurricularYear.objects.update_or_create(value=1, defaults={"label": "1.º ano", "ordering": 1})
    CurricularYear.objects.update_or_create(value=2, defaults={"label": "2.º ano", "ordering": 2})
    director = User.objects.create_user(
        username="dir_first_second_year",
        email="dir_first_second_year@escola.example",
        password="pass",
        role="director",
    )
    DirectorProfile.objects.create(user=director)
    course = Course.objects.create(name="Informática", code="INF")
    group = _mk_group("Informática 1.º e 2.º ano", school_year, directors=[director], courses=[course])
    _set_course_curricular_years(group, course, [1, 2])
    first = _mk_enrollment(course, school_year, "multi_first", 1)
    second = _mk_enrollment(course, school_year, "multi_second", 2)
    _mk_enrollment(course, school_year, "multi_third", 3)

    client = APIClient()
    client.force_authenticate(director)

    resp = client.get("/api/enrollments/", {"school_year": school_year.code})

    assert resp.status_code == status.HTTP_200_OK
    assert {item["id"] for item in resp.data["results"]} == {first.id, second.id}


@pytest.mark.django_db
def test_super_director_keeps_course_wide_access_even_when_course_has_curricular_year_scope():
    school_year = SchoolYear.objects.create(
        code="2035/2036",
        starts_on=date(2035, 9, 1),
        ends_on=date(2036, 7, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    CurricularYear.objects.update_or_create(value=2, defaults={"label": "2.º ano", "ordering": 2})
    super_director = User.objects.create_user(
        username="sup_course_wide_schooling_years",
        email="sup_course_wide_schooling_years@escola.example",
        password="pass",
        role="super_director",
    )
    course = Course.objects.create(name="Informática", code="INF")
    group = _mk_group("Informática supervisionada", school_year, super_director=super_director, courses=[course])
    _set_course_curricular_years(group, course, [2])
    first = _mk_enrollment(course, school_year, "super_first", 1)
    second = _mk_enrollment(course, school_year, "super_second", 2)

    client = APIClient()
    client.force_authenticate(super_director)

    resp = client.get("/api/enrollments/", {"school_year": school_year.code})

    assert resp.status_code == status.HTTP_200_OK
    assert {item["id"] for item in resp.data["results"]} == {first.id, second.id}


@pytest.mark.django_db
def test_explicit_course_year_assignment_limits_director_to_assigned_year():
    school_year = SchoolYear.objects.create(
        code="2036/2037",
        starts_on=date(2036, 9, 1),
        ends_on=date(2037, 7, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    director = User.objects.create_user(
        username="dir_explicit_first",
        email="dir_explicit_first@escola.example",
        password="pass",
        role="director",
    )
    DirectorProfile.objects.create(user=director)
    course = Course.objects.create(name="Informática", code="INF-EX1")
    group = _mk_group("Informática explícito 1.º", school_year, directors=[director], courses=[course])
    class_first = _mk_class_group(course, school_year, 1, "1A")
    _assign_course_year_director(group, course, 1, director, class_group=class_first)
    first = _mk_enrollment(course, school_year, "explicit_first", 1, class_group_ref=class_first)
    _mk_enrollment(course, school_year, "explicit_second", 2)

    client = APIClient()
    client.force_authenticate(director)
    resp = client.get("/api/enrollments/", {"school_year": school_year.code})

    assert resp.status_code == status.HTTP_200_OK
    assert {item["id"] for item in resp.data["results"]} == {first.id}


@pytest.mark.django_db
def test_explicit_course_year_assignments_split_different_directors():
    school_year = SchoolYear.objects.create(
        code="2037/2038",
        starts_on=date(2037, 9, 1),
        ends_on=date(2038, 7, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    first_director = User.objects.create_user(
        username="dir_explicit_y1",
        email="dir_explicit_y1@escola.example",
        password="pass",
        role="director",
    )
    second_director = User.objects.create_user(
        username="dir_explicit_y2",
        email="dir_explicit_y2@escola.example",
        password="pass",
        role="director",
    )
    DirectorProfile.objects.create(user=first_director)
    DirectorProfile.objects.create(user=second_director)
    course = Course.objects.create(name="Informática", code="INF-EX2")
    group = _mk_group("Informática explícito separado", school_year, directors=[first_director, second_director], courses=[course])
    # Use distinct base codes so the two ClassGroups stay distinct in the
    # same school year (one Turma per (school_year, turma) pair).
    class_first = _mk_class_group(course, school_year, 1, "A1")
    class_second = _mk_class_group(course, school_year, 2, "A2")
    _assign_course_year_director(group, course, 1, first_director, class_group=class_first)
    _assign_course_year_director(group, course, 2, second_director, class_group=class_second)
    first = _mk_enrollment(course, school_year, "split_first", 1, class_group_ref=class_first)
    second = _mk_enrollment(course, school_year, "split_second", 2, class_group_ref=class_second)

    client = APIClient()
    client.force_authenticate(first_director)
    first_resp = client.get("/api/enrollments/", {"school_year": school_year.code})
    client.force_authenticate(second_director)
    second_resp = client.get("/api/enrollments/", {"school_year": school_year.code})

    assert first_resp.status_code == status.HTTP_200_OK
    assert second_resp.status_code == status.HTTP_200_OK
    assert {item["id"] for item in first_resp.data["results"]} == {first.id}
    assert {item["id"] for item in second_resp.data["results"]} == {second.id}


@pytest.mark.django_db
def test_explicit_class_group_assignments_split_same_curricular_year_directors():
    school_year = SchoolYear.objects.create(
        code="2037/2038-CG",
        starts_on=date(2037, 9, 1),
        ends_on=date(2038, 7, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    first_director = User.objects.create_user(
        username="dir_class_a",
        email="dir_class_a@escola.example",
        password="pass",
        role="director",
    )
    second_director = User.objects.create_user(
        username="dir_class_b",
        email="dir_class_b@escola.example",
        password="pass",
        role="director",
    )
    DirectorProfile.objects.create(user=first_director)
    DirectorProfile.objects.create(user=second_director)
    course = Course.objects.create(name="Informática", code="INF-CG")
    group = _mk_group("Informática 2.º por turma", school_year, directors=[first_director, second_director], courses=[course])
    class_a = _mk_class_group(course, school_year, 2, "A")
    class_b = _mk_class_group(course, school_year, 2, "B")
    _assign_course_year_director(group, course, 2, first_director, class_group=class_a)
    _assign_course_year_director(group, course, 2, second_director, class_group=class_b)
    enrollment_a = _mk_enrollment(course, school_year, "class_a", 2, class_group_ref=class_a)
    enrollment_b = _mk_enrollment(course, school_year, "class_b", 2, class_group_ref=class_b)

    client = APIClient()
    client.force_authenticate(first_director)
    first_resp = client.get("/api/enrollments/", {"school_year": school_year.code})
    client.force_authenticate(second_director)
    second_resp = client.get("/api/enrollments/", {"school_year": school_year.code})

    assert first_resp.status_code == status.HTTP_200_OK
    assert second_resp.status_code == status.HTTP_200_OK
    assert {item["id"] for item in first_resp.data["results"]} == {enrollment_a.id}
    assert {item["id"] for item in second_resp.data["results"]} == {enrollment_b.id}


@pytest.mark.django_db
def test_director_membership_without_explicit_assignment_does_not_inherit_other_years():
    school_year = SchoolYear.objects.create(
        code="2038/2039",
        starts_on=date(2038, 9, 1),
        ends_on=date(2039, 7, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    assigned_director = User.objects.create_user(
        username="dir_assigned_scope",
        email="dir_assigned_scope@escola.example",
        password="pass",
        role="director",
    )
    unassigned_director = User.objects.create_user(
        username="dir_unassigned_scope",
        email="dir_unassigned_scope@escola.example",
        password="pass",
        role="director",
    )
    DirectorProfile.objects.create(user=assigned_director)
    DirectorProfile.objects.create(user=unassigned_director)
    course = Course.objects.create(name="Informática", code="INF-EX3")
    group = _mk_group("Informática sem herança", school_year, directors=[assigned_director, unassigned_director], courses=[course])
    class_assigned = _mk_class_group(course, school_year, 1, "1A")
    _assign_course_year_director(group, course, 1, assigned_director, class_group=class_assigned)
    _mk_enrollment(course, school_year, "assigned_first", 1, class_group_ref=class_assigned)
    _mk_enrollment(course, school_year, "assigned_second", 2)

    client = APIClient()
    client.force_authenticate(unassigned_director)
    resp = client.get("/api/enrollments/", {"school_year": school_year.code})

    assert resp.status_code == status.HTTP_200_OK
    assert resp.data["count"] == 0
