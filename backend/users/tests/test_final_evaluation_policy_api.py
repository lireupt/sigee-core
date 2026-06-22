from datetime import date
from decimal import Decimal

import pytest
from rest_framework import status
from rest_framework.test import APIClient

from internships.models import FinalEvaluationPolicy
from users.models import Course, OperationalGroup, OperationalGroupCourse, OperationalGroupMembership, SchoolYear, User


def _mk_user(username: str, email: str, role: str) -> User:
    return User.objects.create_user(username=username, email=email, password="pass", role=role)


def _mk_group(name, school_year, supervisor, courses=None, is_active=True):
    group = OperationalGroup.objects.create(name=name, is_active=is_active)
    OperationalGroupMembership.objects.create(
        group=group,
        user=supervisor,
        role_in_group=OperationalGroupMembership.ROLE_SUPERVISOR,
    )
    for course in courses or []:
        OperationalGroupCourse.objects.create(group=group, course=course)
    return group


@pytest.mark.django_db
def test_super_director_can_create_read_and_update_final_evaluation_policy():
    year = SchoolYear.objects.create(
        code="2027/2028",
        starts_on=date(2027, 9, 1),
        ends_on=date(2028, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    super_director = _mk_user("sup_policy_api", "sup_policy_api@escola.example", "super_director")
    course = Course.objects.create(name="TGPSI", code="GPSI")
    _mk_group("Grupo GPSI", year, super_director, courses=[course])

    client = APIClient()
    client.force_authenticate(super_director)

    empty_resp = client.get(f"/api/courses/{course.id}/final-evaluation-policy/", {"school_year": year.code})
    assert empty_resp.status_code == status.HTTP_200_OK
    assert empty_resp.data is None

    create_resp = client.put(
        f"/api/courses/{course.id}/final-evaluation-policy/?school_year={year.code}",
        {
            "attitudes_weight": "0.4000",
            "knowledge_capabilities_weight": "0.6000",
        },
        format="json",
    )
    assert create_resp.status_code == status.HTTP_200_OK
    assert create_resp.data["course"] == course.id
    assert create_resp.data["school_year_code"] == year.code
    assert Decimal(create_resp.data["attitudes_weight"]) == Decimal("0.4000")
    assert Decimal(create_resp.data["knowledge_capabilities_weight"]) == Decimal("0.6000")

    update_resp = client.put(
        f"/api/courses/{course.id}/final-evaluation-policy/?school_year={year.code}",
        {
            "attitudes_weight": "0.3500",
            "knowledge_capabilities_weight": "0.6500",
        },
        format="json",
    )
    assert update_resp.status_code == status.HTTP_200_OK
    assert Decimal(update_resp.data["attitudes_weight"]) == Decimal("0.3500")
    assert Decimal(update_resp.data["knowledge_capabilities_weight"]) == Decimal("0.6500")
    assert FinalEvaluationPolicy.objects.filter(course=course, school_year=year, is_active=True).count() == 1

    read_resp = client.get(f"/api/courses/{course.id}/final-evaluation-policy/", {"school_year": year.code})
    assert read_resp.status_code == status.HTTP_200_OK
    assert Decimal(read_resp.data["attitudes_weight"]) == Decimal("0.3500")
    assert Decimal(read_resp.data["knowledge_capabilities_weight"]) == Decimal("0.6500")


@pytest.mark.django_db
def test_super_director_can_deactivate_final_evaluation_policy():
    year = SchoolYear.objects.create(
        code="2028/2029",
        starts_on=date(2028, 9, 1),
        ends_on=date(2029, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    super_director = _mk_user("sup_policy_delete", "sup_policy_delete@escola.example", "super_director")
    course = Course.objects.create(name="Turismo", code="TUR")
    _mk_group("Grupo TUR", year, super_director, courses=[course])
    FinalEvaluationPolicy.objects.create(
        school_year=year,
        course=course,
        attitudes_weight=Decimal("0.4000"),
        knowledge_capabilities_weight=Decimal("0.6000"),
        created_by=super_director,
        updated_by=super_director,
    )

    client = APIClient()
    client.force_authenticate(super_director)

    delete_resp = client.delete(f"/api/courses/{course.id}/final-evaluation-policy/?school_year={year.code}")
    assert delete_resp.status_code == status.HTTP_200_OK
    assert delete_resp.data["is_active"] is False
    assert FinalEvaluationPolicy.objects.filter(course=course, school_year=year, is_active=True).count() == 0

    read_resp = client.get(f"/api/courses/{course.id}/final-evaluation-policy/", {"school_year": year.code})
    assert read_resp.status_code == status.HTTP_200_OK
    assert read_resp.data is None


@pytest.mark.django_db
def test_super_director_policy_endpoint_rejects_invalid_weight_sum():
    year = SchoolYear.objects.create(
        code="2029/2030",
        starts_on=date(2029, 9, 1),
        ends_on=date(2030, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    super_director = _mk_user("sup_policy_invalid", "sup_policy_invalid@escola.example", "super_director")
    course = Course.objects.create(name="Desporto", code="DSP")
    _mk_group("Grupo DSP", year, super_director, courses=[course])

    client = APIClient()
    client.force_authenticate(super_director)

    resp = client.put(
        f"/api/courses/{course.id}/final-evaluation-policy/?school_year={year.code}",
        {
            "attitudes_weight": "0.2000",
            "knowledge_capabilities_weight": "0.6000",
        },
        format="json",
    )

    assert resp.status_code == status.HTTP_400_BAD_REQUEST
    assert "knowledge_capabilities_weight" in resp.data["error"]["fields"]


@pytest.mark.django_db
def test_super_director_can_manage_policy_for_any_course_globally():
    # Updated contract: ``super_director`` is a platform-global responsibility.
    # The final-evaluation-policy endpoint must accept SuperDC writes on any
    # course, regardless of which (if any) operational groups the user owns.
    year = SchoolYear.objects.create(
        code="2030/2031",
        starts_on=date(2030, 9, 1),
        ends_on=date(2031, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    super_director = _mk_user("sup_policy_scope", "sup_policy_scope@escola.example", "super_director")
    scoped_course = Course.objects.create(name="TGPSI", code="GPSI")
    other_course = Course.objects.create(name="Eletrónica", code="ELE")
    _mk_group("Grupo GPSI", year, super_director, courses=[scoped_course])

    client = APIClient()
    client.force_authenticate(super_director)

    get_resp = client.get(f"/api/courses/{other_course.id}/final-evaluation-policy/", {"school_year": year.code})
    put_resp = client.put(
        f"/api/courses/{other_course.id}/final-evaluation-policy/?school_year={year.code}",
        {
            "attitudes_weight": "0.4000",
            "knowledge_capabilities_weight": "0.6000",
        },
        format="json",
    )

    assert get_resp.status_code == status.HTTP_200_OK, get_resp.data
    assert put_resp.status_code in {status.HTTP_200_OK, status.HTTP_201_CREATED}, put_resp.data
