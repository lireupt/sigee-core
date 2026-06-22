from datetime import timedelta

import pytest
from django.test import TestCase
from rest_framework.exceptions import ValidationError
from rest_framework.test import APIClient, APIRequestFactory

from core.policies.assignment_actors import (
    can_manage_assignment_tutor,
    user_can_operate_assignment,
)
from internships.models import (
    AssignmentOperationalResponsibilityHistory,
    Internship,
    InternshipAssignment,
    InternshipDailyLog,
    InternshipExpectedLogDay,
    InternshipFinalEvaluation,
)
from internships.permissions import assignment_has_operational_tutor
from internships.services.operational_responsibility import (
    assign_tutor,
    deactivate_tutor_fallback,
    remove_tutor,
    sync_assignment_operational_state,
    transfer_tutor,
)
from users.models import (
    CompanyProfile,
    CompanySchoolYearActivation,
    CompanyTutor,
    Course,
    OperationalGroup,
    OperationalGroupCourse,
    OperationalGroupMembership,
    SchoolYear,
    StudentEnrollment,
    StudentProfile,
    User,
)


COMPANY_INTERNSHIPS_BASE = "/api/company/internships"


def _school_year():
    return SchoolYear.objects.create(
        code="2025/2026",
        starts_on="2025-09-01",
        ends_on="2026-08-31",
        status=SchoolYear.STATUS_ACTIVE,
    )


def _course(code="TIS"):
    return Course.objects.create(name=f"Curso {code}", code=code)


def _company(suffix, *, uses_tutors=True, school_year=None):
    user = User.objects.create_user(
        username=f"company_{suffix}",
        email=f"company_{suffix}@test.local",
        role="company",
        password="pass",
    )
    company = CompanyProfile.objects.create(
        user=user,
        nif=f"3{abs(hash(suffix)) % 10**8:08d}"[:9],
        legal_name=f"Empresa {suffix}",
        company_email=f"company_{suffix}@test.local",
        contact_name="Contato",
        contact_email=f"contact_{suffix}@test.local",
        status=CompanyProfile.STATUS_APPROVED,
        activation_status=CompanyProfile.ACTIVATION_ACTIVE,
        uses_tutors=uses_tutors,
    )
    if school_year is not None:
        CompanySchoolYearActivation.objects.create(
            company=company,
            school_year=school_year,
            is_active=True,
        )
    return company


def _tutor(company, suffix, *, is_active=True, role="company_tutor"):
    user = User.objects.create_user(
        username=f"tutor_{suffix}",
        email=f"tutor_{suffix}@test.local",
        role=role,
        password="pass",
    )
    tutor = CompanyTutor.objects.create(user=user, company=company, is_active=is_active)
    return user, tutor


def _assignment(
    company,
    course,
    school_year,
    suffix,
    *,
    status=InternshipAssignment.STATUS_PROPOSED,
):
    student = User.objects.create_user(
        username=f"student_{suffix}",
        email=f"student_{suffix}@test.local",
        role="student",
        password="pass",
    )
    profile = StudentProfile.objects.create(user=student, course=course)
    from tests.helpers.director_scope import ensure_class_group
    cg = ensure_class_group(course, school_year=school_year, curricular_year=2, code="A")
    enrollment = StudentEnrollment.objects.create(
        student_profile=profile,
        school_year=school_year,
        course=course,
        class_group="A",
        class_group_ref=cg,
        curricular_year=2,
    )
    internship = Internship.objects.create(
        company=company,
        course=course,
        school_year=school_year,
        title=f"Estágio {suffix}",
        description="Descrição",
        slots=1,
        location="Unidade",
        status=Internship.STATUS_APPROVED,
        start_date="2025-10-01",
        end_date="2025-10-31",
        required_total_minutes=60,
    )
    return InternshipAssignment.objects.create(
        internship=internship,
        enrollment=enrollment,
        status=status,
    )


def _director_scope(user, course, *, role=OperationalGroupMembership.ROLE_DIRECTOR):
    from tests.helpers.director_scope import (
        assign_director_to_course,
        assign_super_director_to_course,
    )

    if role == OperationalGroupMembership.ROLE_SUPERVISOR:
        assign_super_director_to_course(
            user,
            course,
            group_name=f"Grupo {course.code}",
        )
    else:
        active_year = SchoolYear.objects.filter(status=SchoolYear.STATUS_ACTIVE).order_by("-starts_on").first()
        assign_director_to_course(
            user,
            course,
            school_year=active_year,
            curricular_year=2,
            class_group_code="A",
            group_name=f"Grupo {course.code}",
        )


def _acting_request(user, context):
    request = APIRequestFactory().get("/", HTTP_X_ACTING_CONTEXT=context)
    request.user = user
    return request


@pytest.mark.django_db
def test_assign_tutor_sets_state_and_single_history():
    year = _school_year()
    course = _course("A01")
    company = _company("assign", school_year=year)
    assignment = _assignment(company, course, year, "assign")
    tutor_user, tutor = _tutor(company, "assign")

    updated = assign_tutor(
        assignment,
        tutor=tutor,
        actor=company.user,
        reason="Atribuição inicial",
    )

    assert updated.company_tutor_id == tutor_user.id
    assert updated.assignment_operational_state == InternshipAssignment.OPERATIONAL_ASSIGNED_TO_TUTOR
    history = AssignmentOperationalResponsibilityHistory.objects.get(assignment=assignment)
    assert history.previous_company_tutor_id is None
    assert history.new_company_tutor_id == tutor_user.id


@pytest.mark.django_db
def test_transfer_tutor_preserves_assignment_artifacts():
    year = _school_year()
    course = _course("A02")
    company = _company("transfer", school_year=year)
    assignment = _assignment(
        company,
        course,
        year,
        "transfer",
        status=InternshipAssignment.STATUS_ACCEPTED,
    )
    daily_log = InternshipDailyLog.ensure_for_assignment(assignment)
    expected_day = InternshipExpectedLogDay.objects.create(
        assignment=assignment,
        daily_log=daily_log,
        expected_date="2025-10-02",
        expected_hours="1.00",
        source_weekday="thu",
    )
    assignment.status = InternshipAssignment.STATUS_COMPLETED
    InternshipAssignment.objects.filter(pk=assignment.pk).update(
        status=InternshipAssignment.STATUS_COMPLETED,
    )
    evaluation = InternshipFinalEvaluation.objects.create(
        assignment=assignment,
        tutor_name="Tutor original",
        tutor_phone="910000000",
        attendance_punctuality=10,
        interpersonal_relationship=10,
        integration_company_culture=10,
        initiative=10,
        technical_domain=10,
        rigor_quality=10,
        safety_rules=10,
        technical_competences=10,
        report=10,
    )
    tutor_a_user, tutor_a = _tutor(company, "transfer_a")
    tutor_b_user, tutor_b = _tutor(company, "transfer_b")
    assign_tutor(assignment, tutor=tutor_a, actor=company.user)

    updated = transfer_tutor(
        assignment,
        new_tutor=tutor_b,
        actor=company.user,
        reason="Substituição",
    )

    assert updated.company_tutor_id == tutor_b_user.id
    history = AssignmentOperationalResponsibilityHistory.objects.filter(
        assignment=assignment,
    ).latest("created_at")
    assert history.previous_company_tutor_id == tutor_a_user.id
    assert history.new_company_tutor_id == tutor_b_user.id
    assert InternshipDailyLog.objects.get(pk=daily_log.pk).assignment_id == assignment.id
    assert InternshipExpectedLogDay.objects.get(pk=expected_day.pk).assignment_id == assignment.id
    evaluation.refresh_from_db()
    assert evaluation.tutor_name == "Tutor original"


@pytest.mark.django_db
def test_remove_tutor_sets_needs_reassignment_for_active_assignment():
    year = _school_year()
    course = _course("A03")
    company = _company("remove", school_year=year)
    assignment = _assignment(
        company,
        course,
        year,
        "remove",
        status=InternshipAssignment.STATUS_ACCEPTED,
    )
    tutor_user, tutor = _tutor(company, "remove")
    assign_tutor(assignment, tutor=tutor, actor=company.user)

    updated = remove_tutor(assignment, actor=company.user, reason="Saída temporária")

    assert updated.company_tutor_id is None
    assert updated.assignment_operational_state == InternshipAssignment.OPERATIONAL_NEEDS_REASSIGNMENT
    history = AssignmentOperationalResponsibilityHistory.objects.filter(
        assignment=assignment,
    ).latest("created_at")
    assert history.previous_company_tutor_id == tutor_user.id
    assert history.new_company_tutor_id is None


@pytest.mark.django_db
def test_uses_tutors_false_keeps_company_operational_despite_residual_tutor():
    year = _school_year()
    course = _course("A04")
    company = _company("off", uses_tutors=False, school_year=year)
    assignment = _assignment(
        company,
        course,
        year,
        "off",
        status=InternshipAssignment.STATUS_ACCEPTED,
    )
    tutor_user, _tutor_profile = _tutor(company, "off")
    assignment.company_tutor = tutor_user
    assignment.save(update_fields=["company_tutor"])

    updated = sync_assignment_operational_state(assignment)

    assert (
        updated.assignment_operational_state
        == InternshipAssignment.OPERATIONAL_INSTITUTIONAL_COMPANY
    )
    assert user_can_operate_assignment(company.user, updated) is True
    assert user_can_operate_assignment(tutor_user, updated) is False
    assert assignment_has_operational_tutor(updated) is False


@pytest.mark.django_db
def test_invalid_tutors_are_rejected_and_same_tutor_is_idempotent():
    year = _school_year()
    course = _course("A05")
    company = _company("invalid", school_year=year)
    other = _company("other", school_year=year)
    assignment = _assignment(company, course, year, "invalid")
    _, inactive = _tutor(company, "inactive", is_active=False)
    _, foreign = _tutor(other, "foreign")
    _, valid = _tutor(company, "valid")

    with pytest.raises(ValidationError):
        assign_tutor(assignment, tutor=inactive, actor=company.user)
    with pytest.raises(ValidationError):
        assign_tutor(assignment, tutor=foreign, actor=company.user)

    assign_tutor(assignment, tutor=valid, actor=company.user)
    assign_tutor(assignment, tutor=valid, actor=company.user)

    assert (
        AssignmentOperationalResponsibilityHistory.objects.filter(
            assignment=assignment,
        ).count()
        == 1
    )


@pytest.mark.django_db
def test_transfer_updates_tutor_operational_access():
    year = _school_year()
    course = _course("A06")
    company = _company("access", school_year=year)
    assignment = _assignment(
        company,
        course,
        year,
        "access",
        status=InternshipAssignment.STATUS_ACCEPTED,
    )
    old_user, old_tutor = _tutor(company, "old")
    new_user, new_tutor = _tutor(company, "new")
    assign_tutor(assignment, tutor=old_tutor, actor=company.user)

    updated = transfer_tutor(assignment, new_tutor=new_tutor, actor=company.user)

    assert user_can_operate_assignment(old_user, updated) is False
    assert user_can_operate_assignment(new_user, updated) is True
    assert assignment_has_operational_tutor(updated) is True


@pytest.mark.django_db
def test_can_manage_assignment_tutor_respects_roles_and_scope():
    year = _school_year()
    course = _course("A07")
    other_course = _course("B07")
    company = _company("manage", school_year=year)
    assignment = _assignment(company, course, year, "manage")
    other_assignment = _assignment(company, other_course, year, "outside")
    tutor_user, _ = _tutor(company, "manage")
    director = User.objects.create_user(
        username="director",
        email="director@test.local",
        role="director",
        password="pass",
    )
    super_director = User.objects.create_user(
        username="superdirector",
        email="superdirector@test.local",
        role="super_director",
        password="pass",
    )
    _director_scope(director, course)
    _director_scope(
        super_director,
        course,
        role=OperationalGroupMembership.ROLE_SUPERVISOR,
    )

    assert can_manage_assignment_tutor(company.user, assignment) is True
    assert can_manage_assignment_tutor(tutor_user, assignment) is False
    assert (
        can_manage_assignment_tutor(
            director,
            assignment,
            request=_acting_request(director, "director"),
        )
        is True
    )
    assert (
        can_manage_assignment_tutor(
            director,
            other_assignment,
            request=_acting_request(director, "director"),
        )
        is False
    )
    assert can_manage_assignment_tutor(
        super_director,
        assignment,
        request=_acting_request(super_director, "super_director"),
    ) is True


@pytest.mark.django_db
def test_deactivate_tutor_fallback_removes_active_assignments_uniformly():
    year = _school_year()
    course = _course("A08")
    company = _company("fallback", school_year=year)
    assignment = _assignment(
        company,
        course,
        year,
        "fallback",
        status=InternshipAssignment.STATUS_ACCEPTED,
    )
    tutor_user, tutor = _tutor(company, "fallback")
    assign_tutor(assignment, tutor=tutor, actor=company.user)

    affected = deactivate_tutor_fallback(tutor, actor=company.user)

    assert len(affected) == 1
    tutor.refresh_from_db()
    assert tutor.is_active is False
    assignment.refresh_from_db()
    assert assignment.company_tutor_id is None
    assert assignment.assignment_operational_state == InternshipAssignment.OPERATIONAL_NEEDS_REASSIGNMENT
    assert AssignmentOperationalResponsibilityHistory.objects.filter(
        assignment=assignment,
        previous_company_tutor=tutor_user,
        new_company_tutor__isnull=True,
    ).exists()


@pytest.mark.django_db
def test_company_assign_and_remove_tutor_api_contract_is_preserved():
    year = _school_year()
    course = _course("A09")
    company = _company("api", school_year=year)
    assignment = _assignment(
        company,
        course,
        year,
        "api",
        status=InternshipAssignment.STATUS_ACCEPTED,
    )
    tutor_user, tutor = _tutor(company, "api")
    client = APIClient()
    client.force_authenticate(company.user)

    assign_response = client.post(
        f"{COMPANY_INTERNSHIPS_BASE}/{assignment.id}/assign-tutor/",
        {"company_tutor": tutor.id},
        format="json",
    )
    assert assign_response.status_code == 200, assign_response.content
    assert assign_response.json()["company_tutor_id"] == tutor_user.id

    remove_response = client.post(
        f"{COMPANY_INTERNSHIPS_BASE}/{assignment.id}/remove-tutor/",
        {"reason": "Teste"},
        format="json",
    )
    assert remove_response.status_code == 200, remove_response.content
    body = remove_response.json()
    assert body["company_tutor_id"] is None
    assert (
        body["assignment_operational_state"]
        == InternshipAssignment.OPERATIONAL_NEEDS_REASSIGNMENT
    )


class OperationalResponsibilityServiceTests(TestCase):
    def test_assign_tutor_sets_state_and_single_history(self):
        test_assign_tutor_sets_state_and_single_history()

    def test_transfer_tutor_preserves_assignment_artifacts(self):
        test_transfer_tutor_preserves_assignment_artifacts()

    def test_remove_tutor_sets_needs_reassignment_for_active_assignment(self):
        test_remove_tutor_sets_needs_reassignment_for_active_assignment()

    def test_uses_tutors_false_keeps_company_operational_despite_residual_tutor(self):
        test_uses_tutors_false_keeps_company_operational_despite_residual_tutor()

    def test_invalid_tutors_are_rejected_and_same_tutor_is_idempotent(self):
        test_invalid_tutors_are_rejected_and_same_tutor_is_idempotent()

    def test_transfer_updates_tutor_operational_access(self):
        test_transfer_updates_tutor_operational_access()

    def test_can_manage_assignment_tutor_respects_roles_and_scope(self):
        test_can_manage_assignment_tutor_respects_roles_and_scope()

    def test_deactivate_tutor_fallback_removes_active_assignments_uniformly(self):
        test_deactivate_tutor_fallback_removes_active_assignments_uniformly()

    def test_company_assign_and_remove_tutor_api_contract_is_preserved(self):
        test_company_assign_and_remove_tutor_api_contract_is_preserved()
