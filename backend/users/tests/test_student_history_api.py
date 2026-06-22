from datetime import date

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from internships.models import (
    AssignmentDocument,
    GeneratedAssignmentDocument,
    Internship,
    InternshipAssignment,
    InternshipFinalEvaluation,
)
from users.models import (
    ClassGroup,
    CompanyProfile,
    Course,
    CurricularYear,
    OperationalGroup,
    OperationalGroupCourse,
    OperationalGroupCourseDirectorAssignment,
    OperationalGroupMembership,
    SchoolYear,
    SchoolResponsibility,
    StudentDetails,
    StudentEnrollment,
    StudentEnrollmentTransitionDecision,
    StudentProfile,
    User,
)


def _mk_user(username, email, role, **extra):
    return User.objects.create_user(
        username=username,
        email=email,
        password="pass",
        role=role,
        first_name=extra.pop("first_name", username.title()),
        last_name=extra.pop("last_name", "User"),
        **extra,
    )


@pytest.fixture
def history_data():
    super_director = _mk_user("super_history", "super.history@escola.example", "super_director")
    director = _mk_user("director_history", "director.history@escola.example", "director")
    student = _mk_user("student_history", "student.history@escola.example", "student", first_name="João", last_name="Silva")
    company_user = _mk_user("company_history", "company.history@example.com", "company")
    company = CompanyProfile.objects.create(
        user=company_user,
        nif="500000001",
        legal_name="Empresa Histórica",
        trade_name="Empresa Histórica",
        company_email="company.history@example.com",
    )
    course = Course.objects.create(name="Informática", code="INF")
    previous_year = SchoolYear.objects.create(
        code="2025/2026",
        starts_on=date(2025, 9, 1),
        ends_on=date(2026, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    target_year = SchoolYear.objects.create(
        code="2026/2027",
        starts_on=date(2026, 9, 1),
        ends_on=date(2027, 8, 31),
        status=SchoolYear.STATUS_PLANNED,
    )
    source_class = ClassGroup.objects.create(
        school_year=previous_year,
        course=course,
        curricular_year=2,
        code="11INF-A",
        label="11INF-A",
    )
    target_class = ClassGroup.objects.create(
        school_year=target_year,
        course=course,
        curricular_year=3,
        code="12INF-A",
        label="12INF-A",
    )
    profile = StudentProfile.objects.create(
        user=student,
        course=course,
        curso=course.name,
        student_number="25001",
        class_group=source_class.code,
        school_year=previous_year.code,
    )
    StudentDetails.objects.create(
        profile=profile,
        full_name="João Silva",
        student_number="25001",
        nif="123456789",
        curso=course.name,
    )
    source_enrollment = StudentEnrollment.objects.create(
        student_profile=profile,
        school_year=previous_year,
        course=course,
        curricular_year=2,
        class_group=source_class.code,
        class_group_ref=source_class,
        status=StudentEnrollment.STATUS_COMPLETED,
        completed_at=timezone.now(),
    )
    target_enrollment = StudentEnrollment.objects.create(
        student_profile=profile,
        school_year=target_year,
        course=course,
        curricular_year=3,
        class_group=target_class.code,
        class_group_ref=target_class,
        status=StudentEnrollment.STATUS_ENROLLED,
    )
    internship = Internship.objects.create(
        company=company,
        course=course,
        school_year=previous_year,
        title="Estágio histórico",
        description="Percurso histórico",
        slots=1,
        required_total_minutes=6000,
        status=Internship.STATUS_COMPLETED,
        completed_at=timezone.now(),
    )
    assignment = InternshipAssignment.objects.create(
        internship=internship,
        enrollment=source_enrollment,
        status=InternshipAssignment.STATUS_COMPLETED,
        proposed_by=director,
        responded_at=timezone.now(),
    )
    AssignmentDocument.objects.create(
        assignment=assignment,
        name="Documento histórico",
        file=SimpleUploadedFile("documento.pdf", b"%PDF-1.4\n", content_type="application/pdf"),
        status=AssignmentDocument.Status.UPLOADED,
        uploaded_by=student,
    )
    GeneratedAssignmentDocument.objects.create(
        assignment=assignment,
        document_type=GeneratedAssignmentDocument.DocumentType.FINAL_DAILY_LOG_MAP,
        file=SimpleUploadedFile("mapa.pdf", b"%PDF-1.4\n", content_type="application/pdf"),
        source_status=InternshipAssignment.STATUS_COMPLETED,
        generated_by=super_director,
    )
    InternshipFinalEvaluation.objects.create(
        assignment=assignment,
        status=InternshipFinalEvaluation.STATUS_FINALIZED,
        tutor_name="Tutor",
        attendance_punctuality=18,
        interpersonal_relationship=17,
        integration_company_culture=18,
        initiative=17,
        technical_domain=18,
        rigor_quality=17,
        safety_rules=18,
        technical_competences=17,
        report=18,
        finalized_at=timezone.now(),
    )
    StudentEnrollmentTransitionDecision.objects.create(
        source_enrollment=source_enrollment,
        target_enrollment=target_enrollment,
        source_school_year=previous_year,
        target_school_year=target_year,
        action=StudentEnrollmentTransitionDecision.ACTION_PROGRESS,
        source_class_group=source_class,
        target_class_group=target_class,
        decided_by=super_director,
        note="Transição validada.",
    )
    return {
        "super_director": super_director,
        "director": director,
        "student": student,
        "company": company_user,
        "profile": profile,
        "assignment": assignment,
    }


@pytest.mark.django_db
def test_super_director_student_history_list_searches_by_name_process_email_and_nif(history_data):
    client = APIClient()
    client.force_authenticate(history_data["super_director"])

    for query in ["João", "25001", "student.history@escola.example", "123456789"]:
        response = client.get("/api/super-director/student-history/", {"search": query})

        assert response.status_code == status.HTTP_200_OK
        assert response.data["count"] == 1
        row = response.data["results"][0]
        assert row["id"] == history_data["profile"].id
        assert row["latest_course"] == "Informática"
        assert row["latest_school_year"] == "2026/2027"


@pytest.mark.django_db
def test_super_director_student_history_detail_includes_enrollments_internship_and_transition(history_data):
    client = APIClient()
    client.force_authenticate(history_data["super_director"])

    response = client.get(f"/api/super-director/student-history/{history_data['profile'].id}/")

    assert response.status_code == status.HTTP_200_OK
    assert response.data["student"]["nif"] == "123456789"
    assert len(response.data["enrollments"]) == 2
    source = next(item for item in response.data["enrollments"] if item["school_year"] == "2025/2026")
    assert source["class_group"] == "11INF-A"
    assert source["internship_assignments"][0]["internship"]["title"] == "Estágio histórico"
    assert source["internship_assignments"][0]["company"]["name"] == "Empresa Histórica"
    assert source["internship_assignments"][0]["documents"]["total"] == 1
    assert source["internship_assignments"][0]["final_evaluation"]["available"] is True
    assert source["internship_assignments"][0]["final_daily_log_map"]["available"] is True
    assert source["transition_decisions"][0]["action"] == StudentEnrollmentTransitionDecision.ACTION_PROGRESS


@pytest.mark.django_db
def test_super_director_student_history_pdf_returns_pdf(history_data):
    client = APIClient()
    client.force_authenticate(history_data["super_director"])

    response = client.get(f"/api/super-director/student-history/{history_data['profile'].id}/pdf/")

    assert response.status_code == status.HTTP_200_OK
    assert response["Content-Type"] == "application/pdf"
    assert response.content.startswith(b"%PDF-")


@pytest.mark.django_db
def test_super_director_student_history_pdf_alias_returns_pdf(history_data):
    client = APIClient()
    client.force_authenticate(history_data["super_director"])

    response = client.get(f"/api/super-director/students/{history_data['profile'].id}/academic-history.pdf")

    assert response.status_code == status.HTTP_200_OK
    assert response["Content-Type"] == "application/pdf"


@pytest.mark.django_db
def test_dual_context_super_director_with_director_class_group_scope_can_read_student_history_as_supervisor():
    super_director = _mk_user(
        "dual_history",
        "dual.history@escola.example",
        "super_director",
        preferred_staff_context=SchoolResponsibility.RESPONSIBILITY_DIRECTOR,
    )
    SchoolResponsibility.objects.create(
        user=super_director,
        responsibility=SchoolResponsibility.RESPONSIBILITY_SUPER_DIRECTOR,
        is_active=True,
    )
    SchoolResponsibility.objects.create(
        user=super_director,
        responsibility=SchoolResponsibility.RESPONSIBILITY_DIRECTOR,
        is_active=True,
    )
    course = Course.objects.create(name="Informática", code="INF")
    year = SchoolYear.objects.create(
        code="2025/2026",
        starts_on=date(2025, 9, 1),
        ends_on=date(2026, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    curricular_year, _ = CurricularYear.objects.get_or_create(
        value=3,
        defaults={"label": "3.º ano", "ordering": 3},
    )
    class_group = ClassGroup.objects.create(
        school_year=year,
        course=course,
        curricular_year=3,
        code="12INF-A",
        label="12INF-A",
    )
    group = OperationalGroup.objects.create(name="Informática", is_active=True)
    OperationalGroupMembership.objects.create(
        group=group,
        user=super_director,
        role_in_group=OperationalGroupMembership.ROLE_SUPERVISOR,
    )
    OperationalGroupMembership.objects.create(
        group=group,
        user=super_director,
        role_in_group=OperationalGroupMembership.ROLE_DIRECTOR,
    )
    group_course = OperationalGroupCourse.objects.create(group=group, course=course)
    OperationalGroupCourseDirectorAssignment.objects.create(
        group_course=group_course,
        curricular_year=curricular_year,
        class_group=class_group,
        director=super_director,
    )

    first = _mk_user("hist_first", "hist.first@escola.example", "student", first_name="Ana")
    second = _mk_user("hist_second", "hist.second@escola.example", "student", first_name="Bruno")
    first_profile = StudentProfile.objects.create(user=first, course=course, curso=course.name)
    second_profile = StudentProfile.objects.create(user=second, course=course, curso=course.name)
    StudentEnrollment.objects.create(
        student_profile=first_profile,
        school_year=year,
        course=course,
        curricular_year=3,
        class_group=class_group.code,
        class_group_ref=class_group,
    )
    StudentEnrollment.objects.create(
        student_profile=second_profile,
        school_year=year,
        course=course,
        curricular_year=3,
        class_group="12INF-B",
    )

    client = APIClient()
    client.force_authenticate(super_director)
    list_response = client.get(
        "/api/super-director/student-history/",
        HTTP_X_ACTING_CONTEXT="super_director",
    )
    detail_response = client.get(
        f"/api/super-director/student-history/{first_profile.id}/",
        HTTP_X_ACTING_CONTEXT="super_director",
    )

    assert list_response.status_code == status.HTTP_200_OK
    assert list_response.data["count"] == 2
    assert detail_response.status_code == status.HTTP_200_OK
    assert detail_response.data["student"]["email"] == "hist.first@escola.example"


@pytest.mark.django_db
@pytest.mark.parametrize("role_key", ["director", "student", "company"])
def test_student_history_is_super_director_only(history_data, role_key):
    client = APIClient()
    client.force_authenticate(history_data[role_key])

    response = client.get("/api/super-director/student-history/")

    assert response.status_code == status.HTTP_403_FORBIDDEN


@pytest.mark.django_db
def test_student_history_rejects_unauthenticated(history_data):
    client = APIClient()

    response = client.get("/api/super-director/student-history/")

    assert response.status_code == status.HTTP_401_UNAUTHORIZED
