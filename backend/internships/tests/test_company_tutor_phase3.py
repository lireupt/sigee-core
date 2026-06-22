"""Phase 3 — assign/remove tutor + location, tutor read-only namespace.

Validates:
- empresa institucional pode atribuir e remover tutor/unidade;
- empresa não pode usar tutor/unidade de outra empresa;
- tutor inativo / location inativa são rejeitados;
- uses_tutors=False bloqueia atribuição de tutor;
- tutor vê apenas os seus assignments via ``/api/tutor/assignments/``;
- tutor não consegue editar, operar daily logs nem aceder a assignments de terceiros;
- notificação ``TUTOR_ASSIGNED`` é gerada para o tutor.
"""

from datetime import timedelta

import pytest
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from internships.models import AssignmentOperationalResponsibilityHistory, Internship, InternshipAssignment, InternshipDailyLogEntry
from users.models import (
    CompanyLocation,
    CompanyProfile,
    CompanySchoolYearActivation,
    CompanyTutor,
    Course,
    Notification,
    SchoolYear,
    StudentEnrollment,
    StudentProfile,
    User,
)
from users.services.notification_types import NotificationType


COMPANY_INTERNSHIPS_BASE = "/api/company/internships"
TUTOR_ASSIGNMENTS_BASE = "/api/tutor/assignments"


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


def _make_school_year() -> SchoolYear:
    return SchoolYear.objects.create(
        code="2025/2026",
        starts_on="2025-09-01",
        ends_on="2026-08-31",
        status=SchoolYear.STATUS_ACTIVE,
    )


def _make_company(*, suffix: str, uses_tutors: bool = True, school_year: SchoolYear | None = None) -> CompanyProfile:
    user = User.objects.create_user(
        username=f"company_{suffix}",
        email=f"{suffix}@company.test",
        role="company",
        password="pass",
    )
    company = CompanyProfile.objects.create(
        user=user,
        nif=f"1{abs(hash(suffix)) % 10**8:08d}"[:9],
        legal_name=f"Empresa {suffix}",
        company_email=f"{suffix}@company.test",
        contact_name="C",
        contact_email="c@c.test",
        status=CompanyProfile.STATUS_APPROVED,
        activation_status=CompanyProfile.ACTIVATION_ACTIVE,
        uses_tutors=uses_tutors,
    )
    if school_year is not None:
        CompanySchoolYearActivation.objects.create(
            company=company,
            school_year=school_year,
            is_active=True,
            activated_at=timezone.now(),
        )
    return company


def _make_tutor(company: CompanyProfile, *, suffix: str = "t1", is_active: bool = True) -> tuple[User, CompanyTutor]:
    user = User.objects.create_user(
        username=f"tutor_{suffix}",
        email=f"tutor_{suffix}@company.test",
        role="company_tutor",
        password="pass",
        first_name="Manuel",
        last_name="Silva",
    )
    tutor = CompanyTutor.objects.create(user=user, company=company, is_active=is_active)
    return user, tutor


def _make_course(code: str = "TIS") -> Course:
    return Course.objects.create(name=f"Curso {code}", code=code)


def _make_internship(company: CompanyProfile, course: Course) -> Internship:
    return Internship.objects.create(
        company=company,
        course=course,
        title=f"Estágio {course.code}",
        description="D",
        slots=1,
        location="L",
        status=Internship.STATUS_APPROVED,
        start_date=timezone.now().date(),
        end_date=timezone.now().date() + timedelta(days=30),
    )


def _make_assignment(company: CompanyProfile, course: Course, school_year: SchoolYear, *, suffix: str = "a") -> InternshipAssignment:
    student = User.objects.create_user(
        username=f"stud_{suffix}",
        email=f"a{suffix}@escola.example",
        role="student",
        password="pass",
    )
    profile = StudentProfile.objects.create(user=student, course=course)
    enrollment = StudentEnrollment.objects.create(
        student_profile=profile,
        school_year=school_year,
        course=course,
        class_group="A",
        curricular_year=2,
    )
    internship = _make_internship(company, course)
    return InternshipAssignment.objects.create(
        internship=internship,
        enrollment=enrollment,
        status=InternshipAssignment.STATUS_PROPOSED,
    )


# ---------------------------------------------------------------------------
# Assign tutor — happy path + validations
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_company_can_assign_active_tutor_from_same_company():
    year = _make_school_year()
    course = _make_course("ATA")
    company = _make_company(suffix="assign", school_year=year)
    assignment = _make_assignment(company, course, year, suffix="assign")
    tutor_user, tutor = _make_tutor(company, suffix="assign")

    client = APIClient()
    client.force_authenticate(user=company.user)
    response = client.post(
        f"{COMPANY_INTERNSHIPS_BASE}/{assignment.id}/assign-tutor/",
        {"company_tutor": tutor.id},
        format="json",
    )
    assert response.status_code == status.HTTP_200_OK, response.content
    body = response.json()
    assert body["company_tutor_id"] == tutor_user.id
    assert body["company_tutor_email"] == tutor_user.email
    assignment.refresh_from_db()
    assert assignment.company_tutor_id == tutor_user.id
    # Notification was created for the tutor.
    assert Notification.objects.filter(
        recipient=tutor_user,
        type=NotificationType.TUTOR_ASSIGNED,
    ).exists()
    history = AssignmentOperationalResponsibilityHistory.objects.get(assignment=assignment)
    assert history.previous_actor_role == "company"
    assert history.new_actor_role == "company_tutor"
    assert history.new_company_tutor_id == tutor_user.id


@pytest.mark.django_db
def test_company_cannot_assign_tutor_when_uses_tutors_is_off():
    year = _make_school_year()
    course = _make_course("TOF")
    company = _make_company(suffix="off", uses_tutors=False, school_year=year)
    assignment = _make_assignment(company, course, year, suffix="off")
    _, tutor = _make_tutor(company, suffix="off")

    client = APIClient()
    client.force_authenticate(user=company.user)
    response = client.post(
        f"{COMPANY_INTERNSHIPS_BASE}/{assignment.id}/assign-tutor/",
        {"company_tutor": tutor.id},
        format="json",
    )
    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assignment.refresh_from_db()
    assert assignment.company_tutor_id is None


@pytest.mark.django_db
def test_company_cannot_assign_inactive_tutor():
    year = _make_school_year()
    course = _make_course("TIN")
    company = _make_company(suffix="inact", school_year=year)
    assignment = _make_assignment(company, course, year, suffix="inact")
    _, tutor = _make_tutor(company, suffix="inact", is_active=False)

    client = APIClient()
    client.force_authenticate(user=company.user)
    response = client.post(
        f"{COMPANY_INTERNSHIPS_BASE}/{assignment.id}/assign-tutor/",
        {"company_tutor": tutor.id},
        format="json",
    )
    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assignment.refresh_from_db()
    assert assignment.company_tutor_id is None


@pytest.mark.django_db
def test_company_cannot_assign_tutor_of_another_company():
    year = _make_school_year()
    course = _make_course("XCM")
    company_a = _make_company(suffix="xa", school_year=year)
    company_b = _make_company(suffix="xb", school_year=year)
    assignment = _make_assignment(company_a, course, year, suffix="xa")
    _, foreign_tutor = _make_tutor(company_b, suffix="foreign")

    client = APIClient()
    client.force_authenticate(user=company_a.user)
    response = client.post(
        f"{COMPANY_INTERNSHIPS_BASE}/{assignment.id}/assign-tutor/",
        {"company_tutor": foreign_tutor.id},
        format="json",
    )
    assert response.status_code == status.HTTP_400_BAD_REQUEST


# ---------------------------------------------------------------------------
# Remove tutor
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_company_can_remove_tutor():
    year = _make_school_year()
    course = _make_course("RM1")
    company = _make_company(suffix="rm", school_year=year)
    assignment = _make_assignment(company, course, year, suffix="rm")
    tutor_user, _ = _make_tutor(company, suffix="rm")
    assignment.company_tutor = tutor_user
    assignment.save(update_fields=["company_tutor"])

    client = APIClient()
    client.force_authenticate(user=company.user)
    response = client.post(
        f"{COMPANY_INTERNSHIPS_BASE}/{assignment.id}/remove-tutor/",
        {"reason": "Tutor indisponível"},
        format="json",
    )
    assert response.status_code == status.HTTP_200_OK
    assignment.refresh_from_db()
    assert assignment.company_tutor_id is None
    # The removed tutor receives a TUTOR_REMOVED notification.
    assert Notification.objects.filter(
        recipient=tutor_user,
        type=NotificationType.TUTOR_REMOVED,
    ).exists()
    history = AssignmentOperationalResponsibilityHistory.objects.get(assignment=assignment)
    assert history.previous_actor_role == "company_tutor"
    assert history.new_actor_role == "company"
    assert history.previous_company_tutor_id == tutor_user.id
    assert history.reason == "Tutor indisponível"


@pytest.mark.django_db
def test_company_must_send_reason_to_remove_tutor():
    year = _make_school_year()
    course = _make_course("RMR")
    company = _make_company(suffix="rmr", school_year=year)
    assignment = _make_assignment(company, course, year, suffix="rmr")
    tutor_user, _ = _make_tutor(company, suffix="rmr")
    assignment.company_tutor = tutor_user
    assignment.save(update_fields=["company_tutor"])

    client = APIClient()
    client.force_authenticate(user=company.user)
    response = client.post(f"{COMPANY_INTERNSHIPS_BASE}/{assignment.id}/remove-tutor/", {}, format="json")

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assignment.refresh_from_db()
    assert assignment.company_tutor_id == tutor_user.id


@pytest.mark.django_db
def test_company_can_reassign_tutor_and_previous_tutor_loses_access():
    year = _make_school_year()
    course = _make_course("TRF")
    company = _make_company(suffix="trf", school_year=year)
    assignment = _make_assignment(company, course, year, suffix="trf")
    assignment.status = InternshipAssignment.STATUS_ACCEPTED
    previous_user, _ = _make_tutor(company, suffix="trf_old")
    new_user, new_tutor = _make_tutor(company, suffix="trf_new")
    assignment.company_tutor = previous_user
    assignment.save(update_fields=["status", "company_tutor"])
    previous_log_count = InternshipDailyLogEntry.objects.filter(assignment=assignment).count()

    client = APIClient()
    client.force_authenticate(user=company.user)
    response = client.post(
        f"{COMPANY_INTERNSHIPS_BASE}/{assignment.id}/assign-tutor/",
        {"company_tutor": new_tutor.id, "reason": "Substituição"},
        format="json",
    )

    assert response.status_code == status.HTTP_200_OK, response.content
    assignment.refresh_from_db()
    assert assignment.company_tutor_id == new_user.id
    assert InternshipDailyLogEntry.objects.filter(assignment=assignment).count() == previous_log_count
    history = AssignmentOperationalResponsibilityHistory.objects.get(assignment=assignment)
    assert history.previous_company_tutor_id == previous_user.id
    assert history.new_company_tutor_id == new_user.id
    assert history.reason == "Substituição"

    client.force_authenticate(user=previous_user)
    old_response = client.get(f"{TUTOR_ASSIGNMENTS_BASE}/{assignment.id}/")
    assert old_response.status_code == status.HTTP_404_NOT_FOUND

    client.force_authenticate(user=new_user)
    new_response = client.get(f"{TUTOR_ASSIGNMENTS_BASE}/{assignment.id}/")
    assert new_response.status_code == status.HTTP_200_OK


# ---------------------------------------------------------------------------
# Assign / remove location
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_company_can_assign_and_remove_active_location():
    year = _make_school_year()
    course = _make_course("LOC")
    company = _make_company(suffix="loc", school_year=year)
    assignment = _make_assignment(company, course, year, suffix="loc")
    location = CompanyLocation.objects.create(company=company, name="Localidade Exemplo")

    client = APIClient()
    client.force_authenticate(user=company.user)
    response = client.post(
        f"{COMPANY_INTERNSHIPS_BASE}/{assignment.id}/assign-location/",
        {"company_location": location.id},
        format="json",
    )
    assert response.status_code == status.HTTP_200_OK
    body = response.json()
    assert body["company_location_id"] == location.id
    assert body["company_location_name"] == "Localidade Exemplo"

    response = client.post(
        f"{COMPANY_INTERNSHIPS_BASE}/{assignment.id}/remove-location/",
        format="json",
    )
    assert response.status_code == status.HTTP_200_OK
    assignment.refresh_from_db()
    assert assignment.company_location_id is None


@pytest.mark.django_db
def test_company_cannot_assign_inactive_location():
    year = _make_school_year()
    course = _make_course("LIN")
    company = _make_company(suffix="lin", school_year=year)
    assignment = _make_assignment(company, course, year, suffix="lin")
    location = CompanyLocation.objects.create(company=company, name="Localidade Exemplo", is_active=False)

    client = APIClient()
    client.force_authenticate(user=company.user)
    response = client.post(
        f"{COMPANY_INTERNSHIPS_BASE}/{assignment.id}/assign-location/",
        {"company_location": location.id},
        format="json",
    )
    assert response.status_code == status.HTTP_400_BAD_REQUEST


@pytest.mark.django_db
def test_company_cannot_assign_location_of_another_company():
    year = _make_school_year()
    course = _make_course("LCC")
    company_a = _make_company(suffix="lca", school_year=year)
    company_b = _make_company(suffix="lcb", school_year=year)
    assignment = _make_assignment(company_a, course, year, suffix="lca")
    other_location = CompanyLocation.objects.create(company=company_b, name="Outra")

    client = APIClient()
    client.force_authenticate(user=company_a.user)
    response = client.post(
        f"{COMPANY_INTERNSHIPS_BASE}/{assignment.id}/assign-location/",
        {"company_location": other_location.id},
        format="json",
    )
    assert response.status_code == status.HTTP_400_BAD_REQUEST


# ---------------------------------------------------------------------------
# Tutor read-only namespace
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_tutor_lists_only_their_own_assignments():
    year = _make_school_year()
    course = _make_course("TR1")
    company = _make_company(suffix="trown", school_year=year)
    tutor_user, _ = _make_tutor(company, suffix="trown")
    a1 = _make_assignment(company, course, year, suffix="ta")
    a1.company_tutor = tutor_user
    a1.save(update_fields=["company_tutor"])
    # Assignment without tutor — must NOT be visible.
    a2 = _make_assignment(company, _make_course("TR2"), year, suffix="tb")
    # Assignment of another tutor — must NOT be visible.
    other_tutor_user, _ = _make_tutor(company, suffix="trother")
    a3 = _make_assignment(company, _make_course("TR3"), year, suffix="tc")
    a3.company_tutor = other_tutor_user
    a3.save(update_fields=["company_tutor"])

    client = APIClient()
    client.force_authenticate(user=tutor_user)
    response = client.get(f"{TUTOR_ASSIGNMENTS_BASE}/")
    assert response.status_code == status.HTTP_200_OK
    payload = response.json()
    results = payload["results"] if isinstance(payload, dict) and "results" in payload else payload
    ids = {item["id"] for item in results}
    assert ids == {str(a1.id)}


@pytest.mark.django_db
def test_tutor_cannot_retrieve_assignment_of_another_tutor():
    year = _make_school_year()
    course = _make_course("TRX")
    company = _make_company(suffix="trxc", school_year=year)
    tutor_user, _ = _make_tutor(company, suffix="trxme")
    other_tutor_user, _ = _make_tutor(company, suffix="trxoth")
    assignment = _make_assignment(company, course, year, suffix="trxc")
    assignment.company_tutor = other_tutor_user
    assignment.save(update_fields=["company_tutor"])

    client = APIClient()
    client.force_authenticate(user=tutor_user)
    response = client.get(f"{TUTOR_ASSIGNMENTS_BASE}/{assignment.id}/")
    assert response.status_code == status.HTTP_404_NOT_FOUND


@pytest.mark.django_db
def test_tutor_cannot_call_assign_or_remove_endpoints():
    year = _make_school_year()
    course = _make_course("TRZ")
    company = _make_company(suffix="trzc", school_year=year)
    tutor_user, tutor = _make_tutor(company, suffix="trz")
    assignment = _make_assignment(company, course, year, suffix="trzc")
    assignment.company_tutor = tutor_user
    assignment.save(update_fields=["company_tutor"])

    client = APIClient()
    client.force_authenticate(user=tutor_user)
    for action_path in ["assign-tutor", "remove-tutor", "assign-location", "remove-location"]:
        response = client.post(
            f"{COMPANY_INTERNSHIPS_BASE}/{assignment.id}/{action_path}/",
            {"company_tutor": tutor.id, "company_location": 1},
            format="json",
        )
        assert response.status_code == status.HTTP_403_FORBIDDEN, (action_path, response.status_code)


@pytest.mark.django_db
def test_tutor_cannot_access_daily_log_review_endpoint():
    """Phase 3 contract: operational endpoints stay off-limits to tutors.

    ``StudentDailyLogEntryViewSet`` is the student write endpoint and a
    tutor must not be able to either consume it or impersonate a student
    review path. A simple authenticated GET should yield 403.
    """
    year = _make_school_year()
    course = _make_course("OPS")
    company = _make_company(suffix="ops", school_year=year)
    tutor_user, _ = _make_tutor(company, suffix="ops")
    client = APIClient()
    client.force_authenticate(user=tutor_user)
    response = client.get("/api/daily-log-entries/")
    assert response.status_code == status.HTTP_403_FORBIDDEN


# ---------------------------------------------------------------------------
# Company keeps seeing every assignment under its umbrella
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_company_still_lists_all_assignments_after_tutor_is_attached():
    year = _make_school_year()
    course = _make_course("FA1")
    company = _make_company(suffix="fa", school_year=year)
    tutor_user, _ = _make_tutor(company, suffix="fa")
    a1 = _make_assignment(company, course, year, suffix="fa1")
    a1.company_tutor = tutor_user
    a1.save(update_fields=["company_tutor"])
    a2 = _make_assignment(company, _make_course("FA2"), year, suffix="fa2")  # without tutor

    client = APIClient()
    client.force_authenticate(user=company.user)
    response = client.get(f"{COMPANY_INTERNSHIPS_BASE}/")
    assert response.status_code == status.HTTP_200_OK
    payload = response.json()
    results = payload["results"] if isinstance(payload, dict) and "results" in payload else payload
    ids = {item["id"] for item in results}
    assert ids == {str(a1.id), str(a2.id)}
