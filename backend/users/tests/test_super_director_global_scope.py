"""Regression coverage for the ``super_director`` global scope contract.

These tests reproduce the production incident reported on 2026-05-18 where a
SuperDC without any ``OperationalGroupMembership(supervisor)`` rows lost
access to courses, turmas, alunos and could no longer create invites. The
contract is:

* ``super_director`` is a platform-global responsibility.
* Authorization MUST NOT depend on ``OperationalGroupMembership(supervisor)``.
* ``OperationalGroupMembership`` only narrows the ``director`` acting context.
"""

from datetime import date

import pytest
from rest_framework import status
from rest_framework.test import APIClient

from users.models import (
    ClassGroup,
    Course,
    CurricularYear,
    DirectorProfile,
    OperationalGroup,
    OperationalGroupCourse,
    OperationalGroupCourseDirectorAssignment,
    OperationalGroupMembership,
    SchoolYear,
    SchoolResponsibility,
    StudentEnrollment,
    StudentProfile,
    Turma,
    User,
)


@pytest.fixture(autouse=True)
def escola_school_domain(monkeypatch):
    """Pin school-domain config to escola.example for this module."""
    monkeypatch.setenv("SIGEE_SCHOOL_EMAIL_DOMAIN", "escola.example")
    monkeypatch.setenv("SIGEE_STUDENT_EMAIL_TEMPLATE", "a{process_number}@escola.example")
    monkeypatch.setenv("SIGEE_STUDENT_EMAIL_REGEX", r"^a(?P<process_number>\d+)@escola.example$")
    monkeypatch.setenv("SIGEE_DIRECTOR_EMAIL_REGEX", r"^[a-z]+(?:\.[a-z]+)+@escola.example$")
    monkeypatch.setenv("SIGEE_TECHNICIAN_EMAIL_REGEX", r"^[a-z]+(?:-[a-z]+)+@escola.example$")
    monkeypatch.delenv("AUTH_ALLOWED_EMAIL_DOMAINS", raising=False)


def _curricular_year(value=2):
    obj, _ = CurricularYear.objects.update_or_create(
        value=value,
        defaults={"label": f"{value}.º ano", "ordering": value, "is_active": True},
    )
    return obj


def _school_year(code="2025/2026"):
    return SchoolYear.objects.create(
        code=code,
        starts_on=date(2025, 9, 1),
        ends_on=date(2026, 7, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )


def _class_group(course, school_year, *, curricular_year=2, code="A"):
    turma, _ = Turma.objects.get_or_create(course=course, code=code, defaults={"label": code, "is_active": True})
    cg, _ = ClassGroup.objects.get_or_create(
        school_year=school_year,
        turma=turma,
        defaults={"course": course, "curricular_year": curricular_year, "is_active": True},
    )
    return cg


def _operational_group(*, name, course, super_director=None, director=None):
    group = OperationalGroup.objects.create(name=name, is_active=True)
    OperationalGroupCourse.objects.create(group=group, course=course)
    if super_director is not None:
        OperationalGroupMembership.objects.create(
            group=group,
            user=super_director,
            role_in_group=OperationalGroupMembership.ROLE_SUPERVISOR,
        )
    if director is not None:
        OperationalGroupMembership.objects.create(
            group=group,
            user=director,
            role_in_group=OperationalGroupMembership.ROLE_DIRECTOR,
        )
    return group


@pytest.mark.django_db
def test_super_director_with_supervisor_memberships_sees_everything():
    """A SuperDC who happens to also be supervisor of some groups
    must still see every course's data — supervisor memberships do not
    restrict, they only document the coordination areas owned by that user.
    """
    school_year = _school_year()
    _curricular_year()
    course_a = Course.objects.create(name="Informática", code="INF")
    course_b = Course.objects.create(name="Turismo", code="TUR")
    course_c = Course.objects.create(name="Mecânica", code="MEC")  # supervised by nobody

    super_demo = User.objects.create_user(
        username="super.demo",
        email="super.demo@escola.example",
        password="pass",
        role="super_director",
    )
    _operational_group(name="Grupo INF", course=course_a, super_director=super_demo)
    _operational_group(name="Grupo TUR", course=course_b, super_director=super_demo)
    _operational_group(name="Grupo MEC", course=course_c)  # nobody supervises this

    _class_group(course_a, school_year, code="INF-A")
    _class_group(course_b, school_year, code="TUR-A")
    _class_group(course_c, school_year, code="MEC-A")

    client = APIClient()
    client.force_authenticate(super_demo)

    courses = client.get("/api/courses/", {"page_size": "100"})
    assert courses.status_code == status.HTTP_200_OK
    payload = courses.data["results"] if isinstance(courses.data, dict) and "results" in courses.data else courses.data
    course_codes = {item["code"] for item in payload}
    assert {"INF", "TUR", "MEC"}.issubset(course_codes), (
        f"Super director must see every course, including those he does not supervise. Got: {course_codes}"
    )


@pytest.mark.django_db
def test_super_director_without_supervisor_memberships_still_sees_everything():
    """A SuperDC with zero supervisor memberships (Luísa-like) must have the
    same global visibility as any other SuperDC. This is the regression that
    motivated the fix: Luísa could only see groups where she was supervisor —
    which was none — so the UI surfaced no courses, no turmas, no alunos.
    """
    school_year = _school_year()
    _curricular_year()
    course_a = Course.objects.create(name="Informática", code="INF")
    course_b = Course.objects.create(name="Turismo", code="TUR")

    luisa = User.objects.create_user(
        username="luisa",
        email="luisa.coelho@escola.example",
        password="pass",
        role="super_director",
    )
    # Luísa is ONLY a director somewhere — no supervisor memberships at all.
    DirectorProfile.objects.create(user=luisa)
    director_group = _operational_group(name="Grupo INF dir", course=course_a, director=luisa)
    class_a = _class_group(course_a, school_year, code="INF-A")
    _class_group(course_b, school_year, code="TUR-A")
    OperationalGroupCourseDirectorAssignment.objects.create(
        group_course=OperationalGroupCourse.objects.get(group=director_group, course=course_a),
        curricular_year=_curricular_year(),
        class_group=class_a,
        director=luisa,
        status=OperationalGroupCourseDirectorAssignment.STATUS_ACTIVE,
        is_active=True,
    )

    # Sanity: supervisor-membership helpers correctly report the empty set
    # (Luísa has no supervisor membership) but that no longer gates access.
    from users.utils.course_scopes import (
        get_super_director_course_ids,
        get_super_director_group_ids,
    )
    assert get_super_director_group_ids(luisa) == set()
    assert get_super_director_course_ids(luisa) == set()

    client = APIClient()
    client.force_authenticate(luisa)

    courses = client.get("/api/courses/", {"page_size": "100"})
    assert courses.status_code == status.HTTP_200_OK
    payload = courses.data["results"] if isinstance(courses.data, dict) and "results" in courses.data else courses.data
    course_codes = {item["code"] for item in payload}
    assert {"INF", "TUR"}.issubset(course_codes), (
        f"Luísa must see every course even without supervisor memberships. Got: {course_codes}"
    )


@pytest.mark.django_db
def test_super_director_can_invite_students_for_any_course_class_group():
    """Reproduces the production symptom: Luísa got 'Turma inválida' when
    trying to invite an aluno. With the global scope contract restored, the
    invite endpoint must accept any active class group regardless of
    supervisor memberships.
    """
    from users.models import Invite

    school_year = _school_year()
    _curricular_year(value=2)
    course = Course.objects.create(name="Informática", code="INF")
    luisa = User.objects.create_user(
        username="luisa_invite",
        email="luisa_invite@escola.example",
        password="pass",
        role="super_director",
    )
    # No supervisor memberships at all.
    class_group = _class_group(course, school_year, curricular_year=2, code="INF-A")

    client = APIClient()
    client.force_authenticate(luisa)

    payload = {
        "email": "a99001@escola.example",
        "role": "student",
        "meta": {
            "course_id": str(course.id),
            "class_group_id": class_group.id,
            "school_year": school_year.code,
            "curricular_year": 2,
            "nif": "123456789",
        },
    }
    resp = client.post("/api/invites/", payload, format="json", HTTP_X_ACTING_CONTEXT="super_director")
    assert resp.status_code == status.HTTP_201_CREATED, resp.data
    assert Invite.objects.filter(email="a99001@escola.example").exists()


@pytest.mark.django_db
def test_director_acting_context_still_scoped_by_membership():
    """The fix must NOT loosen the ``director`` acting context. A DC keeps the
    per-membership scope and only sees their assigned courses/turmas/alunos.
    """
    school_year = _school_year()
    _curricular_year(value=2)
    course_a = Course.objects.create(name="Informática", code="INF")
    course_b = Course.objects.create(name="Turismo", code="TUR")

    dc = User.objects.create_user(
        username="regular_dc",
        email="regular_dc@escola.example",
        password="pass",
        role="director",
    )
    DirectorProfile.objects.create(user=dc)
    director_group = _operational_group(name="Grupo INF dir", course=course_a, director=dc)
    class_group_a = _class_group(course_a, school_year, curricular_year=2, code="INF-A")
    # Course B exists but the DC is NOT assigned there.
    _class_group(course_b, school_year, curricular_year=2, code="TUR-A")

    OperationalGroupCourseDirectorAssignment.objects.create(
        group_course=OperationalGroupCourse.objects.get(group=director_group, course=course_a),
        curricular_year=_curricular_year(value=2),
        class_group=class_group_a,
        director=dc,
        status=OperationalGroupCourseDirectorAssignment.STATUS_ACTIVE,
        is_active=True,
    )

    student_in = User.objects.create_user(username="stu_in", email="a99002@escola.example", role="student", password="pass")
    student_out = User.objects.create_user(username="stu_out", email="a99003@escola.example", role="student", password="pass")
    profile_in = StudentProfile.objects.create(user=student_in, course=course_a)
    profile_out = StudentProfile.objects.create(user=student_out, course=course_b)
    StudentEnrollment.objects.create(
        student_profile=profile_in,
        school_year=school_year,
        course=course_a,
        class_group=class_group_a.code,
        class_group_ref=class_group_a,
        curricular_year=2,
    )
    StudentEnrollment.objects.create(
        student_profile=profile_out,
        school_year=school_year,
        course=course_b,
        curricular_year=2,
    )

    client = APIClient()
    client.force_authenticate(dc)

    resp = client.get(
        "/api/enrollments/",
        {"school_year": school_year.code},
        HTTP_X_ACTING_CONTEXT="director",
    )
    assert resp.status_code == status.HTTP_200_OK
    course_ids = {item["course"] for item in resp.data["results"]}
    assert course_ids == {course_a.id}, (
        "DC scope must remain narrowed by OperationalGroupMembership; course B "
        "is out of scope."
    )


@pytest.mark.django_db
def test_dual_role_user_in_director_context_is_still_scoped():
    """A user with role=super_director who switches to director context (via
    the X-Acting-Context header) must follow the DC scoping rules, even
    though they are globally privileged when acting as SuperDC.
    """
    school_year = _school_year()
    _curricular_year(value=2)
    course_super = Course.objects.create(name="Turismo", code="TUR")
    course_director = Course.objects.create(name="GPSI", code="GPSI")

    user = User.objects.create_user(
        username="dual",
        email="dual@escola.example",
        password="pass",
        role="super_director",
    )
    DirectorProfile.objects.create(user=user)
    SchoolResponsibility.objects.create(
        user=user,
        responsibility=SchoolResponsibility.RESPONSIBILITY_SUPER_DIRECTOR,
        is_active=True,
    )
    SchoolResponsibility.objects.create(
        user=user,
        responsibility=SchoolResponsibility.RESPONSIBILITY_DIRECTOR,
        is_active=True,
    )

    director_group = _operational_group(name="Grupo GPSI", course=course_director, director=user)
    class_group_dir = _class_group(course_director, school_year, curricular_year=2, code="GPSI-A")
    _class_group(course_super, school_year, curricular_year=2, code="TUR-A")

    OperationalGroupCourseDirectorAssignment.objects.create(
        group_course=OperationalGroupCourse.objects.get(group=director_group, course=course_director),
        curricular_year=_curricular_year(value=2),
        class_group=class_group_dir,
        director=user,
        status=OperationalGroupCourseDirectorAssignment.STATUS_ACTIVE,
        is_active=True,
    )

    client = APIClient()
    client.force_authenticate(user)

    # Use ``?managed=1`` to ask the endpoint to scope the result to courses
    # the caller can manage — that surface mirrors the actual authorization
    # path. Without the flag, the endpoint exposes the broader catalogue
    # (read-only) to every authenticated DC/SuperDC.
    director_resp = client.get(
        "/api/courses/",
        {"managed": "1", "page_size": "100"},
        HTTP_X_ACTING_CONTEXT="director",
    )
    super_resp = client.get(
        "/api/courses/",
        {"managed": "1", "page_size": "100"},
        HTTP_X_ACTING_CONTEXT="super_director",
    )
    assert director_resp.status_code == status.HTTP_200_OK
    assert super_resp.status_code == status.HTTP_200_OK

    def _codes(payload):
        body = payload.data["results"] if isinstance(payload.data, dict) and "results" in payload.data else payload.data
        return {item["code"] for item in body}

    director_codes = _codes(director_resp)
    super_codes = _codes(super_resp)
    assert director_codes == {"GPSI"}, f"DC context narrows to assigned course. Got: {director_codes}"
    assert {"GPSI", "TUR"}.issubset(super_codes), (
        f"SuperDC context unlocks every course (got {super_codes})."
    )
