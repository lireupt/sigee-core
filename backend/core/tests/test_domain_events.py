from datetime import date, timedelta

import pytest
from django.contrib import admin
from django.core.exceptions import PermissionDenied
from django.test.client import RequestFactory
from rest_framework import status
from rest_framework.test import APIClient

from internships.models import Internship, InternshipAssignment
from users.admin import SchoolYearAdmin
from tests.helpers.director_scope import assign_director_to_course
from users.models import (
    CompanyCourse,
    CompanyProfile,
    Course,
    DirectorProfile,
    DomainEvent,
    SchoolYear,
    StudentProfile,
    User,
)


@pytest.mark.django_db
def test_assignment_creation_emits_domain_event_with_scope():
    year = SchoolYear.objects.create(
        code="2025/2026",
        starts_on=date(2025, 9, 1),
        ends_on=date(2026, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    course = Course.objects.create(name="TIS", code="TIS")
    director = User.objects.create_user(username="dir_evt", email="dir_evt@escola.example", role="director", password="pass")
    DirectorProfile.objects.create(user=director)
    assign_director_to_course(
        director,
        course,
        school_year=year,
        curricular_year=2,
        class_group_code=f"2A-{course.code}",
    )
    student = User.objects.create_user(username="stud_evt", email="stud_evt@escola.example", role="student", password="pass")
    StudentProfile.objects.create(user=student, course=course, curso=course.name)
    company_user = User.objects.create_user(username="comp_evt", email="comp_evt@company.com", role="company", password="pass")
    company = CompanyProfile.objects.create(
        user=company_user,
        nif="313131313",
        legal_name="ACME",
        company_email="comp_evt@company.com",
        contact_name="Contact",
        contact_email="contact@example.com",
        status=CompanyProfile.STATUS_APPROVED,
        activation_status=CompanyProfile.ACTIVATION_ACTIVE,
    )
    CompanyCourse.objects.create(company=company, course=course, is_active=True)
    internship = Internship.objects.create(
        company=company,
        course=course,
        title="Stage EVT",
        description="Desc",
        slots=1,
        location="Porto",
        status=Internship.STATUS_APPROVED,
        start_date=date(2025, 10, 1),
        end_date=date(2025, 12, 31),
    )

    client = APIClient()
    client.force_authenticate(director)
    resp = client.post(f"/api/internships/{internship.id}/assign/", {"student_id": student.id}, format="json")
    assert resp.status_code == status.HTTP_201_CREATED

    event = DomainEvent.objects.filter(event_type="proposal_created").order_by("-occurred_at").first()
    assert event is not None
    assert event.actor_id == director.id
    assert event.scope_school_year_id == year.id
    assert event.scope_course_id == course.id
    assert event.entity_type == "InternshipAssignment"
    assert event.entity_id == resp.data["id"]
    assert set(event.metadata.keys()) == {"status"}


@pytest.mark.django_db
def test_timesheet_submitted_emits_domain_event_with_scope():
    year = SchoolYear.objects.create(
        code="2025/2026",
        starts_on=date(2025, 9, 1),
        ends_on=date(2026, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    course = Course.objects.create(name="ENG", code="ENG")
    director = User.objects.create_user(username="dir_ts", email="dir_ts@escola.example", role="director", password="pass")
    student = User.objects.create_user(username="stud_ts", email="stud_ts@escola.example", role="student", password="pass")
    profile = StudentProfile.objects.create(user=student, course=course, curso=course.name)
    from users.models import StudentEnrollment

    enrollment = StudentEnrollment.objects.create(student_profile=profile, school_year=year, course=course)
    company_user = User.objects.create_user(username="comp_ts", email="comp_ts@company.com", role="company", password="pass")
    company = CompanyProfile.objects.create(
        user=company_user,
        nif="414141414",
        legal_name="ACME",
        company_email="comp_ts@company.com",
        contact_name="Contact",
        contact_email="contact@example.com",
        status=CompanyProfile.STATUS_APPROVED,
        activation_status=CompanyProfile.ACTIVATION_ACTIVE,
    )
    internship = Internship.objects.create(
        company=company,
        course=course,
        title="Stage TS",
        description="Desc",
        slots=1,
        location="Porto",
        status=Internship.STATUS_ACTIVE,
        start_date=date.today() - timedelta(days=2),
        end_date=date.today() + timedelta(days=2),
    )
    InternshipAssignment.objects.create(
        internship=internship,
        enrollment=enrollment,
        proposed_by=director,
        status=InternshipAssignment.STATUS_ACCEPTED,
    )

    client = APIClient()
    client.force_authenticate(student)
    create_resp = client.post(
        "/api/timesheets/",
        {
            "internship": str(internship.id),
            "date": str(date.today()),
            "start_time": "09:00",
            "end_time": "10:00",
            "break_minutes": 0,
        },
        format="json",
    )
    assert create_resp.status_code == status.HTTP_201_CREATED

    submit_resp = client.post(f"/api/timesheets/{create_resp.data['id']}/submit/")
    assert submit_resp.status_code == status.HTTP_200_OK

    event = DomainEvent.objects.filter(event_type="timesheet_submitted").order_by("-occurred_at").first()
    assert event is not None
    assert event.actor_id == student.id
    assert event.scope_school_year_id == year.id
    assert event.scope_course_id == course.id
    assert event.entity_type == "TimesheetEntry"
    assert event.entity_id == str(create_resp.data["id"])
    assert set(event.metadata.keys()) == {"from_status", "to_status"}


@pytest.mark.django_db
def test_school_year_admin_action_emits_activation_and_closure_events():
    active = SchoolYear.objects.create(
        code="2024/2025",
        starts_on=date(2024, 9, 1),
        ends_on=date(2025, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    target = SchoolYear.objects.create(
        code="2025/2026",
        starts_on=date(2025, 9, 1),
        ends_on=date(2026, 8, 31),
        status=SchoolYear.STATUS_PLANNED,
    )
    admin_user = User.objects.create_superuser(username="admin_evt", email="admin_evt@escola.example", password="pass")

    model_admin = SchoolYearAdmin(SchoolYear, admin.site)
    model_admin.message_user = lambda *args, **kwargs: None
    request = RequestFactory().post("/admin/users/schoolyear/")
    request.user = admin_user

    model_admin.set_active_year(request, SchoolYear.objects.filter(pk=target.pk))

    active.refresh_from_db()
    target.refresh_from_db()
    assert active.status == SchoolYear.STATUS_CLOSED
    assert target.status == SchoolYear.STATUS_ACTIVE

    closed_event = DomainEvent.objects.filter(event_type="school_year_closed", entity_id=str(active.id)).first()
    activated_event = DomainEvent.objects.filter(event_type="school_year_activated", entity_id=str(target.id)).first()
    assert closed_event is not None
    assert activated_event is not None
    assert closed_event.actor_id == admin_user.id
    assert activated_event.actor_id == admin_user.id
    assert closed_event.scope_school_year_id == active.id
    assert activated_event.scope_school_year_id == target.id
    assert set(closed_event.metadata.keys()) == {"from_status", "to_status"}
    assert set(activated_event.metadata.keys()) == {"from_status", "to_status"}


@pytest.mark.django_db
def test_school_year_admin_action_requires_superuser():
    target = SchoolYear.objects.create(
        code="2025/2026",
        starts_on=date(2025, 9, 1),
        ends_on=date(2026, 8, 31),
        status=SchoolYear.STATUS_PLANNED,
    )
    operator = User.objects.create_user(
        username="operator_evt",
        email="operator_evt@escola.example",
        role="super_director",
        password="pass",
    )

    model_admin = SchoolYearAdmin(SchoolYear, admin.site)
    model_admin.message_user = lambda *args, **kwargs: None
    request = RequestFactory().post("/admin/users/schoolyear/")
    request.user = operator

    with pytest.raises(PermissionDenied):
        model_admin.set_active_year(request, SchoolYear.objects.filter(pk=target.pk))

    target.refresh_from_db()
    assert target.status == SchoolYear.STATUS_PLANNED
