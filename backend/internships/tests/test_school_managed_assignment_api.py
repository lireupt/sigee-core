from datetime import date

import pytest
from rest_framework.test import APIClient

from internships.models import Internship, InternshipAssignment, InternshipExpectedLogDay, InternshipScheduleDay
from users.models import (
    CompanyCourse,
    CompanyCourseScope,
    CompanyLocation,
    CompanyProfile,
    CompanySchoolYearActivation,
    CompanyTutor,
    Course,
    DomainEvent,
    SchoolYear,
    StudentEnrollment,
    StudentProfile,
    User,
)


def _active_year():
    return SchoolYear.objects.create(
        code="2025/2026",
        starts_on=date(2025, 9, 1),
        ends_on=date(2026, 7, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )


def _company_for_course(course, school_year):
    company = CompanyProfile.objects.create(
        nif="509888777",
        legal_name="Empresa Operacional",
        trade_name="Empresa Operacional",
        name="Empresa Operacional",
        company_email="operacional@example.com",
        contact_name="Contacto",
        contact_email="operacional@example.com",
        status=CompanyProfile.STATUS_APPROVED,
        activation_status=CompanyProfile.ACTIVATION_ACTIVE,
        access_status=CompanyProfile.ACCESS_MANAGED_BY_SCHOOL,
        uses_tutors=True,
    )
    CompanyCourse.objects.create(company=company, course=course, is_active=True)
    CompanyCourseScope.objects.create(company=company, course=course, school_year=school_year, is_active=True)
    CompanySchoolYearActivation.objects.create(company=company, school_year=school_year, is_active=True)
    return company


def _student_for_course(course, school_year, *, username="student-school-assignment"):
    student = User.objects.create_user(
        username=username,
        email=f"{username}@escola.example",
        role="student",
        password="pass",
    )
    profile = StudentProfile.objects.create(
        user=student,
        course=course,
        curso=course.name,
        class_group="12A",
        school_year=school_year.code,
    )
    StudentEnrollment.objects.create(
        student_profile=profile,
        school_year=school_year,
        course=course,
        class_group="12A",
        curricular_year=3,
    )
    return student


def _payload(course, *, student=None, location=None):
    payload = {
        "course": course.id,
        "title": "Técnico de informática",
        "description": "Acompanhamento operacional.",
        "location": "Unidade central",
        "slots": 1,
        "final_start_date": "2026-01-05",
        "final_end_date": "2026-01-16",
        "final_weekdays": ["mon", "tue", "wed"],
        "final_time_start": "09:00",
        "final_time_end": "13:00",
        "final_break_minutes": 0,
        "required_total_minutes": 2400,
        "final_days": [
            {"weekday": "mon", "expected_hours": "4.00", "is_active": True},
            {"weekday": "tue", "expected_hours": "4.00", "is_active": True},
            {"weekday": "wed", "expected_hours": "4.00", "is_active": True},
        ],
        "note": "Colocação criada pela escola.",
    }
    if student is not None:
        payload["student_id"] = student.id
    if location:
        payload["company_location"] = location.id
        payload["location"] = location.name
    return payload


def _company_proposal_payload(course):
    return {
        "course": course.id,
        "title": "Técnico de informática",
        "description": "Acompanhamento operacional.",
        "location": "Unidade central",
        "slots": 1,
        "suggested_start_date": "2026-01-05",
        "suggested_end_date": "2026-01-16",
        "suggested_weekdays": ["mon", "tue", "wed"],
        "suggested_time_start": "09:00",
        "suggested_time_end": "13:00",
        "suggested_break_minutes": 0,
        "suggested_total_minutes": 240,
        "suggested_days": [
            {"weekday": "mon", "expected_hours": "4.00", "is_active": True},
            {"weekday": "tue", "expected_hours": "4.00", "is_active": True},
            {"weekday": "wed", "expected_hours": "4.00", "is_active": True},
        ],
    }


@pytest.mark.django_db
def test_super_director_creates_opportunity_only_without_student():
    school_year = _active_year()
    course = Course.objects.create(name="Informática", code="INF")
    company = _company_for_course(course, school_year)
    location = CompanyLocation.objects.create(company=company, name="Cidade Exemplo", city="Cidade Exemplo")
    actor = User.objects.create_user(
        username="super-school-opportunity",
        email="super-school-opportunity@escola.example",
        role="super_director",
        password="pass",
    )

    client = APIClient()
    client.force_authenticate(actor)
    response = client.post(
        f"/api/companies/{company.uuid}/school-managed-assignments/",
        _payload(course, location=location),
        format="json",
        HTTP_X_ACTING_CONTEXT="super_director",
    )

    assert response.status_code == 201, response.data
    assert response.data["assignment"] is None
    internship = Internship.objects.get(id=response.data["internship"]["id"])
    assert internship.status == Internship.STATUS_ACTIVE
    assert internship.source == Internship.SOURCE_SUPER_DIRECTOR_CREATED
    assert internship.created_on_behalf_of_company is False
    assert InternshipAssignment.objects.count() == 0
    assert InternshipScheduleDay.objects.filter(internship=internship, phase="final", is_active=True).count() == 3
    assert DomainEvent.objects.filter(
        event_type="school_internship_opportunity_created", entity_id=str(internship.id)
    ).exists()


@pytest.mark.django_db
def test_school_created_company_proposal_without_student_is_immediately_approved():
    school_year = _active_year()
    course = Course.objects.create(name="Informática", code="INF")
    company = _company_for_course(course, school_year)
    student = _student_for_course(course, school_year, username="student-approved-proposal")
    actor = User.objects.create_user(
        username="super-school-company-proposal",
        email="super-school-company-proposal@escola.example",
        role="super_director",
        password="pass",
    )

    client = APIClient()
    client.force_authenticate(actor)
    response = client.post(
        f"/api/companies/{company.uuid}/internship-proposals/",
        _company_proposal_payload(course),
        format="json",
        HTTP_X_ACTING_CONTEXT="super_director",
    )

    assert response.status_code == 201, response.data
    internship = Internship.objects.get(id=response.data["id"])
    assert internship.status == Internship.STATUS_APPROVED
    assert internship.source == Internship.SOURCE_SUPER_DIRECTOR_CREATED
    assert internship.created_on_behalf_of_company is True
    assert internship.submitted_at is not None
    assert internship.approved_at is not None

    assign_response = client.post(
        f"/api/internships/{internship.id}/assign/",
        {"student_id": student.id, "note": "Atribuição após criação sem aluno."},
        format="json",
        HTTP_X_ACTING_CONTEXT="super_director",
    )

    assert assign_response.status_code == 201, assign_response.data
    assignment = InternshipAssignment.objects.get(id=assign_response.data["id"])
    assert assignment.status == InternshipAssignment.STATUS_PROPOSED


@pytest.mark.django_db
def test_super_director_creates_opportunity_and_assigns_student_in_one_call():
    school_year = _active_year()
    course = Course.objects.create(name="Informática", code="INF")
    company = _company_for_course(course, school_year)
    student = _student_for_course(course, school_year)
    location = CompanyLocation.objects.create(company=company, name="Cidade Exemplo", city="Cidade Exemplo")
    actor = User.objects.create_user(
        username="super-school-assignment",
        email="super-school-assignment@escola.example",
        role="super_director",
        password="pass",
    )

    client = APIClient()
    client.force_authenticate(actor)
    response = client.post(
        f"/api/companies/{company.uuid}/school-managed-assignments/",
        _payload(course, student=student, location=location),
        format="json",
        HTTP_X_ACTING_CONTEXT="super_director",
    )

    assert response.status_code == 201, response.data
    assert response.data["assignment"] is not None
    assignment = InternshipAssignment.objects.select_related("internship").get(id=response.data["assignment"]["id"])
    internship = assignment.internship
    assert internship.status == Internship.STATUS_ACTIVE
    assert internship.source == Internship.SOURCE_SUPER_DIRECTOR_CREATED
    assert assignment.status == InternshipAssignment.STATUS_ACCEPTED
    assert assignment.company_location == location
    # Tutor is never set at creation — it is attached later through the dedicated flow.
    assert assignment.company_tutor is None
    assert InternshipExpectedLogDay.objects.filter(assignment=assignment).exists()
    assert DomainEvent.objects.filter(
        event_type="school_internship_opportunity_created", entity_id=str(internship.id)
    ).exists()
    assert DomainEvent.objects.filter(
        event_type="school_managed_assignment_created", entity_id=str(assignment.id)
    ).exists()


@pytest.mark.django_db
def test_super_director_can_create_assignment_for_parent_company_without_location():
    school_year = _active_year()
    course = Course.objects.create(name="Informática", code="INF")
    company = _company_for_course(course, school_year)
    CompanyLocation.objects.create(company=company, name="Cidade Exemplo", city="Cidade Exemplo")
    student = _student_for_course(course, school_year, username="student-parent-company")
    actor = User.objects.create_user(
        username="super-parent-company",
        email="super-parent-company@escola.example",
        role="super_director",
        password="pass",
    )
    payload = _payload(course, student=student)
    payload["company_location"] = None
    payload["location"] = ""

    client = APIClient()
    client.force_authenticate(actor)
    response = client.post(
        f"/api/companies/{company.uuid}/school-managed-assignments/",
        payload,
        format="json",
        HTTP_X_ACTING_CONTEXT="super_director",
    )

    assert response.status_code == 201, response.data
    assignment = InternshipAssignment.objects.select_related("internship", "company_location").get(
        id=response.data["assignment"]["id"]
    )
    assert assignment.company_location is None
    assert assignment.internship.location == company.trade_name
    assert response.data["assignment"]["company_location_id"] is None
    assert response.data["assignment"]["company_location_name"] == f"{company.trade_name} (empresa mãe)"

    company_user = User.objects.create_user(
        username="company-parent-list",
        email="company-parent-list@example.com",
        role="company",
        password="pass",
    )
    company.user = company_user
    company.save(update_fields=["user"])
    client.force_authenticate(company_user)
    list_response = client.get("/api/company/internships/")

    assert list_response.status_code == 200, list_response.data
    rows = list_response.data.get("results", list_response.data)
    assert any(str(row["id"]) == str(assignment.id) for row in rows)


@pytest.mark.django_db
def test_super_director_assigns_student_to_existing_school_opportunity():
    school_year = _active_year()
    course = Course.objects.create(name="Informática", code="INF")
    company = _company_for_course(course, school_year)
    student = _student_for_course(course, school_year, username="student-later")
    location = CompanyLocation.objects.create(company=company, name="Cidade Exemplo", city="Cidade Exemplo")
    actor = User.objects.create_user(
        username="super-school-later",
        email="super-school-later@escola.example",
        role="super_director",
        password="pass",
    )

    client = APIClient()
    client.force_authenticate(actor)
    create_response = client.post(
        f"/api/companies/{company.uuid}/school-managed-assignments/",
        _payload(course, location=location),
        format="json",
        HTTP_X_ACTING_CONTEXT="super_director",
    )
    assert create_response.status_code == 201, create_response.data
    internship_id = create_response.data["internship"]["id"]

    assign_response = client.post(
        f"/api/companies/{company.uuid}/school-internships/{internship_id}/assign-student/",
        {"student_id": student.id, "company_location": location.id, "note": "Atribuído mais tarde."},
        format="json",
        HTTP_X_ACTING_CONTEXT="super_director",
    )

    assert assign_response.status_code == 201, assign_response.data
    assignment = InternshipAssignment.objects.get(id=assign_response.data["id"])
    assert str(assignment.internship_id) == str(internship_id)
    assert assignment.status == InternshipAssignment.STATUS_ACCEPTED
    assert assignment.company_tutor is None
    assert assignment.company_location == location


@pytest.mark.django_db
def test_super_director_updates_existing_school_opportunity_before_assignment():
    school_year = _active_year()
    course = Course.objects.create(name="Informática", code="INF")
    company = _company_for_course(course, school_year)
    student = _student_for_course(course, school_year, username="student-updated-opportunity")
    actor = User.objects.create_user(
        username="super-school-edit",
        email="super-school-edit@escola.example",
        role="super_director",
        password="pass",
    )

    client = APIClient()
    client.force_authenticate(actor)
    create_response = client.post(
        f"/api/companies/{company.uuid}/school-managed-assignments/",
        _payload(course),
        format="json",
        HTTP_X_ACTING_CONTEXT="super_director",
    )
    assert create_response.status_code == 201, create_response.data
    internship_id = create_response.data["internship"]["id"]
    update_payload = _payload(course)
    update_payload["title"] = "Técnico de turismo"
    update_payload["description"] = "Acompanhamento atualizado."
    update_payload["final_time_start"] = "10:00"
    update_payload["final_time_end"] = "14:00"
    # O planeamento final criado fica bloqueado; alterá-lo exige confirmação
    # explícita e motivo.
    update_payload["explicit_edit"] = True
    update_payload["reason"] = "Ajuste do horário antes da atribuição."

    update_response = client.patch(
        f"/api/companies/{company.uuid}/school-internships/{internship_id}/",
        update_payload,
        format="json",
        HTTP_X_ACTING_CONTEXT="super_director",
    )

    assert update_response.status_code == 200, update_response.data
    internship = Internship.objects.get(id=internship_id)
    assert internship.title == "Técnico de turismo"
    assert internship.description == "Acompanhamento atualizado."
    assert str(internship.final_time_start) == "10:00:00"
    assert str(internship.final_time_end) == "14:00:00"
    assert internship.status == Internship.STATUS_ACTIVE

    assign_response = client.post(
        f"/api/companies/{company.uuid}/school-internships/{internship_id}/assign-student/",
        {"student_id": student.id, "note": "Depois de editar."},
        format="json",
        HTTP_X_ACTING_CONTEXT="super_director",
    )
    assert assign_response.status_code == 201, assign_response.data
    assignment = InternshipAssignment.objects.get(id=assign_response.data["id"])
    assert assignment.status == InternshipAssignment.STATUS_ACCEPTED


@pytest.mark.django_db
def test_assign_student_promotes_legacy_draft_school_opportunity_to_active():
    school_year = _active_year()
    course = Course.objects.create(name="Informática", code="INF")
    company = _company_for_course(course, school_year)
    student = _student_for_course(course, school_year, username="student-legacy-draft")
    actor = User.objects.create_user(
        username="super-legacy-draft",
        email="super-legacy-draft@escola.example",
        role="super_director",
        password="pass",
    )
    internship = Internship.objects.create(
        company=company,
        course=course,
        school_year=school_year,
        title="Oportunidade legada",
        description="Criada pela escola antes da correção.",
        status=Internship.STATUS_DRAFT,
        source=Internship.SOURCE_SUPER_DIRECTOR_CREATED,
        final_start_date=date(2026, 1, 5),
        final_end_date=date(2026, 1, 16),
        final_weekdays=["mon", "tue", "wed"],
        final_time_start="09:00",
        final_time_end="13:00",
        final_total_minutes=240,
        required_total_minutes=2400,
    )

    client = APIClient()
    client.force_authenticate(actor)
    response = client.post(
        f"/api/companies/{company.uuid}/school-internships/{internship.id}/assign-student/",
        {"student_id": student.id, "note": "Atribuído depois."},
        format="json",
        HTTP_X_ACTING_CONTEXT="super_director",
    )

    assert response.status_code == 201, response.data
    internship.refresh_from_db()
    assignment = InternshipAssignment.objects.get(id=response.data["id"])
    assert internship.status == Internship.STATUS_ACTIVE
    assert internship.approved_at is not None
    assert internship.activated_at is not None
    assert assignment.status == InternshipAssignment.STATUS_ACCEPTED


@pytest.mark.django_db
def test_multi_slot_school_opportunity_fills_blocks_and_frees_on_cancellation():
    school_year = _active_year()
    course = Course.objects.create(name="Informática", code="INF")
    company = _company_for_course(course, school_year)
    location = CompanyLocation.objects.create(company=company, name="Cidade Exemplo", city="Cidade Exemplo")
    actor = User.objects.create_user(
        username="super-multi-slot",
        email="super-multi-slot@escola.example",
        role="super_director",
        password="pass",
    )
    students = [
        _student_for_course(course, school_year, username=f"student-multi-{slug}")
        for slug in ("a", "b", "c")
    ]

    client = APIClient()
    client.force_authenticate(actor)

    payload = _payload(course, location=location)
    payload["slots"] = 2
    create_response = client.post(
        f"/api/companies/{company.uuid}/school-managed-assignments/",
        payload,
        format="json",
        HTTP_X_ACTING_CONTEXT="super_director",
    )
    assert create_response.status_code == 201, create_response.data
    internship_id = create_response.data["internship"]["id"]

    def _assign(student):
        return client.post(
            f"/api/companies/{company.uuid}/school-internships/{internship_id}/assign-student/",
            {"student_id": student.id, "company_location": location.id},
            format="json",
            HTTP_X_ACTING_CONTEXT="super_director",
        )

    # Preenche as 2 vagas.
    first = _assign(students[0])
    second = _assign(students[1])
    assert first.status_code == 201, first.data
    assert second.status_code == 201, second.data

    # Cheia: a 3.ª atribuição é recusada.
    blocked = _assign(students[2])
    assert blocked.status_code == 400, blocked.data

    # Um aluno desiste/é cancelado → liberta a vaga.
    InternshipAssignment.objects.filter(id=first.data["id"]).update(
        status=InternshipAssignment.STATUS_CANCELLED
    )

    # A vaga libertada permite colocar o aluno que estava em espera.
    freed = _assign(students[2])
    assert freed.status_code == 201, freed.data

    internship = Internship.objects.get(id=internship_id)
    assert internship.occupied_slots() == 2
    assert internship.available_slots() == 0
    # O histórico (incluindo a colocação cancelada) continua visível.
    assert internship.assignments.count() == 3


@pytest.mark.django_db
def test_assigning_student_to_non_school_internship_is_rejected():
    school_year = _active_year()
    course = Course.objects.create(name="Informática", code="INF")
    company = _company_for_course(course, school_year)
    student = _student_for_course(course, school_year, username="student-company-internship")
    actor = User.objects.create_user(
        username="super-cross-source",
        email="super-cross-source@escola.example",
        role="super_director",
        password="pass",
    )
    company_internship = Internship.objects.create(
        company=company,
        course=course,
        school_year=school_year,
        title="Empresa criou",
        description="Proposta direta da empresa",
        status=Internship.STATUS_APPROVED,
        source=Internship.SOURCE_COMPANY_CREATED,
    )

    client = APIClient()
    client.force_authenticate(actor)
    response = client.post(
        f"/api/companies/{company.uuid}/school-internships/{company_internship.id}/assign-student/",
        {"student_id": student.id},
        format="json",
        HTTP_X_ACTING_CONTEXT="super_director",
    )

    assert response.status_code == 403


@pytest.mark.django_db
def test_school_managed_assignment_rejects_student_from_other_course():
    school_year = _active_year()
    course = Course.objects.create(name="Informática", code="INF")
    other_course = Course.objects.create(name="Turismo", code="TUR")
    company = _company_for_course(course, school_year)
    student = _student_for_course(other_course, school_year, username="student-other-course")
    actor = User.objects.create_user(
        username="super-school-other-course",
        email="super-school-other-course@escola.example",
        role="super_director",
        password="pass",
    )

    client = APIClient()
    client.force_authenticate(actor)
    response = client.post(
        f"/api/companies/{company.uuid}/school-managed-assignments/",
        _payload(course, student=student),
        format="json",
        HTTP_X_ACTING_CONTEXT="super_director",
    )

    assert response.status_code == 400
    assert Internship.objects.count() == 0
    assert InternshipAssignment.objects.count() == 0


@pytest.mark.django_db
def test_company_user_cannot_create_school_managed_assignment():
    school_year = _active_year()
    course = Course.objects.create(name="Informática", code="INF")
    company_user = User.objects.create_user(
        username="company-school-assignment",
        email="company-school-assignment@example.com",
        role="company",
        password="pass",
    )
    company = _company_for_course(course, school_year)
    company.user = company_user
    company.save(update_fields=["user"])
    student = _student_for_course(course, school_year, username="student-company-denied")

    client = APIClient()
    client.force_authenticate(company_user)
    response = client.post(
        f"/api/companies/{company.uuid}/school-managed-assignments/",
        _payload(course, student=student),
        format="json",
    )

    assert response.status_code in {403, 404}
    assert Internship.objects.count() == 0


@pytest.mark.django_db
def test_school_managed_assignment_ignores_tutor_field_if_sent():
    school_year = _active_year()
    course = Course.objects.create(name="Informática", code="INF")
    company = _company_for_course(course, school_year)
    student = _student_for_course(course, school_year)
    location = CompanyLocation.objects.create(company=company, name="Cidade Exemplo", city="Cidade Exemplo")
    tutor_user = User.objects.create_user(
        username="tutor-noop",
        email="tutor-noop@example.com",
        role="company_tutor",
        password="pass",
    )
    CompanyTutor.objects.create(user=tutor_user, company=company, is_active=True, default_location=location)
    actor = User.objects.create_user(
        username="super-tutor-noop",
        email="super-tutor-noop@escola.example",
        role="super_director",
        password="pass",
    )

    payload = _payload(course, student=student, location=location)
    payload["company_tutor"] = tutor_user.id  # silently ignored — tutor field no longer exists.

    client = APIClient()
    client.force_authenticate(actor)
    response = client.post(
        f"/api/companies/{company.uuid}/school-managed-assignments/",
        payload,
        format="json",
        HTTP_X_ACTING_CONTEXT="super_director",
    )

    assert response.status_code == 201, response.data
    assignment = InternshipAssignment.objects.get(id=response.data["assignment"]["id"])
    assert assignment.company_tutor is None
