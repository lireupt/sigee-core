from datetime import timedelta
from decimal import Decimal

import pytest
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from internships.models import FinalPlanningRevision, Internship, InternshipAssignment, InternshipScheduleDay
from internships.serializers import InternshipSerializer
from internships.utils.schedule import (
    get_internship_schedule_days,
    get_total_weekly_expected_hours,
    normalize_weekday_list,
    replace_internship_schedule_days,
)
from tests.helpers.director_scope import assign_director_to_course, ensure_class_group
from users.models import (
    CompanyCourseScope,
    CompanyProfile,
    CompanySchoolYearActivation,
    Course,
    OperationalGroup,
    OperationalGroupCourse,
    OperationalGroupMembership,
    SchoolYear,
    StudentEnrollment,
    StudentProfile,
    User,
)


def _mk_school_year():
    return SchoolYear.objects.create(
        code="2025/2026",
        starts_on="2025-09-01",
        ends_on="2026-08-31",
        status=SchoolYear.STATUS_ACTIVE,
    )


def _mk_course():
    return Course.objects.create(name="TIS", code="TIS")


def _mk_company(*, course, school_year, slug="planning"):
    user = User.objects.create_user(
        username=f"company_{slug}",
        email=f"{slug}@company.com",
        role="company",
        password="pass",
    )
    company = CompanyProfile.objects.create(
        user=user,
        nif=f"{820000000 + len(slug):09d}",
        legal_name=f"Empresa {slug}",
        company_email=f"{slug}@company.com",
        contact_name="Contact",
        contact_email="contact@example.com",
        status=CompanyProfile.STATUS_APPROVED,
        activation_status=CompanyProfile.ACTIVATION_ACTIVE,
    )
    CompanyCourseScope.objects.create(company=company, course=course, school_year=school_year, is_active=True)
    CompanySchoolYearActivation.objects.create(company=company, school_year=school_year, is_active=True)
    return user, company


def _mk_director(*, course, school_year, slug="planning"):
    user = User.objects.create_user(
        username=f"director_{slug}",
        email=f"{slug}@escola.example",
        role="director",
        password="pass",
    )
    assign_director_to_course(
        user,
        course,
        school_year=school_year,
        curricular_year=3,
        class_group_code="A",
        group_name=f"Grupo {slug}",
    )
    return user


def _mk_internship(*, company, course, school_year):
    return Internship.objects.create(
        company=company,
        course=course,
        school_year=school_year,
        title="Estágio planeamento",
        description="Descrição",
        location="Cidade Exemplo",
        slots=1,
        status=Internship.STATUS_APPROVED,
    )


def _mk_student(*, course, school_year, slug="planning"):
    student = User.objects.create_user(
        username=f"student_{slug}",
        email=f"{slug}@escola.example",
        role="student",
        password="pass",
    )
    profile = StudentProfile.objects.create(user=student, course=course, curso=course.name)
    cg = ensure_class_group(course, school_year=school_year, curricular_year=3, code="A")
    enrollment = StudentEnrollment.objects.create(
        student_profile=profile,
        school_year=school_year,
        course=course,
        class_group="A",
        class_group_ref=cg,
        curricular_year=3,
    )
    return student, enrollment


def _final_planning_payload(*, start=None, required_total_minutes=900, final_time_end="18:00"):
    future_start = start or (timezone.localdate() + timedelta(days=7))
    return {
        "planned_start_date": future_start.isoformat(),
        "required_total_minutes": required_total_minutes,
        "final_start_date": future_start.isoformat(),
        "final_end_date": (future_start + timedelta(days=117)).isoformat(),
        "final_time_start": "09:00",
        "final_time_end": final_time_end,
        "final_break_minutes": 60,
        "final_total_minutes": 480,
        "final_days": [
            {"weekday": "mon", "expected_hours": 8, "is_active": True},
            {"weekday": "thu", "expected_hours": 8, "is_active": True},
        ],
    }


@pytest.mark.django_db
def test_normalize_weekday_list_accepts_legacy_formats():
    normalized = normalize_weekday_list([3, "segunda-feira", "FRI", "0", "sun", "wed"])
    assert normalized == ["mon", "wed", "fri", "sun"]


@pytest.mark.django_db
def test_serializer_returns_weekdays_monday_first_for_legacy_fields():
    school_year = _mk_school_year()
    course = _mk_course()
    _, company = _mk_company(course=course, school_year=school_year, slug="legacy-order")
    internship = Internship.objects.create(
        company=company,
        course=course,
        school_year=school_year,
        title="Legacy order",
        description="Desc",
        location="Cidade Exemplo",
        slots=1,
        suggested_weekdays=["fri", "mon", "wed"],
        suggested_time_start="09:00",
        suggested_time_end="17:00",
        suggested_break_minutes=60,
        suggested_daily_minutes=420,
    )

    data = InternshipSerializer(internship).data

    assert data["suggested_weekdays"] == ["mon", "wed", "fri"]
    assert [item["weekday"] for item in data["suggested_days"]] == ["mon", "wed", "fri"]


@pytest.mark.django_db
def test_company_create_persists_suggested_schedule_days_and_normalizes_summary():
    school_year = _mk_school_year()
    course = _mk_course()
    company_user, company = _mk_company(course=course, school_year=school_year, slug="create-days")
    client = APIClient()
    client.force_authenticate(user=company_user)

    response = client.post(
        "/api/internships/",
        {
            "course": course.id,
            "title": "Sugestão semanal",
            "description": "Desc",
            "location": "Cidade Exemplo",
            "slots": 1,
            "suggested_start_date": "2025-10-01",
            "suggested_end_date": "2026-01-31",
            "suggested_notes": "Horário variável",
            "suggested_days": [
                {"weekday": "wed", "expected_hours": 6, "is_active": True},
                {"weekday": 1, "expected_hours": 7, "is_active": True},
                {"weekday": "fri", "expected_hours": 5.5, "is_active": True},
            ],
        },
        format="json",
    )

    assert response.status_code == status.HTTP_201_CREATED
    internship = Internship.objects.get(pk=response.data["id"])
    assert internship.proposed_weekdays == []
    assert internship.suggested_weekdays == ["mon", "wed", "fri"]
    assert list(
        internship.schedule_days.filter(phase=InternshipScheduleDay.PHASE_SUGGESTED).values_list("weekday", flat=True)
    ) == ["fri", "mon", "wed"]
    assert response.data["suggested_weekdays"] == ["mon", "wed", "fri"]
    assert [item["weekday"] for item in response.data["suggested_days"]] == ["mon", "wed", "fri"]
    assert response.data["suggested_total_weekly_hours"] == 18.5
    assert response.data["suggested_notes"] == "Horário variável"


@pytest.mark.django_db
def test_replace_internship_schedule_days_safely_inactivates_missing_rows():
    school_year = _mk_school_year()
    course = _mk_course()
    _, company = _mk_company(course=course, school_year=school_year, slug="replace-days")
    internship = _mk_internship(company=company, course=course, school_year=school_year)

    replace_internship_schedule_days(
        internship,
        InternshipScheduleDay.PHASE_SUGGESTED,
        [
            {"weekday": "mon", "expected_hours": 7, "is_active": True},
            {"weekday": "wed", "expected_hours": 6, "is_active": True},
        ],
    )
    replace_internship_schedule_days(
        internship,
        InternshipScheduleDay.PHASE_SUGGESTED,
        [
            {"weekday": "wed", "expected_hours": 5, "is_active": True},
            {"weekday": "fri", "expected_hours": 4, "is_active": True},
        ],
    )

    rows = {
        row.weekday: (float(row.expected_hours), row.is_active)
        for row in internship.schedule_days.filter(phase=InternshipScheduleDay.PHASE_SUGGESTED)
    }
    assert rows["mon"] == (7.0, False)
    assert rows["wed"] == (5.0, True)
    assert rows["fri"] == (4.0, True)


@pytest.mark.django_db
def test_total_weekly_expected_hours_uses_child_rows():
    school_year = _mk_school_year()
    course = _mk_course()
    _, company = _mk_company(course=course, school_year=school_year, slug="weekly-total")
    internship = _mk_internship(company=company, course=course, school_year=school_year)
    replace_internship_schedule_days(
        internship,
        InternshipScheduleDay.PHASE_SUGGESTED,
        [
            {"weekday": "mon", "expected_hours": Decimal("7.5"), "is_active": True},
            {"weekday": "tue", "expected_hours": Decimal("6.0"), "is_active": True},
            {"weekday": "wed", "expected_hours": Decimal("4.5"), "is_active": False},
        ],
    )

    assert get_total_weekly_expected_hours(internship, InternshipScheduleDay.PHASE_SUGGESTED) == 13.5


@pytest.mark.django_db
def test_legacy_schedule_fields_fall_back_to_structured_days_when_rows_do_not_exist():
    school_year = _mk_school_year()
    course = _mk_course()
    _, company = _mk_company(course=course, school_year=school_year, slug="legacy-fallback")
    internship = Internship.objects.create(
        company=company,
        course=course,
        school_year=school_year,
        title="Fallback",
        description="Desc",
        location="Cidade Exemplo",
        slots=1,
        suggested_weekdays=[5, 1, 3],
        suggested_time_start="09:00",
        suggested_time_end="17:00",
        suggested_break_minutes=60,
        suggested_daily_minutes=420,
        final_weekdays=["fri", "mon"],
        final_time_start="10:00",
        final_time_end="16:00",
        final_break_minutes=0,
    )

    suggested_days = get_internship_schedule_days(internship, InternshipScheduleDay.PHASE_SUGGESTED)
    final_days = get_internship_schedule_days(internship, InternshipScheduleDay.PHASE_FINAL)

    assert [item["weekday"] for item in suggested_days] == ["mon", "wed", "fri"]
    assert suggested_days[0]["expected_hours"] == 7.0
    assert [item["weekday"] for item in final_days] == ["mon", "fri"]
    assert final_days[0]["expected_hours"] == 6.0


@pytest.mark.django_db
def test_director_finalize_schedule_stores_final_child_rows_and_keeps_proposed_dormant():
    school_year = _mk_school_year()
    course = _mk_course()
    _, company = _mk_company(course=course, school_year=school_year, slug="finalize-days")
    director = _mk_director(course=course, school_year=school_year, slug="finalize-days")
    internship = _mk_internship(company=company, course=course, school_year=school_year)
    internship.proposed_weekdays = ["sun"]
    internship.proposed_start_date = school_year.starts_on
    internship.save(update_fields=["proposed_weekdays", "proposed_start_date"])
    future_start = timezone.localdate() + timedelta(days=7)
    future_end = future_start + timedelta(days=117)

    client = APIClient()
    client.force_authenticate(user=director)
    response = client.post(
        f"/api/internships/{internship.id}/finalize_schedule/",
        {
            "planned_start_date": future_start.isoformat(),
            "required_total_minutes": 900,
            "final_start_date": future_start.isoformat(),
            "final_end_date": future_end.isoformat(),
            "final_time_start": "09:00",
            "final_time_end": "18:00",
            "final_break_minutes": 60,
            "final_total_minutes": 480,
            "final_days": [
                {"weekday": "thu", "expected_hours": 8, "is_active": True},
                {"weekday": "mon", "expected_hours": 7, "is_active": True},
            ],
        },
        format="json",
    )

    assert response.status_code == status.HTTP_200_OK
    internship.refresh_from_db()
    assert internship.final_weekdays == ["mon", "thu"]
    assert internship.proposed_weekdays == ["sun"]
    assert internship.finalized_by_id == director.id
    assert internship.finalized_at is not None
    assert [item["weekday"] for item in response.data["final_days"]] == ["mon", "thu"]
    assert response.data["final_total_weekly_hours"] == 15.0
    assert list(
        internship.schedule_days.filter(phase=InternshipScheduleDay.PHASE_FINAL).values_list("weekday", flat=True)
    ) == ["mon", "thu"]
    assert internship.final_planning_locked is True
    assert internship.final_planning_approved_by_id == director.id
    assert internship.final_planning_approved_at is not None
    assert FinalPlanningRevision.objects.filter(internship=internship).count() == 0


@pytest.mark.django_db
def test_locked_final_planning_rejects_silent_changes_without_reason():
    school_year = _mk_school_year()
    course = _mk_course()
    _, company = _mk_company(course=course, school_year=school_year, slug="locked-silent")
    director = _mk_director(course=course, school_year=school_year, slug="locked-silent")
    internship = _mk_internship(company=company, course=course, school_year=school_year)
    client = APIClient()
    client.force_authenticate(user=director)

    first = client.post(
        f"/api/internships/{internship.id}/finalize_schedule/",
        _final_planning_payload(),
        format="json",
    )
    assert first.status_code == status.HTTP_200_OK

    changed = _final_planning_payload(required_total_minutes=960)
    response = client.post(
        f"/api/internships/{internship.id}/finalize_schedule/",
        changed,
        format="json",
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert "bloqueado" in str(response.data)
    assert FinalPlanningRevision.objects.filter(internship=internship).count() == 0


@pytest.mark.django_db
def test_locked_final_planning_accepts_explicit_change_and_records_revision():
    school_year = _mk_school_year()
    course = _mk_course()
    _, company = _mk_company(course=course, school_year=school_year, slug="locked-reason")
    director = _mk_director(course=course, school_year=school_year, slug="locked-reason")
    internship = _mk_internship(company=company, course=course, school_year=school_year)
    client = APIClient()
    client.force_authenticate(user=director)

    first = client.post(
        f"/api/internships/{internship.id}/finalize_schedule/",
        _final_planning_payload(required_total_minutes=900),
        format="json",
    )
    assert first.status_code == status.HTTP_200_OK

    payload = _final_planning_payload(required_total_minutes=960)
    payload["explicit_edit"] = True
    payload["reason"] = "Ajuste acordado com a empresa."
    response = client.post(
        f"/api/internships/{internship.id}/finalize_schedule/",
        payload,
        format="json",
    )

    assert response.status_code == status.HTTP_200_OK
    internship.refresh_from_db()
    assert internship.required_total_minutes == 960
    assert internship.final_planning_last_changed_by_id == director.id
    revision = FinalPlanningRevision.objects.get(internship=internship)
    assert revision.revision_number == 1
    assert revision.reason == "Ajuste acordado com a empresa."
    assert revision.previous_values["required_total_minutes"] == 900
    assert revision.new_values["required_total_minutes"] == 960
    assert response.data["final_planning_revisions"][0]["changed_fields"]


@pytest.mark.django_db
def test_finalize_schedule_requires_authorized_school_profile():
    school_year = _mk_school_year()
    course = _mk_course()
    company_user, company = _mk_company(course=course, school_year=school_year, slug="locked-company")
    internship = _mk_internship(company=company, course=course, school_year=school_year)
    client = APIClient()
    client.force_authenticate(user=company_user)

    response = client.post(
        f"/api/internships/{internship.id}/finalize_schedule/",
        _final_planning_payload(),
        format="json",
    )

    assert response.status_code == status.HTTP_403_FORBIDDEN


@pytest.mark.django_db
def test_existing_locked_final_planning_is_treated_as_approved_for_compatibility():
    school_year = _mk_school_year()
    course = _mk_course()
    _, company = _mk_company(course=course, school_year=school_year, slug="locked-legacy")
    director = _mk_director(course=course, school_year=school_year, slug="locked-legacy")
    start = timezone.localdate() + timedelta(days=7)
    internship = _mk_internship(company=company, course=course, school_year=school_year)
    internship.final_start_date = start
    internship.final_end_date = start + timedelta(days=10)
    internship.final_weekdays = ["mon", "tue"]
    internship.final_time_start = "09:00"
    internship.final_time_end = "17:00"
    internship.final_break_minutes = 60
    internship.final_total_minutes = 420
    internship.required_total_minutes = 840
    internship.final_planning_locked = True
    internship.save()
    replace_internship_schedule_days(
        internship,
        InternshipScheduleDay.PHASE_FINAL,
        [
            {"weekday": "mon", "expected_hours": 7, "is_active": True},
            {"weekday": "tue", "expected_hours": 7, "is_active": True},
        ],
    )
    client = APIClient()
    client.force_authenticate(user=director)

    changed = _final_planning_payload(start=start, required_total_minutes=900)
    response = client.post(
        f"/api/internships/{internship.id}/finalize_schedule/",
        changed,
        format="json",
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert FinalPlanningRevision.objects.filter(internship=internship).count() == 0


@pytest.mark.django_db
def test_finalization_with_legacy_weekdays_normalizes_without_creating_child_rows():
    school_year = _mk_school_year()
    course = _mk_course()
    _, company = _mk_company(course=course, school_year=school_year, slug="legacy-final")
    director = _mk_director(course=course, school_year=school_year, slug="legacy-final")
    internship = _mk_internship(company=company, course=course, school_year=school_year)
    future_start = timezone.localdate() + timedelta(days=7)
    future_end = future_start + timedelta(days=117)

    client = APIClient()
    client.force_authenticate(user=director)
    response = client.post(
        f"/api/internships/{internship.id}/finalize_schedule/",
        {
            "planned_start_date": future_start.isoformat(),
            "required_total_minutes": 840,
            "final_start_date": future_start.isoformat(),
            "final_end_date": future_end.isoformat(),
            "final_weekdays": ["fri", "mon"],
            "final_time_start": "09:00",
            "final_time_end": "17:00",
            "final_break_minutes": 60,
            "final_total_minutes": 420,
        },
        format="json",
    )

    assert response.status_code == status.HTTP_200_OK
    internship.refresh_from_db()
    assert internship.final_weekdays == ["mon", "fri"]
    assert internship.schedule_days.filter(phase=InternshipScheduleDay.PHASE_FINAL).count() == 0
    assert [item["weekday"] for item in response.data["final_days"]] == ["mon", "fri"]


@pytest.mark.django_db
def test_finalize_schedule_derives_final_dates_from_planning_parameters():
    school_year = _mk_school_year()
    course = _mk_course()
    _, company = _mk_company(course=course, school_year=school_year, slug="derived-final-dates")
    director = _mk_director(course=course, school_year=school_year, slug="derived-final-dates")
    internship = _mk_internship(company=company, course=course, school_year=school_year)
    base_date = timezone.localdate() + timedelta(days=7)
    future_start = base_date + timedelta(days=(0 - base_date.weekday()) % 7)
    expected_end = future_start + timedelta(days=3)

    client = APIClient()
    client.force_authenticate(user=director)
    response = client.post(
        f"/api/internships/{internship.id}/finalize_schedule/",
        {
            "planned_start_date": future_start.isoformat(),
            "required_total_minutes": 900,
            "final_time_start": "09:00",
            "final_time_end": "18:00",
            "final_break_minutes": 60,
            "final_days": [
                {"weekday": "thu", "expected_hours": 8, "is_active": True},
                {"weekday": "mon", "expected_hours": 8, "is_active": True},
            ],
        },
        format="json",
    )

    assert response.status_code == status.HTTP_200_OK
    internship.refresh_from_db()
    assert internship.final_start_date == future_start
    assert internship.final_end_date == expected_end
    assert internship.final_total_minutes == 480
    assert response.data["final_start_date"] == future_start.isoformat()
    assert response.data["final_end_date"] == expected_end.isoformat()


@pytest.mark.django_db
def test_finalize_schedule_rejects_break_that_consumes_full_day_window():
    school_year = _mk_school_year()
    course = _mk_course()
    _, company = _mk_company(course=course, school_year=school_year, slug="invalid-break")
    director = _mk_director(course=course, school_year=school_year, slug="invalid-break")
    internship = _mk_internship(company=company, course=course, school_year=school_year)
    future_start = timezone.localdate() + timedelta(days=7)

    client = APIClient()
    client.force_authenticate(user=director)
    response = client.post(
        f"/api/internships/{internship.id}/finalize_schedule/",
        {
            "planned_start_date": future_start.isoformat(),
            "required_total_minutes": 420,
            "final_time_start": "09:00",
            "final_time_end": "17:00",
            "final_break_minutes": 480,
            "final_weekdays": ["mon"],
        },
        format="json",
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    all_errors = response.data["error"]["fields"]
    assert any(
        "A pausa deve ser inferior ao período diário de trabalho." in item
        for value in all_errors.values()
        for item in (value if isinstance(value, list) else [value])
    )


@pytest.mark.django_db
def test_finalize_schedule_rejects_past_planned_start_date():
    school_year = _mk_school_year()
    course = _mk_course()
    _, company = _mk_company(course=course, school_year=school_year, slug="past-planned-start")
    director = _mk_director(course=course, school_year=school_year, slug="past-planned-start")
    internship = _mk_internship(company=company, course=course, school_year=school_year)
    past_date = (timezone.localdate() - timedelta(days=1)).isoformat()

    client = APIClient()
    client.force_authenticate(user=director)
    response = client.post(
        f"/api/internships/{internship.id}/finalize_schedule/",
        {
            "planned_start_date": past_date,
            "required_total_minutes": 420,
            "final_time_start": "09:00",
            "final_time_end": "17:00",
            "final_break_minutes": 60,
            "final_weekdays": ["mon", "wed"],
        },
        format="json",
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert response.data["error"]["fields"]["planned_start_date"] == [
        "A data de início planeada não pode ser anterior à data atual."
    ]


@pytest.mark.django_db
def test_company_can_submit_proposal_after_saving_suggested_planning():
    school_year = _mk_school_year()
    course = _mk_course()
    company_user, company = _mk_company(course=course, school_year=school_year, slug="submit-proposal")
    internship = _mk_internship(company=company, course=course, school_year=school_year)
    internship.status = Internship.STATUS_DRAFT
    internship.suggested_time_start = "09:00"
    internship.suggested_time_end = "17:00"
    internship.suggested_break_minutes = 60
    internship.suggested_total_minutes = 420
    internship.suggested_weekdays = ["mon", "wed", "fri"]
    internship.save()

    client = APIClient()
    client.force_authenticate(user=company_user)
    response = client.post(f"/api/internships/{internship.id}/submit/", format="json")

    assert response.status_code == status.HTTP_200_OK
    assert response.data["status"] == Internship.STATUS_SUBMITTED


@pytest.mark.django_db
def test_finalize_schedule_requires_complete_final_planning():
    school_year = _mk_school_year()
    course = _mk_course()
    _, company = _mk_company(course=course, school_year=school_year, slug="incomplete-final")
    director = _mk_director(course=course, school_year=school_year, slug="incomplete-final")
    internship = _mk_internship(company=company, course=course, school_year=school_year)

    client = APIClient()
    client.force_authenticate(user=director)
    response = client.post(
        f"/api/internships/{internship.id}/finalize_schedule/",
        {
            "final_start_date": "2025-10-06",
            "final_end_date": "2026-01-31",
            "final_days": [
                {"weekday": "mon", "expected_hours": 7, "is_active": True},
            ],
        },
        format="json",
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert response.data["error"]["detail"] == "Falta fechar o planeamento final antes de iniciar a fase operacional do diário."
    assert "final_planning" in response.data["error"]["fields"]


@pytest.mark.django_db
def test_serializer_exposes_planning_readiness_states_for_pending_validated_and_ready():
    school_year = _mk_school_year()
    course = _mk_course()
    _, company = _mk_company(course=course, school_year=school_year, slug="readiness")
    director = _mk_director(course=course, school_year=school_year, slug="readiness")
    _student, enrollment = _mk_student(course=course, school_year=school_year, slug="readiness")
    internship = _mk_internship(company=company, course=course, school_year=school_year)

    pending_payload = InternshipSerializer(internship).data["planning_readiness"]
    assert pending_payload["status"] == "final_pending"
    assert pending_payload["final_planning_complete"] is False
    assert pending_payload["ready_for_daily_log"] is False

    internship.final_start_date = school_year.starts_on
    internship.final_end_date = school_year.ends_on
    internship.final_time_start = "09:00"
    internship.final_time_end = "16:00"
    internship.final_break_minutes = 0
    internship.final_total_minutes = 420
    internship.required_total_minutes = 720
    internship.save()
    replace_internship_schedule_days(
        internship,
        InternshipScheduleDay.PHASE_FINAL,
        [{"weekday": "mon", "expected_hours": 7, "is_active": True}],
    )

    validated_payload = InternshipSerializer(internship).data["planning_readiness"]
    assert validated_payload["status"] == "validated"
    assert validated_payload["final_planning_complete"] is True
    assert validated_payload["ready_for_daily_log"] is False

    InternshipAssignment.objects.create(
        internship=internship,
        enrollment=enrollment,
        proposed_by=director,
        status=InternshipAssignment.STATUS_ACCEPTED,
    )
    ready_payload = InternshipSerializer(Internship.objects.get(pk=internship.pk)).data["planning_readiness"]
    assert ready_payload["status"] == "ready_for_daily_log"
    assert ready_payload["ready_for_daily_log"] is True
