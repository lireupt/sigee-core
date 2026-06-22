from datetime import date, timedelta

import pytest
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from internships.models import Internship, InternshipAssignment
from users.models import (
    CompanyProfile,
    Course,
    Invitation,
    OperationalGroup,
    OperationalGroupCourse,
    OperationalGroupMembership,
    SchoolYear,
    StudentEnrollment,
    StudentProfile,
    User,
)


def _mk_user(username: str, email: str, role: str) -> User:
    return User.objects.create_user(username=username, email=email, password="pass", role=role)


def _link_super_director_to_course(super_director: User, school_year: SchoolYear, course: Course):
    group = OperationalGroup.objects.create(name=f"Grupo {super_director.username}", is_active=True)
    OperationalGroupMembership.objects.create(
        group=group,
        user=super_director,
        role_in_group=OperationalGroupMembership.ROLE_SUPERVISOR,
    )
    OperationalGroupCourse.objects.create(group=group, course=course)
    return group


@pytest.mark.django_db
def test_super_director_dashboard_queues_requires_super_director_role():
    school_year = SchoolYear.objects.create(
        code="2025/2026",
        starts_on=date(2025, 9, 1),
        ends_on=date(2026, 7, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    super_director = _mk_user("sup_dash", "sup_dash@escola.example", "super_director")
    director = _mk_user("dir_dash", "dir_dash@escola.example", "director")
    platform_admin = _mk_user("pa_dash", "pa_dash@escola.example", "platform_admin")

    client = APIClient()

    client.force_authenticate(super_director)
    ok = client.get("/api/super-director/dashboard/queues/", {"school_year": school_year.code})
    assert ok.status_code == status.HTTP_200_OK

    client.force_authenticate(director)
    forbidden_director = client.get("/api/super-director/dashboard/queues/", {"school_year": school_year.code})
    assert forbidden_director.status_code == status.HTTP_403_FORBIDDEN

    client.force_authenticate(platform_admin)
    forbidden_admin = client.get("/api/super-director/dashboard/queues/", {"school_year": school_year.code})
    assert forbidden_admin.status_code == status.HTTP_403_FORBIDDEN


@pytest.mark.django_db
def test_super_director_dashboard_queues_returns_unassigned_students_and_pending_company_invites():
    school_year = SchoolYear.objects.create(
        code="2025/2026",
        starts_on=date(2025, 9, 1),
        ends_on=date(2026, 7, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    super_director = _mk_user("sup_data", "sup_data@escola.example", "super_director")
    course = Course.objects.create(name="TGPSI", code="GPSI")
    _link_super_director_to_course(super_director, school_year, course)

    student_unassigned = _mk_user("stu_unassigned", "a50001@escola.example", "student")
    student_assigned = _mk_user("stu_assigned", "a50002@escola.example", "student")
    profile_unassigned = StudentProfile.objects.create(user=student_unassigned, course=course)
    profile_assigned = StudentProfile.objects.create(user=student_assigned, course=course)
    enrollment_unassigned = StudentEnrollment.objects.create(
        student_profile=profile_unassigned,
        school_year=school_year,
        course=course,
        status=StudentEnrollment.STATUS_ENROLLED,
    )
    enrollment_assigned = StudentEnrollment.objects.create(
        student_profile=profile_assigned,
        school_year=school_year,
        course=course,
        status=StudentEnrollment.STATUS_ENROLLED,
    )

    company_user = _mk_user("comp_dash", "comp_dash@example.com", "company")
    company = CompanyProfile.objects.create(
        user=company_user,
        nif="509888777",
        legal_name="Queue Company",
        company_email="queue@example.com",
        contact_name="Contact",
        contact_email="contact@example.com",
        status=CompanyProfile.STATUS_APPROVED,
    )
    internship = Internship.objects.create(
        company=company,
        course=course,
        title="Queue Internship",
        description="Operational queue internship",
        status=Internship.STATUS_APPROVED,
    )
    InternshipAssignment.objects.create(
        internship=internship,
        enrollment=enrollment_assigned,
        status=InternshipAssignment.STATUS_PROPOSED,
        proposed_by=super_director,
    )

    pending_company_invite = Invitation.objects.create(
        email="pending-company@example.com",
        role="company",
        target_role="company",
        created_by=super_director,
        expires_at=timezone.now() + timedelta(days=2),
    )
    Invitation.objects.create(
        email="accepted-company@example.com",
        role="company",
        target_role="company",
        created_by=super_director,
        accepted=True,
        expires_at=timezone.now() + timedelta(days=2),
    )
    Invitation.objects.create(
        email="expired-company@example.com",
        role="company",
        target_role="company",
        created_by=super_director,
        expires_at=timezone.now() - timedelta(days=1),
    )

    client = APIClient()
    client.force_authenticate(super_director)
    response = client.get(
        "/api/super-director/dashboard/queues/",
        {"school_year": school_year.code, "preview_size": 5},
        HTTP_X_ACTING_CONTEXT="super_director",
    )

    assert response.status_code == status.HTTP_200_OK
    assert set(response.data.keys()) == {"unassigned_students", "pending_company_invites"}

    unassigned = response.data["unassigned_students"]
    assert unassigned["count"] == 1
    assert len(unassigned["results"]) == 1
    first_unassigned = unassigned["results"][0]
    assert first_unassigned["enrollment_id"] == enrollment_unassigned.id
    assert first_unassigned["student_id"] == student_unassigned.id
    assert first_unassigned["student_email"] == student_unassigned.email
    assert first_unassigned["course_name"] == course.name

    pending_company_invites = response.data["pending_company_invites"]
    assert pending_company_invites["count"] == 1
    assert len(pending_company_invites["results"]) == 1
    first_invite = pending_company_invites["results"][0]
    assert first_invite["id"] == pending_company_invite.id
    assert first_invite["email"] == pending_company_invite.email
    assert first_invite["target_role"] == "company"
