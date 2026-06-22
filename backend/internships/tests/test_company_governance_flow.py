"""End-to-end coverage for the manual company governance flow.

Covers the rules introduced in the SIGEE refactor:
- DC manual creation is always PENDING and creates a pending association
  request; the Super Director is notified.
- Super Director approval flips the company to APPROVED + ACTIVE, creates
  the operational scope and annual activation, and notifies the DC.
- NIF uniqueness is enforced; the DC can lookup an existing company and
  request association without duplicating the record.
- DC actions for governance endpoints are forbidden.
"""

from datetime import date

import pytest
from rest_framework.test import APIClient

from users.models import (
    ClassGroup,
    CompanyCourseAssociationRequest,
    CompanyCourseScope,
    CompanyProfile,
    CompanySchoolYearActivation,
    Course,
    CurricularYear,
    Notification,
    OperationalGroup,
    OperationalGroupCourse,
    OperationalGroupCourseDirectorAssignment,
    OperationalGroupMembership,
    SchoolYear,
    User,
)


def _active_year():
    return SchoolYear.objects.create(
        code="2025/2026",
        starts_on=date(2025, 9, 1),
        ends_on=date(2026, 7, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )


def _director_with_operational_course(course, school_year, *, username="director"):
    director = User.objects.create_user(
        username=username,
        email=f"{username}@example.com",
        role="director",
        password="pass",
    )
    group = OperationalGroup.objects.create(name=f"Direção {course.code} {username}", is_active=True)
    OperationalGroupMembership.objects.create(
        group=group,
        user=director,
        role_in_group=OperationalGroupMembership.ROLE_DIRECTOR,
    )
    group_course = OperationalGroupCourse.objects.create(group=group, course=course)
    curricular_year, _ = CurricularYear.objects.get_or_create(
        value=1,
        defaults={"label": "1.º", "ordering": 1, "is_active": True},
    )
    class_group = ClassGroup.objects.create(
        school_year=school_year,
        course=course,
        curricular_year=1,
        code=f"1{course.code}",
    )
    OperationalGroupCourseDirectorAssignment.objects.create(
        group_course=group_course,
        curricular_year=curricular_year,
        class_group=class_group,
        director=director,
        status=OperationalGroupCourseDirectorAssignment.STATUS_ACTIVE,
        is_active=True,
    )
    return director


def _supervisor_super_director(course, *, username="super-supervisor"):
    """Create an active super director that supervises ``course`` via an
    OperationalGroup. Required so that scoped notification recipients
    resolve to a real user instead of the global fallback."""

    super_director = User.objects.create_user(
        username=username,
        email=f"{username}@example.com",
        role="super_director",
        password="pass",
    )
    group = OperationalGroup.objects.create(
        name=f"Supervisao {course.code} {username}", is_active=True
    )
    OperationalGroupMembership.objects.create(
        group=group,
        user=super_director,
        role_in_group=OperationalGroupMembership.ROLE_SUPERVISOR,
    )
    OperationalGroupCourse.objects.create(group=group, course=course)
    return super_director


def _existing_company(nif="500111222", *, email=None):
    return CompanyProfile.objects.create(
        user=None,
        nif=nif,
        legal_name="Empresa Existente",
        company_email=email or f"existing-{nif}@example.com",
        contact_name="Contacto",
        contact_email=email or f"existing-{nif}@example.com",
        status=CompanyProfile.STATUS_PENDING,
        activation_status=CompanyProfile.ACTIVATION_ONBOARDING,
        access_status=CompanyProfile.ACCESS_MANAGED_BY_SCHOOL,
    )


def _approved_catalog_company(
    course,
    school_year,
    *,
    nif="509999300",
    name="Hotel Catálogo",
    city="Cidade Exemplo",
    annual_active=True,
):
    company = CompanyProfile.objects.create(
        user=None,
        nif=nif,
        legal_name=name,
        trade_name=name,
        company_email=f"catalog-{nif}@example.com",
        contact_name="Contacto",
        contact_email=f"catalog-{nif}@example.com",
        city=city,
        status=CompanyProfile.STATUS_APPROVED,
        activation_status=CompanyProfile.ACTIVATION_ACTIVE,
        access_status=CompanyProfile.ACCESS_MANAGED_BY_SCHOOL,
    )
    CompanyCourseScope.objects.create(
        company=company,
        course=course,
        school_year=school_year,
        is_active=True,
    )
    if annual_active:
        CompanySchoolYearActivation.objects.create(
            company=company,
            school_year=school_year,
            is_active=True,
        )
    return company


def _manual_create_payload(course, school_year, *, nif, email):
    return {
        "legal_name": "Empresa Manual",
        "vat_number": nif,
        "company_email": email,
        "phone": "210000000",
        "address_line": "Rua X",
        "contact_name": "Ana Contacto",
        "course_ids": [course.id],
        "school_year": school_year.code,
    }


@pytest.mark.django_db
def test_dc_create_notifies_supervisor_super_director():
    school_year = _active_year()
    course = Course.objects.create(name="TIS", code="TIS")
    director = _director_with_operational_course(course, school_year, username="director-notify")
    super_director = _supervisor_super_director(course, username="super-notify")

    client = APIClient()
    client.force_authenticate(user=director)
    response = client.post(
        "/api/companies/",
        _manual_create_payload(course, school_year, nif="509999111", email="notify@example.com"),
        format="json",
    )
    assert response.status_code == 201, response.data
    assert Notification.objects.filter(
        recipient=super_director,
        type="company_manual_created_pending_review",
    ).exists()


@pytest.mark.django_db
def test_dc_create_rejects_multiple_courses():
    school_year = _active_year()
    course_a = Course.objects.create(name="TIS", code="TIS")
    course_b = Course.objects.create(name="GPSI", code="GPSI")
    director = _director_with_operational_course(course_a, school_year, username="director-multi")
    # também dar acesso ao course_b para que a falha seja sobre o número de cursos
    _director_with_operational_course(course_b, school_year, username="director-multi-b")
    # mas mantemos o user `director` autenticado, que só gere course_a.
    client = APIClient()
    client.force_authenticate(user=director)
    response = client.post(
        "/api/companies/",
        {
            **_manual_create_payload(course_a, school_year, nif="509999112", email="multi@example.com"),
            "course_ids": [course_a.id, course_b.id],
        },
        format="json",
    )
    assert response.status_code in {400, 403}
    assert not CompanyProfile.objects.filter(nif="509999112").exists()


@pytest.mark.django_db
def test_dc_create_with_existing_nif_returns_400_without_duplicating():
    school_year = _active_year()
    course = Course.objects.create(name="TIS", code="TIS")
    director = _director_with_operational_course(course, school_year, username="director-dup")
    _supervisor_super_director(course, username="super-dup")
    _existing_company(nif="509999113")

    client = APIClient()
    client.force_authenticate(user=director)
    response = client.post(
        "/api/companies/",
        _manual_create_payload(course, school_year, nif="509999113", email="dup@example.com"),
        format="json",
    )
    assert response.status_code == 400
    assert CompanyProfile.objects.filter(nif="509999113").count() == 1


@pytest.mark.django_db
def test_lookup_by_nif_returns_existing_company_data():
    school_year = _active_year()
    course = Course.objects.create(name="TIS", code="TIS")
    director = _director_with_operational_course(course, school_year, username="director-lookup")
    _supervisor_super_director(course, username="super-lookup")
    company = _existing_company(nif="509999114")
    # company já está aprovada e com scope ativo para o curso do DC
    company.status = CompanyProfile.STATUS_APPROVED
    company.activation_status = CompanyProfile.ACTIVATION_ACTIVE
    company.save(update_fields=["status", "activation_status", "updated_at"])
    CompanyCourseScope.objects.create(
        company=company, course=course, school_year=school_year, is_active=True
    )
    CompanySchoolYearActivation.objects.create(
        company=company, school_year=school_year, is_active=True
    )

    client = APIClient()
    client.force_authenticate(user=director)
    response = client.get("/api/companies/lookup-by-nif/", {"nif": "509999114"})
    assert response.status_code == 200
    assert response.data["exists"] is True
    assert response.data["company"]["nif"] == "509999114"
    course_ids = [c["id"] for c in response.data["active_courses_in_active_school_year"]]
    assert course.id in course_ids


@pytest.mark.django_db
def test_lookup_by_nif_returns_false_when_missing():
    school_year = _active_year()
    course = Course.objects.create(name="TIS", code="TIS")
    director = _director_with_operational_course(course, school_year, username="director-miss")
    client = APIClient()
    client.force_authenticate(user=director)
    response = client.get("/api/companies/lookup-by-nif/", {"nif": "509999199"})
    assert response.status_code == 200
    assert response.data == {"exists": False}


@pytest.mark.django_db
def test_lookup_by_nif_finds_company_outside_directors_course_without_leaking_other_scopes():
    """A company existing for ANOTHER course must still be detected as a duplicate
    by the requesting DC, but the DC must NOT see scopes outside their visibility."""

    school_year = _active_year()
    own_course = Course.objects.create(name="TIS", code="TIS")
    other_course = Course.objects.create(name="GPSI", code="GPSI")
    director = _director_with_operational_course(own_course, school_year, username="director-outside-lookup")
    company = _existing_company(nif="509999200")
    # company is active for OTHER course only
    CompanyCourseScope.objects.create(
        company=company, course=other_course, school_year=school_year, is_active=True
    )

    client = APIClient()
    client.force_authenticate(user=director)
    response = client.get("/api/companies/lookup-by-nif/", {"nif": "509999200"})
    assert response.status_code == 200
    assert response.data["exists"] is True
    assert response.data["company"]["nif"] == "509999200"
    # Outside-of-scope course must NOT leak to the DC
    assert response.data["active_courses_in_active_school_year"] == []
    assert response.data["already_active_for_my_course"] is False
    assert response.data["has_pending_request_for_my_course"] is False


@pytest.mark.django_db
def test_lookup_by_nif_marks_already_active_for_my_course():
    school_year = _active_year()
    course = Course.objects.create(name="TIS", code="TIS")
    director = _director_with_operational_course(course, school_year, username="director-active-lookup")
    company = _existing_company(nif="509999201")
    CompanyCourseScope.objects.create(
        company=company, course=course, school_year=school_year, is_active=True
    )

    client = APIClient()
    client.force_authenticate(user=director)
    response = client.get("/api/companies/lookup-by-nif/", {"nif": "509999201"})
    assert response.status_code == 200
    assert response.data["exists"] is True
    assert response.data["already_active_for_my_course"] is True
    assert response.data["has_pending_request_for_my_course"] is False


@pytest.mark.django_db
def test_lookup_by_nif_marks_pending_request_for_my_course():
    school_year = _active_year()
    course = Course.objects.create(name="TIS", code="TIS")
    director = _director_with_operational_course(course, school_year, username="director-pending-lookup")
    company = _existing_company(nif="509999202")
    CompanyCourseAssociationRequest.objects.create(
        company=company,
        course=course,
        school_year=school_year,
        status=CompanyCourseAssociationRequest.STATUS_PENDING,
        requested_by=director,
    )

    client = APIClient()
    client.force_authenticate(user=director)
    response = client.get("/api/companies/lookup-by-nif/", {"nif": "509999202"})
    assert response.status_code == 200
    assert response.data["exists"] is True
    assert response.data["already_active_for_my_course"] is False
    assert response.data["has_pending_request_for_my_course"] is True


@pytest.mark.django_db
def test_lookup_by_nif_super_director_sees_all_scopes():
    """Super Director sees every active course scope regardless of operational groups."""

    school_year = _active_year()
    course_a = Course.objects.create(name="TIS", code="TIS")
    course_b = Course.objects.create(name="GPSI", code="GPSI")
    super_director = _supervisor_super_director(course_a, username="super-lookup-all")
    company = _existing_company(nif="509999203")
    CompanyCourseScope.objects.create(
        company=company, course=course_a, school_year=school_year, is_active=True
    )
    CompanyCourseScope.objects.create(
        company=company, course=course_b, school_year=school_year, is_active=True
    )

    client = APIClient()
    client.force_authenticate(user=super_director)
    response = client.get(
        "/api/companies/lookup-by-nif/",
        {"nif": "509999203"},
        HTTP_X_ACTING_CONTEXT="super_director",
    )
    assert response.status_code == 200
    assert response.data["exists"] is True
    course_ids = {c["id"] for c in response.data["active_courses_in_active_school_year"]}
    assert {course_a.id, course_b.id}.issubset(course_ids)


@pytest.mark.django_db
def test_lookup_by_nif_validates_nif_format():
    school_year = _active_year()
    course = Course.objects.create(name="TIS", code="TIS")
    director = _director_with_operational_course(course, school_year, username="director-invalid-lookup")
    client = APIClient()
    client.force_authenticate(user=director)

    # Missing param
    response = client.get("/api/companies/lookup-by-nif/")
    assert response.status_code == 400
    # Non-numeric
    response = client.get("/api/companies/lookup-by-nif/", {"nif": "abc"})
    assert response.status_code == 400
    # Wrong length
    response = client.get("/api/companies/lookup-by-nif/", {"nif": "12345"})
    assert response.status_code == 400


@pytest.mark.django_db
def test_director_catalog_lists_approved_companies_without_my_course_association():
    school_year = _active_year()
    own_course = Course.objects.create(name="Turismo", code="TUR")
    other_course = Course.objects.create(name="Hotelaria", code="HOT")
    director = _director_with_operational_course(own_course, school_year, username="director-catalog")
    company = _approved_catalog_company(other_course, school_year, nif="509999301", name="Hotel Atlântico")

    client = APIClient()
    client.force_authenticate(user=director)
    response = client.get(
        "/api/companies/catalog/",
        {"course_id": own_course.id},
        HTTP_X_ACTING_CONTEXT="director",
    )

    assert response.status_code == 200, response.data
    row = next(item for item in response.data["results"] if item["uuid"] == str(company.uuid))
    assert row["name"] == "Hotel Atlântico"
    assert row["is_associated_to_my_course"] is False
    assert row["has_pending_request_for_my_course"] is False
    assert row["available_action"] == "request_association"


@pytest.mark.django_db
def test_director_catalog_filters_by_nif_and_authorized_course():
    school_year = _active_year()
    own_course = Course.objects.create(name="Turismo", code="TUR")
    matching_course = Course.objects.create(name="Hotelaria", code="HOT")
    other_course = Course.objects.create(name="Informática", code="INF")
    director = _director_with_operational_course(own_course, school_year, username="director-catalog-filter")
    wanted = _approved_catalog_company(matching_course, school_year, nif="509999302", name="Hotel Filtro")
    _approved_catalog_company(other_course, school_year, nif="509999303", name="Empresa Errada")

    client = APIClient()
    client.force_authenticate(user=director)
    response = client.get(
        "/api/companies/catalog/",
        {
            "course_id": own_course.id,
            "nif": "302",
            "authorized_course_id": matching_course.id,
        },
        HTTP_X_ACTING_CONTEXT="director",
    )

    assert response.status_code == 200, response.data
    uuids = {item["uuid"] for item in response.data["results"]}
    assert str(wanted.uuid) in uuids
    assert len(uuids) == 1


@pytest.mark.django_db
def test_director_catalog_marks_associated_and_pending_states():
    school_year = _active_year()
    own_course = Course.objects.create(name="Turismo", code="TUR")
    other_course = Course.objects.create(name="Hotelaria", code="HOT")
    director = _director_with_operational_course(own_course, school_year, username="director-catalog-states")
    associated = _approved_catalog_company(own_course, school_year, nif="509999304", name="Empresa Associada")
    pending = _approved_catalog_company(other_course, school_year, nif="509999305", name="Empresa Pendente")
    CompanyCourseAssociationRequest.objects.create(
        company=pending,
        course=own_course,
        school_year=school_year,
        status=CompanyCourseAssociationRequest.STATUS_PENDING,
        requested_by=director,
    )

    client = APIClient()
    client.force_authenticate(user=director)
    response = client.get(
        "/api/companies/catalog/",
        {"course_id": own_course.id},
        HTTP_X_ACTING_CONTEXT="director",
    )

    assert response.status_code == 200, response.data
    rows = {item["uuid"]: item for item in response.data["results"]}
    assert rows[str(associated.uuid)]["my_course_state"] == "associated"
    assert rows[str(associated.uuid)]["available_action"] == "already_associated"
    assert rows[str(pending.uuid)]["my_course_state"] == "pending"
    assert rows[str(pending.uuid)]["available_action"] == "pending_request"


@pytest.mark.django_db
def test_director_catalog_request_association_uses_approval_queue():
    school_year = _active_year()
    own_course = Course.objects.create(name="Turismo", code="TUR")
    other_course = Course.objects.create(name="Hotelaria", code="HOT")
    director = _director_with_operational_course(own_course, school_year, username="director-catalog-request")
    company = _approved_catalog_company(other_course, school_year, nif="509999306", name="Empresa Pedido")

    client = APIClient()
    client.force_authenticate(user=director)
    response = client.post(
        f"/api/companies/{company.uuid}/request-course-association/",
        {"course_id": own_course.id, "note": "Parceiro de turismo."},
        format="json",
        HTTP_X_ACTING_CONTEXT="director",
    )

    assert response.status_code == 201, response.data
    assert response.data["status"] == "pending"
    assert CompanyCourseAssociationRequest.objects.filter(
        company=company,
        course=own_course,
        school_year=school_year,
        status=CompanyCourseAssociationRequest.STATUS_PENDING,
        note="Parceiro de turismo.",
    ).exists()
    assert not CompanyCourseScope.objects.filter(
        company=company,
        course=own_course,
        school_year=school_year,
        is_active=True,
    ).exists()


@pytest.mark.django_db
def test_director_catalog_blocks_inactive_company_association():
    school_year = _active_year()
    own_course = Course.objects.create(name="Turismo", code="TUR")
    other_course = Course.objects.create(name="Hotelaria", code="HOT")
    director = _director_with_operational_course(own_course, school_year, username="director-catalog-inactive")
    company = _approved_catalog_company(
        other_course,
        school_year,
        nif="509999307",
        name="Empresa Inativa",
        annual_active=False,
    )

    client = APIClient()
    client.force_authenticate(user=director)
    catalog = client.get(
        "/api/companies/catalog/",
        {"course_id": own_course.id, "association_state": "inactive"},
        HTTP_X_ACTING_CONTEXT="director",
    )
    assert catalog.status_code == 200, catalog.data
    row = next(item for item in catalog.data["results"] if item["uuid"] == str(company.uuid))
    assert row["my_course_state"] == "inactive"
    assert row["available_action"] == "inactive"

    response = client.post(
        f"/api/companies/{company.uuid}/request-course-association/",
        {"course_id": own_course.id},
        format="json",
        HTTP_X_ACTING_CONTEXT="director",
    )
    assert response.status_code == 400


@pytest.mark.django_db
def test_director_catalog_rejects_course_outside_scope():
    school_year = _active_year()
    own_course = Course.objects.create(name="Turismo", code="TUR")
    outside_course = Course.objects.create(name="Informática", code="INF")
    director = _director_with_operational_course(own_course, school_year, username="director-catalog-outside")

    client = APIClient()
    client.force_authenticate(user=director)
    response = client.get(
        "/api/companies/catalog/",
        {"course_id": outside_course.id},
        HTTP_X_ACTING_CONTEXT="director",
    )

    assert response.status_code == 403


@pytest.mark.django_db
def test_dc_requests_association_creates_pending_request_and_notifies_super_director():
    school_year = _active_year()
    course = Course.objects.create(name="TIS", code="TIS")
    director = _director_with_operational_course(course, school_year, username="director-req")
    super_director = _supervisor_super_director(course, username="super-req")
    company = _existing_company(nif="509999115")

    client = APIClient()
    client.force_authenticate(user=director)
    response = client.post(
        f"/api/companies/{company.uuid}/request-course-association/",
        {"course_id": course.id},
        format="json",
    )
    assert response.status_code == 201, response.data
    assert response.data["status"] == "pending"
    assert CompanyCourseAssociationRequest.objects.filter(
        company=company,
        course=course,
        school_year=school_year,
        status=CompanyCourseAssociationRequest.STATUS_PENDING,
        requested_by=director,
    ).exists()
    assert Notification.objects.filter(
        recipient=super_director,
        type="company_course_association_requested",
    ).exists()


@pytest.mark.django_db
def test_duplicate_association_request_returns_already_pending():
    school_year = _active_year()
    course = Course.objects.create(name="TIS", code="TIS")
    director = _director_with_operational_course(course, school_year, username="director-dup-req")
    _supervisor_super_director(course, username="super-dup-req")
    company = _existing_company(nif="509999116")

    client = APIClient()
    client.force_authenticate(user=director)
    first = client.post(
        f"/api/companies/{company.uuid}/request-course-association/",
        {"course_id": course.id},
        format="json",
    )
    assert first.status_code == 201
    second = client.post(
        f"/api/companies/{company.uuid}/request-course-association/",
        {"course_id": course.id},
        format="json",
    )
    assert second.status_code == 200
    assert second.data["status"] == "already_pending"
    assert (
        CompanyCourseAssociationRequest.objects.filter(
            company=company,
            course=course,
            school_year=school_year,
            status=CompanyCourseAssociationRequest.STATUS_PENDING,
        ).count()
        == 1
    )


@pytest.mark.django_db
def test_association_request_returns_already_active_when_company_already_active():
    school_year = _active_year()
    course = Course.objects.create(name="TIS", code="TIS")
    director = _director_with_operational_course(course, school_year, username="director-already")
    company = _existing_company(nif="509999117")
    CompanyCourseScope.objects.create(
        company=company, course=course, school_year=school_year, is_active=True
    )

    client = APIClient()
    client.force_authenticate(user=director)
    response = client.post(
        f"/api/companies/{company.uuid}/request-course-association/",
        {"course_id": course.id},
        format="json",
    )
    assert response.status_code == 200
    assert response.data["status"] == "already_active"


@pytest.mark.django_db
def test_dc_cannot_request_association_for_course_outside_scope():
    school_year = _active_year()
    own_course = Course.objects.create(name="TIS", code="TIS")
    other_course = Course.objects.create(name="GPSI", code="GPSI")
    director = _director_with_operational_course(own_course, school_year, username="director-outside")
    company = _existing_company(nif="509999118")

    client = APIClient()
    client.force_authenticate(user=director)
    response = client.post(
        f"/api/companies/{company.uuid}/request-course-association/",
        {"course_id": other_course.id},
        format="json",
    )
    assert response.status_code == 403


@pytest.mark.django_db
def test_super_director_approve_associates_company_and_notifies_director():
    school_year = _active_year()
    course = Course.objects.create(name="TIS", code="TIS")
    director = _director_with_operational_course(course, school_year, username="director-approve")
    super_director = _supervisor_super_director(course, username="super-approve")
    company = _existing_company(nif="509999119")

    client = APIClient()
    client.force_authenticate(user=director)
    creation = client.post(
        f"/api/companies/{company.uuid}/request-course-association/",
        {"course_id": course.id},
        format="json",
    )
    assert creation.status_code == 201
    request_id = creation.data["request_id"]

    client.force_authenticate(user=super_director)
    approval = client.post(
        f"/api/companies/association-requests/{request_id}/approve/",
        {},
        format="json",
        HTTP_X_ACTING_CONTEXT="super_director",
    )
    assert approval.status_code == 200, approval.data
    assert approval.data["status"] == CompanyCourseAssociationRequest.STATUS_APPROVED

    company.refresh_from_db()
    assert company.status == CompanyProfile.STATUS_APPROVED
    assert company.activation_status == CompanyProfile.ACTIVATION_ACTIVE
    assert company.approved_by == super_director
    assert CompanyCourseScope.objects.filter(
        company=company, course=course, school_year=school_year, is_active=True
    ).exists()
    assert CompanySchoolYearActivation.objects.filter(
        company=company, school_year=school_year, is_active=True
    ).exists()
    assert Notification.objects.filter(
        recipient=director,
        type="company_approved_for_course",
    ).exists()


@pytest.mark.django_db
def test_super_director_reject_marks_request_and_notifies_director():
    school_year = _active_year()
    course = Course.objects.create(name="TIS", code="TIS")
    director = _director_with_operational_course(course, school_year, username="director-reject")
    super_director = _supervisor_super_director(course, username="super-reject")
    company = _existing_company(nif="509999120")

    client = APIClient()
    client.force_authenticate(user=director)
    creation = client.post(
        f"/api/companies/{company.uuid}/request-course-association/",
        {"course_id": course.id},
        format="json",
    )
    request_id = creation.data["request_id"]

    client.force_authenticate(user=super_director)
    rejection = client.post(
        f"/api/companies/association-requests/{request_id}/reject/",
        {"rejection_reason": "Empresa não cumpre requisitos."},
        format="json",
        HTTP_X_ACTING_CONTEXT="super_director",
    )
    assert rejection.status_code == 200
    assert rejection.data["status"] == CompanyCourseAssociationRequest.STATUS_REJECTED

    request_obj = CompanyCourseAssociationRequest.objects.get(id=request_id)
    assert request_obj.status == CompanyCourseAssociationRequest.STATUS_REJECTED
    assert request_obj.reviewed_by == super_director
    assert request_obj.rejection_reason == "Empresa não cumpre requisitos."

    # Empresa não foi aprovada nem ativada
    company.refresh_from_db()
    assert company.status == CompanyProfile.STATUS_PENDING
    assert not CompanyCourseScope.objects.filter(company=company, is_active=True).exists()
    assert Notification.objects.filter(
        recipient=director, type="company_association_rejected"
    ).exists()


@pytest.mark.django_db
def test_director_cannot_approve_association_request():
    school_year = _active_year()
    course = Course.objects.create(name="TIS", code="TIS")
    director = _director_with_operational_course(course, school_year, username="director-approver")
    _supervisor_super_director(course, username="super-approver")
    company = _existing_company(nif="509999121")

    client = APIClient()
    client.force_authenticate(user=director)
    creation = client.post(
        f"/api/companies/{company.uuid}/request-course-association/",
        {"course_id": course.id},
        format="json",
    )
    request_id = creation.data["request_id"]

    response = client.post(
        f"/api/companies/association-requests/{request_id}/approve/",
        {},
        format="json",
    )
    assert response.status_code == 403


@pytest.mark.django_db
def test_super_director_create_with_activate_now_false_stays_pending():
    school_year = _active_year()
    course = Course.objects.create(name="TIS", code="TIS")
    super_director = _supervisor_super_director(course, username="super-pending")

    client = APIClient()
    client.force_authenticate(user=super_director)
    response = client.post(
        "/api/companies/",
        {
            **_manual_create_payload(course, school_year, nif="509999122", email="company-super-pending@example.com"),
            "activate_now": False,
        },
        format="json",
        HTTP_X_ACTING_CONTEXT="super_director",
    )
    assert response.status_code == 201, response.data
    company = CompanyProfile.objects.get(nif="509999122")
    assert company.status == CompanyProfile.STATUS_PENDING
    assert not CompanyCourseScope.objects.filter(company=company, is_active=True).exists()
    assert not CompanySchoolYearActivation.objects.filter(
        company=company, is_active=True
    ).exists()
    assert CompanyCourseAssociationRequest.objects.filter(
        company=company, status=CompanyCourseAssociationRequest.STATUS_PENDING
    ).exists()


@pytest.mark.django_db
def test_super_director_create_with_activate_now_true_activates_immediately():
    school_year = _active_year()
    course = Course.objects.create(name="TIS", code="TIS")
    super_director = _supervisor_super_director(course, username="super-now")

    client = APIClient()
    client.force_authenticate(user=super_director)
    response = client.post(
        "/api/companies/",
        {
            **_manual_create_payload(course, school_year, nif="509999123", email="company-super-now@example.com"),
            "activate_now": True,
        },
        format="json",
        HTTP_X_ACTING_CONTEXT="super_director",
    )
    assert response.status_code == 201, response.data
    company = CompanyProfile.objects.get(nif="509999123")
    assert company.status == CompanyProfile.STATUS_APPROVED
    assert company.activation_status == CompanyProfile.ACTIVATION_ACTIVE
    assert CompanyCourseScope.objects.filter(
        company=company, course=course, school_year=school_year, is_active=True
    ).exists()
    assert CompanySchoolYearActivation.objects.filter(
        company=company, school_year=school_year, is_active=True
    ).exists()
