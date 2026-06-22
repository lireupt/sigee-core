from datetime import date

import pytest
from rest_framework import status
from rest_framework.test import APIClient

from internships.models import Internship, InternshipAssignment
from tests.helpers.director_scope import assign_director_to_course, ensure_class_group
from users.models import (
    CompanyCourse,
    CompanyCourseScope,
    CompanyProfile,
    Course,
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


def _mk_school_year(code, status_value):
    return SchoolYear.objects.create(
        code=code,
        starts_on=date(int(code[:4]), 9, 1),
        ends_on=date(int(code[:4]) + 1, 7, 31),
        status=status_value,
    )


def _mk_super_director(*courses, school_year):
    user = User.objects.create_user(
        username=f"sup_{school_year.code.replace('/', '_')}",
        email=f"sup_{school_year.code.replace('/', '_')}@escola.example",
        role="super_director",
        password="pass",
    )
    group = OperationalGroup.objects.create(
        name=f"Grupo {school_year.code}",
        is_active=True,
    )
    OperationalGroupMembership.objects.create(
        group=group,
        user=user,
        role_in_group=OperationalGroupMembership.ROLE_SUPERVISOR,
    )
    for course in courses:
        OperationalGroupCourse.objects.create(group=group, course=course)
    return user


def _grant_responsibility(user, responsibility):
    return SchoolResponsibility.objects.create(
        user=user,
        responsibility=responsibility,
        is_active=True,
    )


def _link_group_scope(user, school_year, role_in_group, *courses):
    group = OperationalGroup.objects.create(
        name=f"Grupo {user.username} {role_in_group}",
        is_active=True,
    )
    OperationalGroupMembership.objects.create(
        group=group,
        user=user,
        role_in_group=role_in_group,
    )
    for course in courses:
        OperationalGroupCourse.objects.create(group=group, course=course)
        if role_in_group == OperationalGroupMembership.ROLE_DIRECTOR:
            assign_director_to_course(
                user,
                course,
                school_year=school_year,
                curricular_year=2,
                class_group_code=f"2A-{course.code}",
                group_name=group.name,
            )
    return group


def _link_legacy_director_scope(user, school_year, *courses):
    director_profile, _ = DirectorProfile.objects.get_or_create(user=user)
    for course in courses:
        assign_director_to_course(
            user,
            course,
            school_year=school_year,
            curricular_year=2,
            class_group_code=f"2A-{course.code}-legacy",
        )
    return director_profile


def _mk_company(slug):
    user = User.objects.create_user(
        username=f"company_{slug}",
        email=f"{slug}@company.com",
        role="company",
        password="pass",
    )
    return CompanyProfile.objects.create(
        user=user,
        nif=f"{700000000 + len(slug):09d}",
        legal_name=f"Empresa {slug}",
        company_email=f"{slug}@company.com",
        contact_name="Contacto",
        contact_email="contacto@example.com",
        status=CompanyProfile.STATUS_APPROVED,
        activation_status=CompanyProfile.ACTIVATION_ACTIVE,
    )


@pytest.mark.django_db
def test_company_courses_put_writes_year_aware_scope_and_mirrors_legacy():
    school_year = _mk_school_year("2025/2026", SchoolYear.STATUS_ACTIVE)
    course_a = Course.objects.create(name="TIS", code="TIS")
    course_b = Course.objects.create(name="ENG", code="ENG")
    admin = User.objects.create_superuser(username="admin_scope_write", email="admin_scope_write@example.com", password="pass")
    company = _mk_company("scope-write")
    CompanyCourse.objects.create(company=company, course=course_a, is_active=True)

    client = APIClient()
    client.force_authenticate(user=admin)
    response = client.put(
        f"/api/companies/{company.uuid}/courses/",
        {
            "courses": [
                {"course_id": course_b.id, "is_active": True, "notes": "Ano ativo"},
            ]
        },
        format="json",
    )

    assert response.status_code == status.HTTP_200_OK
    scoped = CompanyCourseScope.objects.get(company=company, course=course_b, school_year=school_year)
    assert scoped.is_active is True
    assert scoped.notes == "Ano ativo"
    legacy = CompanyCourse.objects.get(company=company, course=course_b)
    assert legacy.is_active is True
    assert legacy.notes == "Ano ativo"
    assert CompanyCourse.objects.get(company=company, course=course_a).is_active is True


@pytest.mark.django_db
def test_company_courses_put_supports_multiple_courses_in_same_school_year():
    school_year = _mk_school_year("2025/2026", SchoolYear.STATUS_ACTIVE)
    course_a = Course.objects.create(name="TIS", code="TIS")
    course_b = Course.objects.create(name="ENG", code="ENG")
    admin = User.objects.create_superuser(username="admin_scope_multi", email="admin_scope_multi@example.com", password="pass")
    company = _mk_company("scope-multi")

    client = APIClient()
    client.force_authenticate(user=admin)
    response = client.put(
        f"/api/companies/{company.uuid}/courses/",
        {
            "courses": [
                {"course_id": course_a.id, "is_active": True, "notes": "Curso A"},
                {"course_id": course_b.id, "is_active": True, "notes": "Curso B"},
            ]
        },
        format="json",
    )

    assert response.status_code == status.HTTP_200_OK
    assert {item["id"] for item in response.data} == {course_a.id, course_b.id}
    assert CompanyCourseScope.objects.filter(company=company, school_year=school_year, is_active=True).count() == 2
    assert CompanyCourse.objects.filter(company=company, course__in=[course_a, course_b], is_active=True).count() == 2


@pytest.mark.django_db
def test_super_director_only_company_courses_can_authorize_super_director_scope():
    school_year = _mk_school_year("2025/2026", SchoolYear.STATUS_ACTIVE)
    course_a = Course.objects.create(name="Informática", code="INF")
    course_b = Course.objects.create(name="Marketing", code="MKT")
    user = User.objects.create_user(
        username="super_company_scope",
        email="super_company_scope@escola.example",
        role="super_director",
        password="pass",
    )
    _grant_responsibility(user, SchoolResponsibility.RESPONSIBILITY_SUPER_DIRECTOR)
    company = _mk_company("super-only-scope")
    company.requested_course_ids = [course_a.id, course_b.id]
    company.save(update_fields=["requested_course_ids"])

    client = APIClient()
    client.force_authenticate(user=user)
    response = client.put(
        f"/api/companies/{company.uuid}/courses/",
        {
            "school_year": school_year.code,
            "courses": [
                {"course_id": course_a.id, "is_active": True},
                {"course_id": course_b.id, "is_active": True},
            ],
        },
        format="json",
        HTTP_X_ACTING_CONTEXT="super_director",
    )

    assert response.status_code == status.HTTP_200_OK
    assert {item["id"] for item in response.data} == {course_a.id, course_b.id}


@pytest.mark.django_db
def test_director_cannot_authorize_company_courses_even_with_course_scope():
    school_year = _mk_school_year("2025/2026", SchoolYear.STATUS_ACTIVE)
    director_course = Course.objects.create(name="Informática", code="INF")
    outside_course = Course.objects.create(name="Marketing", code="MKT")
    user = User.objects.create_user(
        username="director_company_scope",
        email="director_company_scope@escola.example",
        role="director",
        password="pass",
    )
    _grant_responsibility(user, SchoolResponsibility.RESPONSIBILITY_DIRECTOR)
    _link_group_scope(user, school_year, OperationalGroupMembership.ROLE_DIRECTOR, director_course)
    company = _mk_company("director-only-scope")
    company.requested_course_ids = [director_course.id, outside_course.id]
    company.save(update_fields=["requested_course_ids"])

    client = APIClient()
    client.force_authenticate(user=user)
    response = client.put(
        f"/api/companies/{company.uuid}/courses/",
        {
            "school_year": school_year.code,
            "courses": [
                {"course_id": director_course.id, "is_active": True},
                {"course_id": outside_course.id, "is_active": True},
            ],
        },
        format="json",
        HTTP_X_ACTING_CONTEXT="director",
    )

    assert response.status_code == status.HTTP_403_FORBIDDEN
    assert not CompanyCourseScope.objects.filter(company=company, school_year=school_year).exists()


@pytest.mark.django_db
def test_dual_responsibility_company_courses_use_super_director_scope_when_acting_as_super_director():
    school_year = _mk_school_year("2025/2026", SchoolYear.STATUS_ACTIVE)
    director_course = Course.objects.create(name="Informática", code="INF")
    unrestricted_course = Course.objects.create(name="Marketing", code="MKT")
    user = User.objects.create_user(
        username="dual_company_scope",
        email="dual_company_scope@escola.example",
        role="director",
        password="pass",
    )
    _grant_responsibility(user, SchoolResponsibility.RESPONSIBILITY_DIRECTOR)
    _grant_responsibility(user, SchoolResponsibility.RESPONSIBILITY_SUPER_DIRECTOR)
    _link_group_scope(user, school_year, OperationalGroupMembership.ROLE_DIRECTOR, director_course)
    _link_group_scope(user, school_year, OperationalGroupMembership.ROLE_SUPERVISOR, director_course)
    company = _mk_company("dual-super-scope")
    company.requested_course_ids = [director_course.id, unrestricted_course.id]
    company.save(update_fields=["requested_course_ids"])

    client = APIClient()
    client.force_authenticate(user=user)
    response = client.put(
        f"/api/companies/{company.uuid}/courses/",
        {
            "school_year": school_year.code,
            "courses": [
                {"course_id": director_course.id, "is_active": True},
                {"course_id": unrestricted_course.id, "is_active": True},
            ],
        },
        format="json",
        HTTP_X_ACTING_CONTEXT="super_director",
    )

    assert response.status_code == status.HTTP_200_OK
    assert {item["id"] for item in response.data} == {director_course.id, unrestricted_course.id}
    assert CompanyCourseScope.objects.filter(
        company=company,
        school_year=school_year,
        course__in=[director_course, unrestricted_course],
        is_active=True,
    ).count() == 2


@pytest.mark.django_db
def test_dual_responsibility_company_courses_block_director_context():
    school_year = _mk_school_year("2025/2026", SchoolYear.STATUS_ACTIVE)
    director_course = Course.objects.create(name="Informática", code="INF")
    super_course = Course.objects.create(name="Marketing", code="MKT")
    user = User.objects.create_user(
        username="dual_company_director_scope",
        email="dual_company_director_scope@escola.example",
        role="director",
        password="pass",
    )
    _grant_responsibility(user, SchoolResponsibility.RESPONSIBILITY_DIRECTOR)
    _grant_responsibility(user, SchoolResponsibility.RESPONSIBILITY_SUPER_DIRECTOR)
    _link_group_scope(user, school_year, OperationalGroupMembership.ROLE_DIRECTOR, director_course)
    _link_group_scope(user, school_year, OperationalGroupMembership.ROLE_SUPERVISOR, director_course, super_course)
    company = _mk_company("dual-director-scope")
    company.requested_course_ids = [director_course.id, super_course.id]
    company.save(update_fields=["requested_course_ids"])

    client = APIClient()
    client.force_authenticate(user=user)
    response = client.put(
        f"/api/companies/{company.uuid}/courses/",
        {
            "school_year": school_year.code,
            "courses": [
                {"course_id": director_course.id, "is_active": True},
                {"course_id": super_course.id, "is_active": True},
            ],
        },
        format="json",
        HTTP_X_ACTING_CONTEXT="director",
    )

    assert response.status_code == status.HTTP_403_FORBIDDEN
    assert not CompanyCourseScope.objects.filter(company=company, school_year=school_year).exists()


@pytest.mark.django_db
def test_dual_responsibility_super_director_context_takes_precedence_over_legacy_director_scope():
    school_year = _mk_school_year("2025/2026", SchoolYear.STATUS_ACTIVE)
    legacy_director_course = Course.objects.create(name="Informática", code="INF")
    unrestricted_course = Course.objects.create(name="Marketing", code="MKT")
    user = User.objects.create_user(
        username="dual_legacy_company_scope",
        email="dual_legacy_company_scope@escola.example",
        role="director",
        password="pass",
    )
    _grant_responsibility(user, SchoolResponsibility.RESPONSIBILITY_DIRECTOR)
    _grant_responsibility(user, SchoolResponsibility.RESPONSIBILITY_SUPER_DIRECTOR)
    _link_legacy_director_scope(user, school_year, legacy_director_course)
    company = _mk_company("dual-legacy-super-scope")
    company.requested_course_ids = [legacy_director_course.id, unrestricted_course.id]
    company.save(update_fields=["requested_course_ids"])

    client = APIClient()
    client.force_authenticate(user=user)
    response = client.put(
        f"/api/companies/{company.uuid}/courses/",
        {
            "school_year": school_year.code,
            "courses": [
                {"course_id": legacy_director_course.id, "is_active": True},
                {"course_id": unrestricted_course.id, "is_active": True},
            ],
        },
        format="json",
        HTTP_X_ACTING_CONTEXT="super_director",
    )

    assert response.status_code == status.HTTP_200_OK
    assert {item["id"] for item in response.data} == {legacy_director_course.id, unrestricted_course.id}
    assert CompanyCourseScope.objects.filter(
        company=company,
        school_year=school_year,
        course=unrestricted_course,
        is_active=True,
    ).exists()


@pytest.mark.django_db
def test_removing_one_year_scope_does_not_reset_company_lifecycle_or_global_legacy_link():
    school_year = _mk_school_year("2025/2026", SchoolYear.STATUS_ACTIVE)
    course_a = Course.objects.create(name="TIS", code="TIS")
    course_b = Course.objects.create(name="ENG", code="ENG")
    admin = User.objects.create_superuser(username="admin_scope_lifecycle", email="admin_scope_lifecycle@example.com", password="pass")
    company = _mk_company("scope-lifecycle")
    CompanyCourse.objects.create(company=company, course=course_a, is_active=True)
    CompanyCourseScope.objects.create(company=company, course=course_a, school_year=school_year, is_active=True)
    CompanyCourseScope.objects.create(company=company, course=course_b, school_year=school_year, is_active=True)

    client = APIClient()
    client.force_authenticate(user=admin)
    response = client.put(
        f"/api/companies/{company.uuid}/courses/",
        {
            "courses": [
                {"course_id": course_b.id, "is_active": True},
            ]
        },
        format="json",
    )

    assert response.status_code == status.HTTP_200_OK
    company.refresh_from_db()
    assert company.status == CompanyProfile.STATUS_APPROVED
    assert company.activation_status == CompanyProfile.ACTIVATION_ACTIVE
    assert CompanyCourseScope.objects.get(company=company, course=course_a, school_year=school_year).is_active is False
    assert CompanyCourse.objects.get(company=company, course=course_a).is_active is True


@pytest.mark.django_db
def test_company_courses_put_blocks_removal_when_active_assignments_exist():
    school_year = _mk_school_year("2025/2026", SchoolYear.STATUS_ACTIVE)
    course_a = Course.objects.create(name="Turismo", code="TUR")
    course_b = Course.objects.create(name="Engenharia", code="ENG")
    admin = User.objects.create_superuser(username="admin_scope_block", email="admin_scope_block@example.com", password="pass")
    company = _mk_company("scope-block")
    CompanyCourse.objects.create(company=company, course=course_a, is_active=True)
    CompanyCourseScope.objects.create(company=company, course=course_a, school_year=school_year, is_active=True)
    CompanyCourseScope.objects.create(company=company, course=course_b, school_year=school_year, is_active=True)

    student = User.objects.create_user(
        username="student_scope_block",
        email="student_scope_block@escola.example",
        role="student",
        password="pass",
    )
    student_profile = StudentProfile.objects.create(user=student, course=course_a)
    cg = ensure_class_group(course_a, school_year=school_year, curricular_year=2, code=f"2A-{course_a.code}")
    enrollment = StudentEnrollment.objects.create(
        student_profile=student_profile,
        school_year=school_year,
        course=course_a,
        class_group=cg.code,
        class_group_ref=cg,
        curricular_year=2,
    )
    internship = Internship.objects.create(
        company=company,
        course=course_a,
        school_year=school_year,
        title="Estágio Turismo",
        description="Ativo",
        status=Internship.STATUS_ACTIVE,
    )
    InternshipAssignment.objects.create(
        internship=internship,
        enrollment=enrollment,
        status=InternshipAssignment.STATUS_ACCEPTED,
    )

    client = APIClient()
    client.force_authenticate(user=admin)
    response = client.put(
        f"/api/companies/{company.uuid}/courses/",
        {
            "courses": [
                {"course_id": course_b.id, "is_active": True},
            ]
        },
        format="json",
    )

    assert response.status_code == status.HTTP_409_CONFLICT
    assert response.data["code"] == "active_operations_block_scope_removal"
    assert "Turismo (TUR)" in response.data["detail"]
    assert CompanyCourseScope.objects.get(company=company, course=course_a, school_year=school_year).is_active is True


@pytest.mark.django_db
def test_company_courses_put_honors_explicit_school_year_in_payload():
    active = _mk_school_year("2025/2026", SchoolYear.STATUS_ACTIVE)
    planned = _mk_school_year("2026/2027", SchoolYear.STATUS_PLANNED)
    course = Course.objects.create(name="MM", code="MM")
    admin = User.objects.create_superuser(username="admin_scope_explicit", email="admin_scope_explicit@example.com", password="pass")
    company = _mk_company("scope-explicit")

    client = APIClient()
    client.force_authenticate(user=admin)
    response = client.put(
        f"/api/companies/{company.uuid}/courses/",
        {
            "school_year": planned.code,
            "courses": [
                {"course_id": course.id, "is_active": True, "notes": "Planeado"},
            ],
        },
        format="json",
    )

    assert response.status_code == status.HTTP_200_OK
    assert CompanyCourseScope.objects.filter(company=company, course=course, school_year=planned, is_active=True).exists()
    assert not CompanyCourseScope.objects.filter(company=company, course=course, school_year=active).exists()


@pytest.mark.django_db
def test_company_courses_get_prefers_year_aware_scope_and_falls_back_to_legacy():
    active = _mk_school_year("2025/2026", SchoolYear.STATUS_ACTIVE)
    planned = _mk_school_year("2026/2027", SchoolYear.STATUS_PLANNED)
    course_a = Course.objects.create(name="TIS", code="TIS")
    course_b = Course.objects.create(name="ENG", code="ENG")
    admin = User.objects.create_superuser(username="admin_scope_read", email="admin_scope_read@example.com", password="pass")
    company = _mk_company("scope-read")
    CompanyCourse.objects.create(company=company, course=course_a, is_active=True)
    CompanyCourseScope.objects.create(
        company=company,
        course=course_b,
        school_year=active,
        is_active=False,
        notes="Fechado neste ano",
    )

    client = APIClient()
    client.force_authenticate(user=admin)

    active_resp = client.get(f"/api/companies/{company.uuid}/courses/", {"school_year": active.code})
    assert active_resp.status_code == status.HTTP_200_OK
    assert active_resp.data == [
        {
            "id": course_b.id,
            "name": course_b.name,
            "code": course_b.code,
            "is_active": False,
            "notes": "Fechado neste ano",
        }
    ]

    planned_resp = client.get(f"/api/companies/{company.uuid}/courses/", {"school_year": planned.code})
    assert planned_resp.status_code == status.HTTP_200_OK
    assert planned_resp.data == [
        {
            "id": course_a.id,
            "name": course_a.name,
            "code": course_a.code,
            "is_active": True,
            "notes": "",
        }
    ]


@pytest.mark.django_db
def test_company_detail_returns_courses_for_explicit_requested_school_year():
    active = _mk_school_year("2025/2026", SchoolYear.STATUS_ACTIVE)
    planned = _mk_school_year("2026/2027", SchoolYear.STATUS_PLANNED)
    course_a = Course.objects.create(name="TIS", code="TIS")
    course_b = Course.objects.create(name="ENG", code="ENG")
    admin = User.objects.create_superuser(username="admin_scope_detail", email="admin_scope_detail@example.com", password="pass")
    company = _mk_company("scope-detail")
    CompanyCourse.objects.create(company=company, course=course_a, is_active=True, notes="Legado")
    CompanyCourseScope.objects.create(
        company=company,
        course=course_b,
        school_year=planned,
        is_active=True,
        notes="Ano planeado",
    )

    client = APIClient()
    client.force_authenticate(user=admin)

    response = client.get(f"/api/companies/{company.uuid}/", {"school_year": planned.code})
    assert response.status_code == status.HTTP_200_OK
    assert response.data["courses"] == [
        {
            "id": course_b.id,
            "name": course_b.name,
            "code": course_b.code,
            "is_active": True,
            "notes": "Ano planeado",
        }
    ]
