from datetime import timedelta

import pytest
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from internships.models import CandidateApplication, Internship, InternshipAssignment
from tests.helpers.director_scope import assign_director_to_course, ensure_class_group
from users.models import (
    CompanyCourse,
    CompanyProfile,
    Course,
    DirectorProfile,
    DomainEvent,
    Notification,
    OperationalGroup,
    OperationalGroupCourse,
    OperationalGroupMembership,
    SchoolYear,
    StudentEnrollment,
    StudentProfile,
    User,
)


def _mk_school_year(code="2025/2026"):
    return SchoolYear.objects.create(
        code=code,
        starts_on="2025-09-01",
        ends_on="2026-08-31",
        status=SchoolYear.STATUS_ACTIVE,
    )


def _mk_company(course, slug="base"):
    company_user = User.objects.create_user(
        username=f"company_{slug}",
        email=f"{slug}@company.com",
        role="company",
        password="pass",
    )
    company = CompanyProfile.objects.create(
        user=company_user,
        nif=f"{400000000 + course.id + len(slug):09d}",
        legal_name=f"Empresa {slug}",
        company_email=f"{slug}@company.com",
        contact_name="Contacto",
        contact_email="contacto@example.com",
        status=CompanyProfile.STATUS_APPROVED,
        activation_status=CompanyProfile.ACTIVATION_ACTIVE,
    )
    CompanyCourse.objects.create(company=company, course=course, is_active=True)
    return company_user, company


def _mk_director(course, school_year, slug="base"):
    user = User.objects.create_user(
        username=f"director_{slug}",
        email=f"director_{slug}@escola.example",
        role="director",
        password="pass",
    )
    DirectorProfile.objects.create(user=user)
    assign_director_to_course(
        user,
        course,
        school_year=school_year,
        curricular_year=2,
        class_group_code="A",
        group_name=f"Grupo dir {slug}",
    )
    return user


def _mk_super_director(course, school_year, slug="base"):
    user = User.objects.create_user(
        username=f"super_{slug}",
        email=f"super_{slug}@escola.example",
        role="super_director",
        password="pass",
    )
    group = OperationalGroup.objects.create(name=f"Grupo {slug}", is_active=True)
    OperationalGroupMembership.objects.create(group=group, user=user, role_in_group=OperationalGroupMembership.ROLE_SUPERVISOR)
    OperationalGroupCourse.objects.create(group=group, course=course)
    return user


def _mk_student(course, school_year, slug="base"):
    user = User.objects.create_user(
        username=f"student_{slug}",
        email=f"student_{slug}@escola.example",
        role="student",
        password="pass",
        first_name="Ana",
        last_name=slug.title(),
    )
    profile = StudentProfile.objects.create(user=user, course=course, curso=course.name)
    cg = ensure_class_group(course, school_year=school_year, curricular_year=2, code="A")
    enrollment = StudentEnrollment.objects.create(
        student_profile=profile,
        school_year=school_year,
        course=course,
        class_group="A",
        class_group_ref=cg,
        curricular_year=2,
    )
    return user, enrollment


def _mk_internship(course, company, school_year):
    return Internship.objects.create(
        company=company,
        course=course,
        school_year=school_year,
        title=f"Estágio {course.code}",
        description="Descrição",
        slots=2,
        location="Cidade Exemplo",
        status=Internship.STATUS_APPROVED,
        start_date=timezone.now().date() - timedelta(days=1),
        end_date=timezone.now().date() + timedelta(days=30),
    )


@pytest.mark.django_db
def test_application_and_assignment_events_create_notifications_and_emails(monkeypatch):
    sent = []
    monkeypatch.setattr("users.services.notifications.send_transactional_email", lambda **kwargs: sent.append(kwargs))

    year = _mk_school_year()
    course = Course.objects.create(name="TIS", code="TIS")
    director = _mk_director(course, year, "notif")
    super_director = _mk_super_director(course, year, "notif")
    company_user, company = _mk_company(course, "notif")
    internship = _mk_internship(course, company, year)
    student, _enrollment = _mk_student(course, year, "notif")

    client = APIClient()
    client.force_authenticate(user=student)
    apply_response = client.post("/api/applications/", {"internship_offer": str(internship.id)}, format="json")
    assert apply_response.status_code == status.HTTP_201_CREATED
    application = CandidateApplication.objects.get(pk=apply_response.data["id"])

    assert Notification.objects.filter(recipient=director, type="proposal_received").exists()
    assert Notification.objects.filter(recipient=super_director, type="proposal_received").exists()
    director_note = Notification.objects.filter(recipient=director, type="proposal_received").latest("created_at")
    super_note = Notification.objects.filter(recipient=super_director, type="proposal_received").latest("created_at")
    assert director_note.link == f"/director/offers/{internship.id}/review"
    assert super_note.link == "/super-director/applications"

    client.force_authenticate(user=director)
    shortlist_response = client.patch(
        f"/api/applications/{application.id}/",
        {"status": CandidateApplication.STATUS_SHORTLISTED},
        format="json",
    )
    assert shortlist_response.status_code == status.HTTP_200_OK
    assert Notification.objects.filter(recipient=student, type="proposal_created").exists()

    assignment_response = client.post("/api/assignments/", {"application_id": application.id}, format="json")
    assert assignment_response.status_code == status.HTTP_201_CREATED
    assignment = InternshipAssignment.objects.get(pk=assignment_response.data["id"])
    assert Notification.objects.filter(recipient=student, type="proposal_created").exists()

    client.force_authenticate(user=student)
    accept_response = client.post(f"/api/assignments/{assignment.id}/accept/", format="json")
    assert accept_response.status_code == status.HTTP_200_OK
    assert Notification.objects.filter(recipient=director, type="proposal_accepted").exists()
    assert Notification.objects.filter(recipient=super_director, type="proposal_accepted").exists()
    accepted_super = Notification.objects.filter(recipient=super_director, type="proposal_accepted").latest("created_at")
    assert accepted_super.link == f"/super-director/assignments/{assignment.id}"

    assert len(sent) >= 5
    assert any(item["to_email"] == student.email for item in sent)
    assert any(item["to_email"] == director.email for item in sent)


@pytest.mark.django_db
def test_student_decline_notifies_only_course_director(monkeypatch):
    sent = []
    monkeypatch.setattr("users.services.notifications.send_transactional_email", lambda **kwargs: sent.append(kwargs))

    year = _mk_school_year()
    course = Course.objects.create(name="INF", code="INF")
    director = _mk_director(course, year, "decline")
    super_director = _mk_super_director(course, year, "decline")
    company_user, company = _mk_company(course, "decline")
    internship = _mk_internship(course, company, year)
    student, enrollment = _mk_student(course, year, "decline")
    assignment = InternshipAssignment.objects.create(
        internship=internship,
        enrollment=enrollment,
        proposed_by=director,
    )

    client = APIClient()
    client.force_authenticate(user=student)
    response = client.post(f"/api/assignments/{assignment.id}/decline/", format="json")

    assert response.status_code == status.HTTP_200_OK
    assignment.refresh_from_db()
    assert assignment.status == InternshipAssignment.STATUS_DECLINED

    director_note = Notification.objects.get(recipient=director, type="proposal_declined")
    assert director_note.title == "Proposta recusada"
    assert director_note.link == f"/director/assignments/{assignment.id}"
    assert not Notification.objects.filter(recipient=company_user, type="proposal_declined").exists()
    assert not Notification.objects.filter(recipient=super_director, type="proposal_declined").exists()
    assert Notification.objects.filter(recipient=director, type="proposal_declined").count() == 1
    assert DomainEvent.objects.filter(
        event_type="proposal_declined",
        entity_type="InternshipAssignment",
        entity_id=str(assignment.id),
    ).count() == 1
    assert all(item["to_email"] != company_user.email for item in sent)
    assert any(item["to_email"] == director.email for item in sent)

    second_response = client.post(f"/api/assignments/{assignment.id}/decline/", format="json")
    assert second_response.status_code == status.HTTP_200_OK
    assert Notification.objects.filter(recipient=director, type="proposal_declined").count() == 1
    assert DomainEvent.objects.filter(
        event_type="proposal_declined",
        entity_type="InternshipAssignment",
        entity_id=str(assignment.id),
    ).count() == 1

    client.force_authenticate(user=company_user)
    notifications_response = client.get("/api/notifications/")
    assert notifications_response.status_code == status.HTTP_200_OK
    rows = notifications_response.data.get("results", notifications_response.data)
    assert not any(row["type"] == "proposal_declined" for row in rows)
    assert not any("recus" in f"{row['title']} {row['message']}".lower() for row in rows)


@pytest.mark.django_db
def test_company_evaluation_creates_notifications_for_student_and_scope_managers(monkeypatch):
    sent = []
    monkeypatch.setattr("users.services.notifications.send_transactional_email", lambda **kwargs: sent.append(kwargs))

    year = _mk_school_year()
    course = Course.objects.create(name="TUR", code="TUR")
    director = _mk_director(course, year, "eval")
    super_director = _mk_super_director(course, year, "eval")
    company_user, company = _mk_company(course, "eval")
    internship = Internship.objects.create(
        company=company,
        course=course,
        school_year=year,
        title="Estágio Eval",
        description="Descrição",
        slots=1,
        location="Cidade Exemplo",
        status=Internship.STATUS_ACTIVE,
        start_date=timezone.localdate() - timedelta(days=10),
        end_date=timezone.localdate() + timedelta(days=10),
    )
    student, enrollment = _mk_student(course, year, "eval")
    assignment = InternshipAssignment.objects.create(
        internship=internship,
        enrollment=enrollment,
        status=InternshipAssignment.STATUS_COMPLETED,
    )

    client = APIClient()
    client.force_authenticate(user=company_user)
    response = client.post(
        f"/api/company/internships/{assignment.id}/evaluate/",
        {"classification": 18, "comment": "Muito bom", "completion_confirmation": True},
        format="json",
    )

    assert response.status_code == status.HTTP_200_OK
    assert Notification.objects.filter(recipient=student, type="company_evaluation_submitted").exists()
    assert Notification.objects.filter(recipient=director, type="company_evaluation_submitted").exists()
    assert Notification.objects.filter(recipient=super_director, type="company_evaluation_submitted").exists()
    director_note = Notification.objects.filter(recipient=director, type="company_evaluation_submitted").latest("created_at")
    super_note = Notification.objects.filter(recipient=super_director, type="company_evaluation_submitted").latest("created_at")
    assert director_note.link == f"/director/assignments/{assignment.id}"
    assert super_note.link == f"/super-director/assignments/{assignment.id}"
    assert any(item["to_email"] == student.email for item in sent)
