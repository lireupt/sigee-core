from datetime import date

import pytest
from django.core import mail
from rest_framework import status
from rest_framework.test import APIClient

from internships.models import Internship, InternshipAssignment
from users.models import (
    CompanyCourseScope,
    CompanyProfile,
    DirectorProfile,
    CompanySchoolYearActivation,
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


def _mk_active_school_year(code="2025/2026"):
    return SchoolYear.objects.create(
        code=code,
        starts_on=date(int(code[:4]), 9, 1),
        ends_on=date(int(code[:4]) + 1, 7, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )


def _mk_company(slug="annual"):
    user = User.objects.create_user(
        username=f"company_{slug}",
        email=f"{slug}@company.com",
        role="company",
        password="pass",
    )
    return CompanyProfile.objects.create(
        user=user,
        nif=f"{900000000 + len(slug):09d}",
        legal_name=f"Empresa {slug}",
        company_email=f"{slug}@company.com",
        contact_name="Contacto",
        contact_email=f"contacto_{slug}@example.com",
        phone="210000000",
        status=CompanyProfile.STATUS_APPROVED,
        activation_status=CompanyProfile.ACTIVATION_ONBOARDING,
    )


def _mk_super_director(slug="annual"):
    return User.objects.create_user(
        username=f"super_{slug}",
        email=f"super_{slug}@escola.example",
        role="super_director",
        password="pass",
    )


def _mk_director(slug="annual"):
    return User.objects.create_user(
        username=f"director_{slug}",
        email=f"director_{slug}@escola.example",
        role="director",
        password="pass",
    )


def _mk_active_assignment(company, school_year, slug="annual_assignment"):
    course = Course.objects.create(name=f"Curso {slug}", code=f"C{slug[:6].upper()}")
    CompanyCourseScope.objects.create(company=company, course=course, school_year=school_year, is_active=True)
    internship = Internship.objects.create(
        company=company,
        course=course,
        school_year=school_year,
        title=f"Estágio {slug}",
        description="Desc",
        location="Cidade Exemplo",
        status=Internship.STATUS_ACTIVE,
    )
    student_user = User.objects.create_user(
        username=f"student_{slug}",
        email=f"student_{slug}@escola.example",
        role="student",
        password="pass",
    )
    student_profile = StudentProfile.objects.create(
        user=student_user,
        course=course,
        curso=course.name,
    )
    enrollment = StudentEnrollment.objects.create(
        student_profile=student_profile,
        school_year=school_year,
        course=course,
    )
    assignment = InternshipAssignment.objects.create(
        internship=internship,
        enrollment=enrollment,
        proposed_by=company.user,
        status=InternshipAssignment.STATUS_ACCEPTED,
    )
    return internship, assignment


def _link_director_to_course(director, school_year, course, *, group_name=None):
    group = OperationalGroup.objects.create(
        name=group_name or f"Grupo {director.username} {course.code}",
        is_active=True,
    )
    OperationalGroupMembership.objects.create(
        group=group,
        user=director,
        role_in_group=OperationalGroupMembership.ROLE_DIRECTOR,
    )
    OperationalGroupCourse.objects.create(group=group, course=course)
    return group


@pytest.mark.django_db
def test_company_annual_activation_succeeds_with_active_school_year():
    school_year = _mk_active_school_year()
    admin = _mk_super_director("annual")
    company = _mk_company("annual-success")
    client = APIClient()
    client.force_authenticate(user=admin)

    response = client.post(f"/api/companies/{company.uuid}/activate-active-school-year/")

    assert response.status_code == status.HTTP_200_OK
    assert response.data["activation_changed"] is True
    assert response.data["active_school_year"] == school_year.code
    activation = CompanySchoolYearActivation.objects.get(company=company, school_year=school_year)
    assert activation.is_active is True
    company.refresh_from_db()
    assert company.activation_status == CompanyProfile.ACTIVATION_ACTIVE


@pytest.mark.django_db
def test_company_annual_activation_fails_without_active_school_year():
    admin = _mk_super_director("annual_no_year")
    company = _mk_company("annual-no-year")
    client = APIClient()
    client.force_authenticate(user=admin)

    response = client.post(f"/api/companies/{company.uuid}/activate-active-school-year/")

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert response.data["detail"] == "Não existe um ano letivo ativo. Ative primeiro um ano letivo."
    assert not CompanySchoolYearActivation.objects.filter(company=company).exists()


@pytest.mark.django_db
def test_company_annual_activation_does_not_require_new_invite():
    school_year = _mk_active_school_year()
    admin = _mk_super_director("annual_no_invite")
    company = _mk_company("annual-no-invite")
    client = APIClient()
    client.force_authenticate(user=admin)

    response = client.post(f"/api/companies/{company.uuid}/activate-active-school-year/")

    assert response.status_code == status.HTTP_200_OK
    assert not Invitation.objects.filter(email=company.company_email).exists()
    assert CompanySchoolYearActivation.objects.filter(company=company, school_year=school_year, is_active=True).exists()


@pytest.mark.django_db
def test_company_annual_activation_sends_email_only_on_real_state_change():
    school_year = _mk_active_school_year()
    admin = _mk_super_director("annual_mail")
    company = _mk_company("annual-mail")
    client = APIClient()
    client.force_authenticate(user=admin)

    response = client.post(f"/api/companies/{company.uuid}/activate-active-school-year/")
    assert response.status_code == status.HTTP_200_OK
    assert len(mail.outbox) == 1
    assert mail.outbox[0].to == [company.company_email]
    assert school_year.code in mail.outbox[0].body

    response_repeat = client.post(f"/api/companies/{company.uuid}/activate-active-school-year/")
    assert response_repeat.status_code == status.HTTP_200_OK
    assert response_repeat.data["activation_changed"] is False
    assert len(mail.outbox) == 1


@pytest.mark.django_db
def test_company_detail_reflects_active_company_state_for_active_year():
    school_year = _mk_active_school_year()
    admin = _mk_super_director("annual_detail")
    company = _mk_company("annual-detail")
    client = APIClient()
    client.force_authenticate(user=admin)

    before = client.get(f"/api/companies/{company.uuid}/")
    assert before.status_code == status.HTTP_200_OK
    assert before.data["active_school_year_participation"] == {
        "school_year": school_year.code,
        "is_active": False,
        "activated_at": None,
    }

    activation = client.post(f"/api/companies/{company.uuid}/activate-active-school-year/")
    assert activation.status_code == status.HTTP_200_OK

    after = client.get(f"/api/companies/{company.uuid}/")
    assert after.status_code == status.HTTP_200_OK
    assert after.data["active_school_year_participation"]["school_year"] == school_year.code
    assert after.data["active_school_year_participation"]["is_active"] is True
    assert after.data["active_school_year_participation"]["activated_at"] is not None


@pytest.mark.django_db
def test_director_cannot_activate_company_for_active_school_year():
    _mk_active_school_year()
    director = _mk_director("annual_forbidden")
    company = _mk_company("annual-forbidden")
    client = APIClient()
    client.force_authenticate(user=director)

    response = client.post(f"/api/companies/{company.uuid}/activate-active-school-year/")

    assert response.status_code == status.HTTP_403_FORBIDDEN


@pytest.mark.django_db
def test_super_director_can_deactivate_company_for_active_school_year():
    school_year = _mk_active_school_year()
    admin = _mk_super_director("annual_deactivate")
    company = _mk_company("annual-deactivate")
    CompanySchoolYearActivation.objects.create(
        company=company,
        school_year=school_year,
        is_active=True,
    )
    client = APIClient()
    client.force_authenticate(user=admin)

    response = client.post(f"/api/companies/{company.uuid}/deactivate-active-school-year/")

    assert response.status_code == status.HTTP_200_OK
    assert response.data["activation_changed"] is True
    assert response.data["active_school_year"] == school_year.code
    assert response.data["active_school_year_participation"]["is_active"] is False
    activation = CompanySchoolYearActivation.objects.get(company=company, school_year=school_year)
    assert activation.is_active is False
    assert response.data["active_in_active_school_year"] is False
    assert response.data["active_in_active_school_year_activated_at"] is None


@pytest.mark.django_db
def test_company_detail_warns_about_active_assignments_when_deactivating():
    school_year = _mk_active_school_year()
    admin = _mk_super_director("annual_warning")
    company = _mk_company("annual-warning")
    CompanySchoolYearActivation.objects.create(
        company=company,
        school_year=school_year,
        is_active=True,
    )
    internship, assignment = _mk_active_assignment(company, school_year, slug="annual_warning")
    client = APIClient()
    client.force_authenticate(user=admin)

    response = client.get(f"/api/companies/{company.uuid}/")

    assert response.status_code == status.HTTP_200_OK
    assert response.data["has_active_assignments_in_active_school_year"] is True
    assert response.data["active_assignment_count_in_active_school_year"] == 1
    assignment.refresh_from_db()
    internship.refresh_from_db()
    assert assignment.status == InternshipAssignment.STATUS_ACCEPTED
    assert internship.status == Internship.STATUS_ACTIVE


@pytest.mark.django_db
def test_deactivation_is_blocked_when_active_assignments_exist():
    school_year = _mk_active_school_year()
    admin = _mk_super_director("annual_block_active")
    company = _mk_company("annual-block-active")
    CompanySchoolYearActivation.objects.create(
        company=company,
        school_year=school_year,
        is_active=True,
    )
    internship, assignment = _mk_active_assignment(company, school_year, slug="annual_block_active")
    client = APIClient()
    client.force_authenticate(user=admin)

    response = client.post(f"/api/companies/{company.uuid}/deactivate-active-school-year/")

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert "não pode ser desativada" in response.data["detail"]
    assert response.data["blocking_assignment_count"] == 1
    assert response.data["blocking_assignment_statuses"] == ["accepted", "interruption_requested"]
    assignment.refresh_from_db()
    internship.refresh_from_db()
    activation = CompanySchoolYearActivation.objects.get(company=company, school_year=school_year)
    assert activation.is_active is True
    assert assignment.status == InternshipAssignment.STATUS_ACCEPTED
    assert internship.status == Internship.STATUS_ACTIVE


@pytest.mark.django_db
def test_deactivation_is_blocked_when_interruption_request_is_pending():
    school_year = _mk_active_school_year("2026/2027")
    admin = _mk_super_director("annual_block_pending_interrupt")
    company = _mk_company("annual-block-pending-interrupt")
    CompanySchoolYearActivation.objects.create(
        company=company,
        school_year=school_year,
        is_active=True,
    )
    internship, assignment = _mk_active_assignment(company, school_year, slug="annual_pending_interrupt")
    assignment.status = InternshipAssignment.STATUS_INTERRUPTION_REQUESTED
    assignment.save(update_fields=["status"])

    client = APIClient()
    client.force_authenticate(user=admin)

    response = client.post(f"/api/companies/{company.uuid}/deactivate-active-school-year/")

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert response.data["blocking_assignment_count"] == 1
    assignment.refresh_from_db()
    internship.refresh_from_db()
    assert assignment.status == InternshipAssignment.STATUS_INTERRUPTION_REQUESTED
    assert internship.status == Internship.STATUS_ACTIVE


@pytest.mark.django_db
def test_super_director_cannot_reject_company_after_account_is_approved():
    _mk_active_school_year("2027/2028")
    admin = _mk_super_director("annual_review_guard")
    company = _mk_company("annual-review-guard")
    client = APIClient()
    client.force_authenticate(user=admin)

    response = client.patch(
        f"/api/companies/{company.uuid}/review/",
        {"status": "rejected", "rejection_reason": "Não deve aparecer."},
        format="json",
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert "já foi aprovada" in response.data["detail"]
    company.refresh_from_db()
    assert company.status == CompanyProfile.STATUS_APPROVED


@pytest.mark.django_db
def test_company_detail_shows_responsible_directors_by_authorized_course():
    school_year = _mk_active_school_year("2028/2029")
    admin = _mk_super_director("annual_course_directors")
    company = _mk_company("annual-course-directors")
    inf = Course.objects.create(name="Informática", code="INF")
    mm = Course.objects.create(name="Multimédia", code="MM")
    CompanyCourseScope.objects.create(company=company, course=inf, school_year=school_year, is_active=True)
    CompanyCourseScope.objects.create(company=company, course=mm, school_year=school_year, is_active=True)

    director_a = _mk_director("annual_course_inf")
    director_b = _mk_director("annual_course_mm")
    director_c = _mk_director("annual_course_mm_b")
    DirectorProfile.objects.create(user=director_a)
    DirectorProfile.objects.create(user=director_b)
    DirectorProfile.objects.create(user=director_c)
    _link_director_to_course(director_a, school_year, inf)
    _link_director_to_course(director_b, school_year, mm, group_name="Grupo MM A")
    _link_director_to_course(director_c, school_year, mm, group_name="Grupo MM B")

    client = APIClient()
    client.force_authenticate(user=admin)

    response = client.get(f"/api/companies/{company.uuid}/", {"school_year": school_year.code})

    assert response.status_code == status.HTTP_200_OK
    rows = {item["code"]: item for item in response.data["authorized_courses_with_directors"]}
    assert [item["name"] for item in rows["INF"]["directors"]] == [director_a.email]
    assert sorted(item["name"] for item in rows["MM"]["directors"]) == sorted([director_b.email, director_c.email])
