import pytest
from rest_framework.test import APIClient
from rest_framework import status
from users.models import User, CompanyProfile, Course, CompanyCourse, CompanyCourseScope, CompanySchoolYearActivation, SchoolYear
from django.urls import reverse
from users.models import OperationalGroup, OperationalGroupCourse, OperationalGroupMembership


def internship_payload(course_id):
    return {
        "course": course_id,
        "title": "Internship",
        "description": "Desc",
        "slots": 1,
        "location": "Porto",
        "suggested_weekdays": ["mon", "tue", "wed"],
        "suggested_time_start": "09:00",
        "suggested_time_end": "17:00",
        "suggested_break_minutes": 60,
    }


def _link_super_director_to_courses(super_director, school_year, *courses):
    group = OperationalGroup.objects.create(
        name=f"Grupo {super_director.username}",
        is_active=True,
    )
    OperationalGroupMembership.objects.create(
        group=group,
        user=super_director,
        role_in_group=OperationalGroupMembership.ROLE_SUPERVISOR,
    )
    for course in courses:
        OperationalGroupCourse.objects.create(group=group, course=course)
    return group


@pytest.mark.django_db
def test_company_self_signup_creates_pending_profile():
    client = APIClient()
    payload = {
        "email": "newco@example.com",
        "password1": "StrongPass123!",
        "password2": "StrongPass123!",
        "nif": "123456789",
        "legal_name": "Empresa Nova",
        "company_email": "newco@example.com",
        "contact_name": "Ana Silva",
        "contact_email": "ana.silva@empresa.com",
        "phone": "210000000",
    }
    resp = client.post("/api/companies/register/", payload, format="json")
    assert resp.status_code in (status.HTTP_201_CREATED, status.HTTP_200_OK)
    assert resp.data.get("message") == "Conta criada. Complete o onboarding após iniciar sessão."
    user = User.objects.get(email="newco@example.com")
    assert user.role == "company"
    profile = CompanyProfile.objects.get(user=user)
    assert profile.status == CompanyProfile.STATUS_PENDING


@pytest.mark.django_db
def test_company_self_signup_stores_preferences_without_creating_annual_scope():
    course = Course.objects.create(name="Marketing", code="MKT")
    client = APIClient()
    payload = {
        "email": "prefco@example.com",
        "password1": "StrongPass123!",
        "password2": "StrongPass123!",
        "nif": "123456780",
        "legal_name": "Empresa Preferências",
        "company_email": "prefco@example.com",
        "contact_name": "Ana Silva",
        "contact_email": "ana.silva@empresa.com",
        "requested_course_ids": [course.id],
        "requested_areas": "Marketing digital",
    }
    resp = client.post("/api/companies/register/", payload, format="json")
    assert resp.status_code in (status.HTTP_201_CREATED, status.HTTP_200_OK)
    profile = CompanyProfile.objects.get(company_email="prefco@example.com")
    assert profile.requested_course_ids == [course.id]
    assert profile.requested_areas == "Marketing digital"


@pytest.mark.django_db
def test_company_self_signup_accepts_multiple_preferred_courses():
    course_a = Course.objects.create(name="Marketing", code="MKT")
    course_b = Course.objects.create(name="Informática", code="INF")
    client = APIClient()
    payload = {
        "email": "multico@example.com",
        "password1": "StrongPass123!",
        "password2": "StrongPass123!",
        "nif": "123456781",
        "legal_name": "Empresa Multi Curso",
        "company_email": "multico@example.com",
        "contact_name": "Ana Silva",
        "contact_email": "ana.silva@empresa.com",
        "requested_course_ids": [course_a.id, course_b.id],
        "requested_areas": "",
    }
    resp = client.post("/api/companies/register/", payload, format="json")
    assert resp.status_code in (status.HTTP_201_CREATED, status.HTTP_200_OK)
    profile = CompanyProfile.objects.get(company_email="multico@example.com")
    assert profile.requested_course_ids == [course_a.id, course_b.id]
    assert profile.requested_areas == ""


@pytest.mark.django_db
def test_company_self_signup_accepts_empty_preferences_payload():
    client = APIClient()
    payload = {
        "email": "emptyprefs@example.com",
        "password1": "StrongPass123!",
        "password2": "StrongPass123!",
        "nif": "123456782",
        "legal_name": "Empresa Sem Preferências",
        "company_email": "emptyprefs@example.com",
        "contact_name": "Ana Silva",
        "contact_email": "ana.silva@empresa.com",
        "requested_course_ids": [],
        "requested_areas": "",
        "data_origin": {},
        "lookup_meta": {},
    }
    resp = client.post("/api/companies/register/", payload, format="json")
    assert resp.status_code in (status.HTTP_201_CREATED, status.HTTP_200_OK)
    profile = CompanyProfile.objects.get(company_email="emptyprefs@example.com")
    assert profile.requested_course_ids == []
    assert profile.requested_areas == ""


@pytest.mark.django_db
def test_company_self_signup_current_frontend_payload_keeps_requested_preferences_as_requests_only():
    course_a = Course.objects.create(name="Marketing", code="MKT")
    course_b = Course.objects.create(name="Informática", code="INF")
    client = APIClient()
    payload = {
        "email": "frontendpayload@example.com",
        "password1": "StrongPass123!",
        "password2": "StrongPass123!",
        "nif": "123456783",
        "legal_name": "Empresa Frontend Payload",
        "address_line": "Rua A",
        "postal_code": "1000-001",
        "city": "Lisboa",
        "company_email": "frontendpayload@example.com",
        "contact_name": "Ana Silva",
        "contact_email": "ana.silva@empresa.com",
        "requested_course_ids": [course_a.id, course_b.id],
        "requested_areas": "Marketing digital, suporte técnico",
        "data_origin": {},
        "lookup_meta": {"provider": "demo", "fetched_at": "2026-04-01T10:00:00Z"},
    }
    resp = client.post("/api/companies/register/", payload, format="json")
    assert resp.status_code in (status.HTTP_201_CREATED, status.HTTP_200_OK)
    profile = CompanyProfile.objects.get(company_email="frontendpayload@example.com")
    assert profile.requested_course_ids == [course_a.id, course_b.id]
    assert profile.requested_areas == "Marketing digital, suporte técnico"
    assert not CompanySchoolYearActivation.objects.filter(company=profile).exists()


@pytest.mark.django_db
def test_pending_company_blocked_until_validated():
    client = APIClient()
    active_year = SchoolYear.objects.create(
        code="2025/2026",
        starts_on="2025-09-01",
        ends_on="2026-07-31",
        status=SchoolYear.STATUS_ACTIVE,
    )
    payload = {
        "email": "pending@example.com",
        "password1": "StrongPass123!",
        "password2": "StrongPass123!",
        "nif": "123456789",
        "legal_name": "Empresa Pendente",
        "company_email": "pending@example.com",
        "contact_name": "Ana Silva",
        "contact_email": "ana.silva@empresa.com",
        "phone": "210000000",
    }
    resp = client.post("/api/companies/register/", payload, format="json")
    assert resp.status_code in (status.HTTP_201_CREATED, status.HTTP_200_OK)
    user = User.objects.get(email="pending@example.com")
    profile = CompanyProfile.objects.get(user=user)

    # Pending company blocked from internships
    client.force_authenticate(user=user)
    course = Course.objects.create(name="TIS", code="TIS")
    CompanyCourse.objects.create(company=profile, course=course, is_active=True)
    resp = client.post(
        "/api/internships/",
        internship_payload(course.id),
        format="json",
    )
    assert resp.status_code in (status.HTTP_400_BAD_REQUEST, status.HTTP_403_FORBIDDEN)
    CompanyCourseScope.objects.create(company=profile, course=course, school_year=active_year, is_active=True)

    # Validate via Super Diretor
    super_director = User.objects.create_user(
        username="super_company_signup",
        email="super_company_signup@escola.example",
        password="pass",
        role="super_director",
    )
    _link_super_director_to_courses(super_director, active_year, course)
    client.force_authenticate(user=super_director)
    resp = client.patch(
        reverse("validate-company", args=[profile.id]),
        {"status": "APPROVED"},
        format="json",
    )
    assert resp.status_code in (status.HTTP_200_OK, status.HTTP_202_ACCEPTED, status.HTTP_204_NO_CONTENT)

    client.force_authenticate(user=super_director)
    activation_resp = client.post(f"/api/companies/{profile.uuid}/activate-active-school-year/")
    assert activation_resp.status_code == status.HTTP_200_OK
    assert CompanySchoolYearActivation.objects.filter(
        company=profile,
        school_year=active_year,
        is_active=True,
    ).exists()

    # Now company can create internships (refresh cached related objects on the
    # authenticated user; the company profile was approved/activated through
    # other endpoints since the user was loaded).
    user.refresh_from_db()
    if hasattr(user, "_company_profile_cache"):
        delattr(user, "_company_profile_cache")
    client.force_authenticate(user=user)
    course = Course.objects.create(name="ENG", code="ENG")
    CompanyCourse.objects.create(company=profile, course=course, is_active=True)
    CompanyCourseScope.objects.create(company=profile, course=course, school_year=active_year, is_active=True)
    resp = client.post(
        "/api/internships/",
        internship_payload(course.id),
        format="json",
    )
    assert resp.status_code == status.HTTP_201_CREATED


@pytest.mark.django_db
def test_rejected_company_profile_edit_does_not_reset_status_to_pending():
    company_user = User.objects.create_user(
        username="rejected_profile_company",
        email="rejected_profile_company@example.com",
        password="StrongPass123!",
        role="company",
    )
    profile = CompanyProfile.objects.create(
        user=company_user,
        nif="123456700",
        legal_name="Empresa Rejeitada",
        company_email="rejected_profile_company@example.com",
        contact_name="Ana Silva",
        contact_email="ana.silva@empresa.com",
        phone="210000000",
        status=CompanyProfile.STATUS_REJECTED,
        rejection_reason="Dados em falta",
    )

    client = APIClient()
    client.force_authenticate(user=company_user)

    response = client.patch(
        "/api/companies/me/",
        {"phone": "219999999"},
        format="json",
    )

    assert response.status_code == status.HTTP_200_OK
    profile.refresh_from_db()
    assert profile.phone == "219999999"
    assert profile.status == CompanyProfile.STATUS_REJECTED


@pytest.mark.django_db
def test_company_profile_cannot_change_nif_after_registration():
    company_user = User.objects.create_user(
        username="immutable_nif_company",
        email="immutable_nif_company@example.com",
        password="StrongPass123!",
        role="company",
    )
    CompanyProfile.objects.create(
        user=company_user,
        nif="123456701",
        legal_name="Empresa NIF",
        company_email="immutable_nif_company@example.com",
        contact_name="Ana Silva",
        contact_email="ana.silva@empresa.com",
        phone="210000000",
        status=CompanyProfile.STATUS_PENDING,
    )

    client = APIClient()
    client.force_authenticate(user=company_user)

    response = client.patch(
        "/api/companies/me/",
        {"vat_number": "987654321"},
        format="json",
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert "contacte a escola" in str(response.data).lower()


@pytest.mark.django_db
def test_company_profile_cannot_change_legal_name_in_self_service():
    company_user = User.objects.create_user(
        username="locked_legal_name_company",
        email="locked_legal_name_company@example.com",
        password="StrongPass123!",
        role="company",
    )
    CompanyProfile.objects.create(
        user=company_user,
        nif="123456702",
        legal_name="Empresa Legal",
        company_email="locked_legal_name_company@example.com",
        contact_name="Ana Silva",
        contact_email="ana.silva@empresa.com",
        phone="210000000",
        status=CompanyProfile.STATUS_PENDING,
    )

    client = APIClient()
    client.force_authenticate(user=company_user)

    response = client.patch(
        "/api/companies/me/",
        {"legal_name": "Empresa Alterada"},
        format="json",
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert "exigem revisão da escola" in str(response.data).lower()


@pytest.mark.django_db
def test_pending_complete_company_status_is_validation_ready():
    company_user = User.objects.create_user(
        username="validation_ready_company",
        email="validation_ready_company@example.com",
        password="StrongPass123!",
        role="company",
    )
    CompanyProfile.objects.create(
        user=company_user,
        nif="123456703",
        legal_name="Empresa Ready",
        company_email="validation_ready_company@example.com",
        contact_name="Ana Silva",
        contact_email="ana.silva@empresa.com",
        phone="210000000",
        status=CompanyProfile.STATUS_PENDING,
    )

    client = APIClient()
    client.force_authenticate(user=company_user)

    response = client.get("/api/companies/me/status/")

    assert response.status_code == status.HTTP_200_OK
    assert response.data["profile_completed"] is True
    assert response.data["validation_ready"] is True


@pytest.mark.django_db
def test_company_profile_update_preserves_multiple_requested_courses_in_read_payload():
    course_a = Course.objects.create(name="Marketing", code="MKT")
    course_b = Course.objects.create(name="Informática", code="INF")
    company_user = User.objects.create_user(
        username="company_requested_courses",
        email="company_requested_courses@example.com",
        password="StrongPass123!",
        role="company",
    )
    CompanyProfile.objects.create(
        user=company_user,
        nif="123456704",
        legal_name="Empresa Preferências",
        company_email="company_requested_courses@example.com",
        contact_name="Ana Silva",
        contact_email="ana.silva@empresa.com",
        phone="210000000",
        status=CompanyProfile.STATUS_PENDING,
    )

    client = APIClient()
    client.force_authenticate(user=company_user)

    update_response = client.patch(
        "/api/companies/me/",
        {"requested_course_ids": [course_a.id, course_b.id], "requested_areas": "Marketing e suporte"},
        format="json",
    )
    assert update_response.status_code == status.HTTP_200_OK

    read_response = client.get("/api/companies/me/")
    assert read_response.status_code == status.HTTP_200_OK
    assert {course["id"] for course in read_response.data["requested_courses"]} == {course_a.id, course_b.id}
    assert read_response.data["requested_areas"] == "Marketing e suporte"
    assert read_response.data["courses"] == []
