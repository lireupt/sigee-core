from datetime import timedelta
from io import StringIO

import pytest
from django.core.management import call_command
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from internships.models import CandidateApplication, Internship, InternshipAssignment, InternshipDailyLogEntry
from tests.helpers.director_scope import assign_director_to_course, ensure_class_group
from users.models import (
    CompanyCourse,
    CompanyProfile,
    User,
    StudentProfile,
    StudentDetails,
    StudentEnrollment,
    Course,
    DirectorProfile,
    OperationalGroup,
    OperationalGroupCourse,
    OperationalGroupMembership,
    SchoolYear,
    Invite,
)


def _assign_dc(user, course, year, *, class_group_code, curricular_year=2):
    return assign_director_to_course(
        user,
        course,
        school_year=year,
        curricular_year=curricular_year,
        class_group_code=class_group_code,
    )


@pytest.mark.django_db
def test_students_list_contract_and_search():
    year = SchoolYear.objects.create(
        code="2025/2026",
        starts_on="2025-09-01",
        ends_on="2026-08-31",
        status=SchoolYear.STATUS_ACTIVE,
    )
    director = User.objects.create_user(username="dir", email="dir@example.com", role="director", password="pass")
    student = User.objects.create_user(username="stud", email="stud@example.com", role="student", password="pass")
    course = Course.objects.create(name="Engenharia", code="ENG")
    DirectorProfile.objects.create(user=director)
    _assign_dc(director, course, year, class_group_code="T", curricular_year=3)
    profile = StudentProfile.objects.create(user=student, curso="Engenharia", course=course, school_year=year.code)
    StudentDetails.objects.create(
        profile=profile,
        full_name="a12345 Ana Silva",
        student_number="12345",
        nif="999999990",
        curso="Engenharia",
    )
    cg = ensure_class_group(course, school_year=year, curricular_year=3, code="T")
    StudentEnrollment.objects.create(
        student_profile=profile,
        school_year=year,
        course=course,
        class_group="T",
        class_group_ref=cg,
        curricular_year=3,
    )

    client = APIClient()
    client.force_authenticate(user=director)
    resp = client.get("/api/students/?search=Ana")
    assert resp.status_code == status.HTTP_200_OK
    assert isinstance(resp.data, dict)
    assert resp.data["count"] == 1
    assert len(resp.data["results"]) == 1
    payload = resp.data["results"][0]
    assert payload["id"] == student.id
    assert payload["full_name"] == "Ana Silva"
    assert payload["display_name"] == "Ana Silva"
    assert payload["email"] == "stud@example.com"
    assert payload["label"] == "Ana Silva — stud@example.com"
    assert payload["student_number"] == "12345"
    assert payload["course"] == "Engenharia"
    assert payload["class_group"] == "T"
    assert payload["curricular_year"] == 3
    assert payload["status"] == "enrolled"
    assert payload["internship_status"] == "no_internship"
    assert payload["internship_status_label"] == "Sem estágio"

    resp_empty = client.get("/api/students/?search=NoMatch")
    assert resp_empty.status_code == status.HTTP_200_OK
    assert resp_empty.data["results"] == []
    assert resp_empty.data["count"] == 0

    resp_page_size = client.get("/api/students/?page_size=1")
    assert resp_page_size.status_code == status.HTTP_200_OK
    assert resp_page_size.data["count"] == 1
    assert len(resp_page_size.data["results"]) == 1

    resp_invalid = client.get("/api/students/?page=99")
    assert resp_invalid.status_code == status.HTTP_404_NOT_FOUND


@pytest.mark.django_db
def test_students_list_exposes_and_filters_internship_status():
    year = SchoolYear.objects.create(
        code="2025/2026",
        starts_on="2025-09-01",
        ends_on="2026-08-31",
        status=SchoolYear.STATUS_ACTIVE,
    )
    director = User.objects.create_user(username="dir_status", email="dir_status@example.com", role="director", password="pass")
    company_user = User.objects.create_user(username="company_status", email="company_status@example.com", role="company", password="pass")
    course = Course.objects.create(name="Engenharia", code="ENG")
    DirectorProfile.objects.create(user=director)
    _assign_dc(director, course, year, class_group_code="T", curricular_year=3)
    company = CompanyProfile.objects.create(
        user=company_user,
        nif="912345679",
        legal_name="Empresa Status",
        company_email="company_status@example.com",
        contact_name="Contacto",
        contact_email="contacto_status@example.com",
        status=CompanyProfile.STATUS_APPROVED,
        activation_status=CompanyProfile.ACTIVATION_ACTIVE,
    )
    CompanyCourse.objects.create(company=company, course=course, is_active=True)
    cg = ensure_class_group(course, school_year=year, curricular_year=3, code="T")

    def student_with_enrollment(slug):
        student = User.objects.create_user(
            username=f"stud_{slug}",
            email=f"{slug}@example.com",
            role="student",
            password="pass",
        )
        profile = StudentProfile.objects.create(user=student, curso=course.name, course=course, school_year=year.code)
        StudentDetails.objects.create(profile=profile, full_name=f"Aluno {slug}", student_number=slug, curso=course.name)
        enrollment = StudentEnrollment.objects.create(
            student_profile=profile,
            school_year=year,
            course=course,
            class_group="T",
            class_group_ref=cg,
            curricular_year=3,
        )
        return student, enrollment

    no_student, _ = student_with_enrollment("sem")
    pending_student, pending_enrollment = student_with_enrollment("pendente")
    assigned_student, assigned_enrollment = student_with_enrollment("atribuido")
    progress_student, progress_enrollment = student_with_enrollment("curso")
    completed_student, completed_enrollment = student_with_enrollment("concluido")

    pending_internship = Internship.objects.create(
        company=company,
        course=course,
        school_year=year,
        title="Proposta pendente",
        description="Descricao",
        slots=3,
        location="Cidade Exemplo",
        status=Internship.STATUS_APPROVED,
    )
    InternshipAssignment.objects.create(
        internship=pending_internship,
        enrollment=pending_enrollment,
        status=InternshipAssignment.STATUS_PROPOSED,
    )
    CandidateApplication.objects.create(
        student=pending_student,
        internship_offer=pending_internship,
        school_year=year,
        status=CandidateApplication.STATUS_APPLIED,
    )

    assigned_internship = Internship.objects.create(
        company=company,
        course=course,
        school_year=year,
        title="Atribuído",
        description="Descricao",
        slots=3,
        location="Cidade Exemplo",
        status=Internship.STATUS_ACTIVE,
        final_start_date=timezone.localdate() + timedelta(days=7),
    )
    InternshipAssignment.objects.create(
        internship=assigned_internship,
        enrollment=assigned_enrollment,
        status=InternshipAssignment.STATUS_ACCEPTED,
    )

    progress_internship = Internship.objects.create(
        company=company,
        course=course,
        school_year=year,
        title="Em curso",
        description="Descricao",
        slots=3,
        location="Cidade Exemplo",
        status=Internship.STATUS_ACTIVE,
        final_start_date=timezone.localdate() - timedelta(days=1),
    )
    InternshipAssignment.objects.create(
        internship=progress_internship,
        enrollment=progress_enrollment,
        status=InternshipAssignment.STATUS_ACCEPTED,
    )

    completed_internship = Internship.objects.create(
        company=company,
        course=course,
        school_year=year,
        title="Concluído",
        description="Descricao",
        slots=3,
        location="Cidade Exemplo",
        status=Internship.STATUS_COMPLETED,
    )
    InternshipAssignment.objects.create(
        internship=completed_internship,
        enrollment=completed_enrollment,
        status=InternshipAssignment.STATUS_COMPLETED,
    )

    client = APIClient()
    client.force_authenticate(user=director)
    resp = client.get("/api/students/", {"page_size": 10, "school_year": year.code})

    assert resp.status_code == status.HTTP_200_OK
    by_email = {item["email"]: item for item in resp.data["results"]}
    assert by_email[no_student.email]["internship_status"] == "no_internship"
    assert by_email[no_student.email]["internship_status_label"] == "Sem estágio"
    assert by_email[pending_student.email]["internship_status"] == "proposal_pending"
    assert by_email[pending_student.email]["internship_status_label"] == "Proposta pendente"
    assert by_email[assigned_student.email]["internship_status"] == "assigned"
    assert by_email[assigned_student.email]["internship_status_label"] == "Atribuído"
    assert by_email[progress_student.email]["internship_status"] == "in_progress"
    assert by_email[progress_student.email]["internship_status_label"] == "Em curso"
    assert by_email[completed_student.email]["internship_status"] == "completed"
    assert by_email[completed_student.email]["internship_status_label"] == "Concluído"

    filtered = client.get("/api/students/", {"internship_status": "completed", "school_year": year.code})

    assert filtered.status_code == status.HTTP_200_OK
    assert filtered.data["count"] == 1
    assert filtered.data["results"][0]["email"] == completed_student.email


@pytest.mark.django_db
def test_students_detail_returns_clean_display_name():
    year = SchoolYear.objects.create(
        code="2025/2026",
        starts_on="2025-09-01",
        ends_on="2026-08-31",
        status=SchoolYear.STATUS_ACTIVE,
    )
    course = Course.objects.create(name="GPSI", code="GPSI")
    director = User.objects.create_user(username="dir_detail_name", email="dir_detail_name@example.com", role="director", password="pass")
    student = User.objects.create_user(username="stud_detail_name", email="a10555@escola.example", role="student", password="pass")
    profile = StudentProfile.objects.create(user=student, course=course, student_number="10555", curso=course.name, school_year=year.code)
    StudentDetails.objects.create(profile=profile, full_name="a10555 Soraia Rafaela", student_number="10555", curso=course.name)
    assignment = _assign_dc(director, course, year, class_group_code="A", curricular_year=2)
    StudentEnrollment.objects.create(
        student_profile=profile,
        school_year=year,
        course=course,
        class_group="A",
        class_group_ref=assignment.class_group,
        curricular_year=2,
    )

    client = APIClient()
    client.force_authenticate(user=director)
    resp = client.get(f"/api/students/{student.id}/", {"school_year": year.code})

    assert resp.status_code == status.HTTP_200_OK
    assert resp.data["full_name"] == "Soraia Rafaela"
    assert resp.data["display_name"] == "Soraia Rafaela"
    assert resp.data["student_number"] == "10555"


@pytest.mark.django_db
def test_normalize_student_names_dry_run_lists_without_mutating():
    course = Course.objects.create(name="GPSI", code="GPSI")
    student = User.objects.create_user(
        username="stud_command_name",
        email="a10555@escola.example",
        role="student",
        first_name="a10555",
        last_name="Soraia Rafaela",
    )
    profile = StudentProfile.objects.create(user=student, course=course, student_number="10555", curso=course.name)
    details = StudentDetails.objects.create(profile=profile, full_name="10555 Soraia Rafaela", student_number="10555", curso=course.name)
    stdout = StringIO()

    call_command("normalize_student_names", "--dry-run", stdout=stdout)

    output = stdout.getvalue()
    assert "id=" in output
    assert "a10555@escola.example" in output
    assert "a10555 Soraia Rafaela" in output
    assert "10555 Soraia Rafaela" in output
    assert "Soraia Rafaela" in output
    student.refresh_from_db()
    details.refresh_from_db()
    assert student.get_full_name() == "a10555 Soraia Rafaela"
    assert details.full_name == "10555 Soraia Rafaela"


@pytest.mark.django_db
def test_students_list_is_global_for_super_director_regardless_of_supervisor_memberships():
    # Updated contract: ``super_director`` is platform-global. A SuperDC who
    # only supervises course A must still see students from every course.
    year = SchoolYear.objects.create(
        code="2025/2026",
        starts_on="2025-09-01",
        ends_on="2026-08-31",
        status=SchoolYear.STATUS_ACTIVE,
    )
    course_a = Course.objects.create(name="GPSI", code="GPSI")
    course_b = Course.objects.create(name="MEC", code="MEC")
    super_director = User.objects.create_user(
        username="sup_students_scope",
        email="sup_students_scope@escola.example",
        role="super_director",
        password="pass",
    )
    group = OperationalGroup.objects.create(name="Grupo SDC", is_active=True)
    OperationalGroupMembership.objects.create(
        group=group,
        user=super_director,
        role_in_group=OperationalGroupMembership.ROLE_SUPERVISOR,
    )
    OperationalGroupCourse.objects.create(group=group, course=course_a)

    student_a = User.objects.create_user(username="stud_a", email="stud_a@example.com", role="student", password="pass")
    student_b = User.objects.create_user(username="stud_b", email="stud_b@example.com", role="student", password="pass")
    profile_a = StudentProfile.objects.create(user=student_a, course=course_a, curso=course_a.name, school_year=year.code)
    profile_b = StudentProfile.objects.create(user=student_b, course=course_b, curso=course_b.name, school_year=year.code)
    StudentEnrollment.objects.create(student_profile=profile_a, school_year=year, course=course_a, class_group="A", curricular_year=1)
    StudentEnrollment.objects.create(student_profile=profile_b, school_year=year, course=course_b, class_group="B", curricular_year=2)

    client = APIClient()
    client.force_authenticate(user=super_director)
    resp = client.get("/api/students/")

    assert resp.status_code == status.HTTP_200_OK
    emails = {item["email"] for item in resp.data["results"]}
    assert emails == {"stud_a@example.com", "stud_b@example.com"}


@pytest.mark.django_db
def test_dual_role_student_list_respects_selected_acting_context():
    year = SchoolYear.objects.create(
        code="2025/2026",
        starts_on="2025-09-01",
        ends_on="2026-08-31",
        status=SchoolYear.STATUS_ACTIVE,
    )
    course_dc = Course.objects.create(name="GPSI", code="GPSI")
    course_other = Course.objects.create(name="MEC", code="MEC")
    user = User.objects.create_user(
        username="luisa_dual_students",
        email="luisa_dual_students@escola.example",
        role="super_director",
        password="pass",
    )
    DirectorProfile.objects.create(user=user)
    assignment = _assign_dc(user, course_dc, year, class_group_code="A", curricular_year=2)
    class_other_same_course = ensure_class_group(course_dc, school_year=year, curricular_year=2, code="B")
    class_other_course = ensure_class_group(course_other, school_year=year, curricular_year=2, code="A")

    def make_student(slug, course, class_group):
        student = User.objects.create_user(
            username=f"stud_{slug}",
            email=f"stud_{slug}@example.com",
            role="student",
            password="pass",
        )
        profile = StudentProfile.objects.create(user=student, course=course, curso=course.name, school_year=year.code)
        StudentEnrollment.objects.create(
            student_profile=profile,
            school_year=year,
            course=course,
            class_group=class_group.code,
            class_group_ref=class_group,
            curricular_year=class_group.curricular_year,
        )
        return student

    in_scope = make_student("in_scope", course_dc, assignment.class_group)
    out_same_course = make_student("out_same_course", course_dc, class_other_same_course)
    out_other_course = make_student("out_other_course", course_other, class_other_course)

    client = APIClient()
    client.force_authenticate(user=user)

    director_resp = client.get("/api/students/", HTTP_X_ACTING_CONTEXT="director")
    assert director_resp.status_code == status.HTTP_200_OK
    assert {item["email"] for item in director_resp.data["results"]} == {in_scope.email}

    super_resp = client.get("/api/students/", HTTP_X_ACTING_CONTEXT="super_director")
    assert super_resp.status_code == status.HTTP_200_OK
    assert {item["email"] for item in super_resp.data["results"]} == {
        in_scope.email,
        out_same_course.email,
        out_other_course.email,
    }


@pytest.mark.django_db
def test_student_list_without_header_uses_valid_preferred_context_for_dual_role_user():
    year = SchoolYear.objects.create(
        code="2025/2026",
        starts_on="2025-09-01",
        ends_on="2026-08-31",
        status=SchoolYear.STATUS_ACTIVE,
    )
    course_dc = Course.objects.create(name="GPSI", code="GPSI")
    course_other = Course.objects.create(name="MEC", code="MEC")
    user = User.objects.create_user(
        username="luisa_preferred_students",
        email="luisa_preferred_students@escola.example",
        role="super_director",
        preferred_staff_context="director",
        password="pass",
    )
    DirectorProfile.objects.create(user=user)
    assignment = _assign_dc(user, course_dc, year, class_group_code="A", curricular_year=2)
    class_other_course = ensure_class_group(course_other, school_year=year, curricular_year=2, code="A")

    scoped_student = User.objects.create_user(username="scoped_pref", email="scoped_pref@example.com", role="student", password="pass")
    scoped_profile = StudentProfile.objects.create(user=scoped_student, course=course_dc, curso=course_dc.name, school_year=year.code)
    StudentEnrollment.objects.create(
        student_profile=scoped_profile,
        school_year=year,
        course=course_dc,
        class_group=assignment.class_group.code,
        class_group_ref=assignment.class_group,
        curricular_year=2,
    )
    other_student = User.objects.create_user(username="other_pref", email="other_pref@example.com", role="student", password="pass")
    other_profile = StudentProfile.objects.create(user=other_student, course=course_other, curso=course_other.name, school_year=year.code)
    StudentEnrollment.objects.create(
        student_profile=other_profile,
        school_year=year,
        course=course_other,
        class_group=class_other_course.code,
        class_group_ref=class_other_course,
        curricular_year=2,
    )

    client = APIClient()
    client.force_authenticate(user=user)
    resp = client.get("/api/students/")

    assert resp.status_code == status.HTTP_200_OK
    assert {item["email"] for item in resp.data["results"]} == {scoped_student.email}


@pytest.mark.django_db
def test_student_detail_does_not_leak_invites_from_other_scopes():
    year = SchoolYear.objects.create(
        code="2025/2026",
        starts_on="2025-09-01",
        ends_on="2026-08-31",
        status=SchoolYear.STATUS_ACTIVE,
    )
    other_year = SchoolYear.objects.create(
        code="2024/2025",
        starts_on="2024-09-01",
        ends_on="2025-08-31",
        status=SchoolYear.STATUS_CLOSED,
    )
    course_a = Course.objects.create(name="GPSI", code="GPSI")
    course_b = Course.objects.create(name="MEC", code="MEC")
    super_director = User.objects.create_user(
        username="sup_students_detail",
        email="sup_students_detail@escola.example",
        role="super_director",
        password="pass",
    )
    group = OperationalGroup.objects.create(name="Grupo Detail", is_active=True)
    OperationalGroupMembership.objects.create(
        group=group,
        user=super_director,
        role_in_group=OperationalGroupMembership.ROLE_SUPERVISOR,
    )
    OperationalGroupCourse.objects.create(group=group, course=course_a)

    student = User.objects.create_user(username="stud_detail", email="stud_detail@example.com", role="student", password="pass")
    profile = StudentProfile.objects.create(user=student, course=course_a, curso=course_a.name, school_year=year.code)
    StudentEnrollment.objects.create(student_profile=profile, school_year=year, course=course_a, class_group="A", curricular_year=1)
    StudentEnrollment.objects.create(student_profile=profile, school_year=other_year, course=course_b, class_group="B", curricular_year=2)

    Invite.objects.create(
        email=student.email,
        role="student",
        target_role="student",
        status=Invite.STATUS_PENDING,
        token_hash=Invite.hash_token("tok-a"),
        expires_at=timezone.now() + timedelta(days=30),
        scope_course=course_a,
        scope_school_year=year.code,
        meta={"course_id": str(course_a.id), "school_year": year.code},
    )
    Invite.objects.create(
        email=student.email,
        role="student",
        target_role="student",
        status=Invite.STATUS_PENDING,
        token_hash=Invite.hash_token("tok-b"),
        expires_at=timezone.now() + timedelta(days=31),
        scope_course=course_b,
        scope_school_year=other_year.code,
        meta={"course_id": str(course_b.id), "school_year": other_year.code},
    )

    client = APIClient()
    client.force_authenticate(user=super_director)
    resp = client.get(f"/api/students/{student.id}/", {"school_year": year.code})

    assert resp.status_code == status.HTTP_200_OK
    invite_history = resp.data["invite_history"]
    assert len(invite_history) == 1
    assert invite_history[0]["scope_school_year"] == year.code
    assert "id" not in resp.data


@pytest.mark.django_db
def test_director_with_scope_can_update_student_nif():
    year = SchoolYear.objects.create(
        code="2025/2026",
        starts_on="2025-09-01",
        ends_on="2026-08-31",
        status=SchoolYear.STATUS_ACTIVE,
    )
    course = Course.objects.create(name="GPSI", code="GPSI")
    director = User.objects.create_user(username="dir_update", email="dir_update@example.com", role="director", password="pass")
    student = User.objects.create_user(username="stud_update", email="a10555@escola.example", role="student", password="pass")
    profile = StudentProfile.objects.create(user=student, course=course, student_number="10555", curso=course.name, school_year=year.code)
    StudentDetails.objects.create(profile=profile, full_name="a10555 Soraia Rafaela", student_number="10555", nif="", curso=course.name)
    assignment = _assign_dc(director, course, year, class_group_code="A", curricular_year=2)
    StudentEnrollment.objects.create(
        student_profile=profile,
        school_year=year,
        course=course,
        class_group="A",
        class_group_ref=assignment.class_group,
        curricular_year=2,
    )

    client = APIClient()
    client.force_authenticate(user=director)
    resp = client.patch(
        f"/api/students/{student.id}/",
        {"full_name": "Soraia Rafaela", "nif": "291957064"},
        format="json",
    )

    assert resp.status_code == status.HTTP_200_OK
    assert resp.data["full_name"] == "Soraia Rafaela"
    assert resp.data["nif"] == "291957064"
    assert "id" not in resp.data


@pytest.mark.django_db
def test_director_without_scope_cannot_update_student():
    year = SchoolYear.objects.create(
        code="2025/2026",
        starts_on="2025-09-01",
        ends_on="2026-08-31",
        status=SchoolYear.STATUS_ACTIVE,
    )
    course_a = Course.objects.create(name="GPSI", code="GPSI")
    course_b = Course.objects.create(name="MEC", code="MEC")
    director = User.objects.create_user(username="dir_no_scope", email="dir_no_scope@example.com", role="director", password="pass")
    student = User.objects.create_user(username="stud_no_scope", email="a10556@escola.example", role="student", password="pass")
    profile = StudentProfile.objects.create(user=student, course=course_b, student_number="10556", curso=course_b.name, school_year=year.code)
    StudentDetails.objects.create(profile=profile, full_name="Aluno Fora", student_number="10556", nif="", curso=course_b.name)
    _assign_dc(director, course_a, year, class_group_code="A", curricular_year=2)
    StudentEnrollment.objects.create(
        student_profile=profile,
        school_year=year,
        course=course_b,
        class_group="B",
        curricular_year=2,
    )

    client = APIClient()
    client.force_authenticate(user=director)
    resp = client.patch(f"/api/students/{student.id}/", {"nif": "291957064"}, format="json")

    assert resp.status_code == status.HTTP_403_FORBIDDEN


@pytest.mark.django_db
def test_students_list_marks_reassignment_and_exposes_remaining_workload():
    year = SchoolYear.objects.create(
        code="2025/2026",
        starts_on="2025-09-01",
        ends_on="2026-08-31",
        status=SchoolYear.STATUS_ACTIVE,
    )
    director = User.objects.create_user(username="dir_reassign", email="dir_reassign@example.com", role="director", password="pass")
    student = User.objects.create_user(username="stud_reassign", email="stud_reassign@example.com", role="student", password="pass")
    company_user = User.objects.create_user(username="company_reassign", email="company_reassign@example.com", role="company", password="pass")
    course = Course.objects.create(name="Engenharia", code="ENG")
    DirectorProfile.objects.create(user=director)
    _assign_dc(director, course, year, class_group_code="T", curricular_year=3)
    company = CompanyProfile.objects.create(
        user=company_user,
        nif="912345678",
        legal_name="Empresa Reassign",
        company_email="company_reassign@example.com",
        contact_name="Contacto",
        contact_email="contacto_reassign@example.com",
        status=CompanyProfile.STATUS_APPROVED,
        activation_status=CompanyProfile.ACTIVATION_ACTIVE,
    )
    CompanyCourse.objects.create(company=company, course=course, is_active=True)
    profile = StudentProfile.objects.create(user=student, curso="Engenharia", course=course, school_year=year.code)
    StudentDetails.objects.create(
        profile=profile,
        full_name="Ana Reassign",
        student_number="67890",
        nif="999999991",
        curso="Engenharia",
    )
    cg = ensure_class_group(course, school_year=year, curricular_year=3, code="T")
    enrollment = StudentEnrollment.objects.create(
        student_profile=profile,
        school_year=year,
        course=course,
        class_group="T",
        class_group_ref=cg,
        curricular_year=3,
    )
    internship = Internship.objects.create(
        company=company,
        course=course,
        school_year=year,
        title="Estágio Interrompido",
        description="Descricao",
        slots=1,
        location="Cidade Exemplo",
        status=Internship.STATUS_ACTIVE,
        required_total_minutes=600,
        start_date=timezone.localdate() - timedelta(days=10),
        end_date=timezone.localdate() + timedelta(days=10),
    )
    assignment = InternshipAssignment.objects.create(
        internship=internship,
        enrollment=enrollment,
        status=InternshipAssignment.STATUS_ACCEPTED,
    )
    InternshipDailyLogEntry.objects.create(
        daily_log=assignment.daily_log,
        assignment=assignment,
        entry_date=timezone.localdate() - timedelta(days=1),
        hours=4,
        activities_summary="Atividade validada",
        status=InternshipDailyLogEntry.STATUS_APPROVED,
        reviewed_by=director,
    )
    assignment.status = InternshipAssignment.STATUS_INTERRUPTED
    assignment.interruption_reason = "Empresa sem capacidade."
    assignment.interruption_decision_note = "Seguir para recolocação."
    assignment.interruption_decided_at = timezone.now()
    assignment.responded_at = assignment.interruption_decided_at
    assignment.save(update_fields=["status", "interruption_reason", "interruption_decision_note", "interruption_decided_at", "responded_at"])

    client = APIClient()
    client.force_authenticate(user=director)
    resp = client.get("/api/students/", {"has_assignment": "false", "school_year": year.code})

    assert resp.status_code == status.HTTP_200_OK
    assert resp.data["count"] == 1
    payload = resp.data["results"][0]
    assert payload["placement_context"] == "reassignment"
    assert payload["last_interrupted_assignment"]["company_name"] == "Empresa Reassign"
    assert payload["last_interrupted_assignment"]["internship_title"] == "Estágio Interrompido"
    assert payload["last_interrupted_assignment"]["approved_minutes"] == 240
    assert payload["last_interrupted_assignment"]["required_minutes"] == 600
    assert payload["last_interrupted_assignment"]["remaining_minutes"] == 360


@pytest.mark.django_db
def test_student_detail_exposes_canonical_reassignment_context():
    year = SchoolYear.objects.create(
        code="2025/2026",
        starts_on="2025-09-01",
        ends_on="2026-08-31",
        status=SchoolYear.STATUS_ACTIVE,
    )
    director = User.objects.create_user(username="dir_detail_reassign", email="dir_detail_reassign@example.com", role="director", password="pass")
    student = User.objects.create_user(username="stud_detail_reassign", email="stud_detail_reassign@example.com", role="student", password="pass")
    company_user = User.objects.create_user(username="company_detail_reassign", email="company_detail_reassign@example.com", role="company", password="pass")
    course = Course.objects.create(name="Turismo", code="TUR")
    DirectorProfile.objects.create(user=director)
    _assign_dc(director, course, year, class_group_code="A", curricular_year=2)
    company = CompanyProfile.objects.create(
        user=company_user,
        nif="923456789",
        legal_name="Empresa Detail Reassign",
        company_email="company_detail_reassign@example.com",
        contact_name="Contacto",
        contact_email="contacto_detail_reassign@example.com",
        status=CompanyProfile.STATUS_APPROVED,
        activation_status=CompanyProfile.ACTIVATION_ACTIVE,
    )
    CompanyCourse.objects.create(company=company, course=course, is_active=True)
    profile = StudentProfile.objects.create(user=student, curso=course.name, course=course, school_year=year.code)
    cg = ensure_class_group(course, school_year=year, curricular_year=2, code="A")
    enrollment = StudentEnrollment.objects.create(
        student_profile=profile,
        school_year=year,
        course=course,
        class_group="A",
        class_group_ref=cg,
        curricular_year=2,
    )
    internship = Internship.objects.create(
        company=company,
        course=course,
        school_year=year,
        title="Estágio de Continuação",
        description="Descricao",
        slots=1,
        location="Cidade Exemplo",
        status=Internship.STATUS_ACTIVE,
        required_total_minutes=720,
        start_date=timezone.localdate() - timedelta(days=10),
        end_date=timezone.localdate() + timedelta(days=30),
    )
    assignment = InternshipAssignment.objects.create(
        internship=internship,
        enrollment=enrollment,
        status=InternshipAssignment.STATUS_ACCEPTED,
    )
    InternshipDailyLogEntry.objects.create(
        daily_log=assignment.daily_log,
        assignment=assignment,
        entry_date=timezone.localdate() - timedelta(days=2),
        hours=5,
        activities_summary="Atividade validada",
        status=InternshipDailyLogEntry.STATUS_APPROVED,
        reviewed_by=director,
    )
    assignment.status = InternshipAssignment.STATUS_INTERRUPTED
    assignment.interruption_reason = "Interrupção operacional."
    assignment.interruption_decision_note = "Recolocar noutra empresa."
    assignment.interruption_decided_at = timezone.now()
    assignment.responded_at = assignment.interruption_decided_at
    assignment.save(update_fields=["status", "interruption_reason", "interruption_decision_note", "interruption_decided_at", "responded_at"])

    client = APIClient()
    client.force_authenticate(user=director)
    resp = client.get(f"/api/students/{student.id}/", {"school_year": year.code})

    assert resp.status_code == status.HTTP_200_OK
    assert resp.data["placement_context"] == "reassignment"
    assert resp.data["last_interrupted_assignment"]["company_name"] == "Empresa Detail Reassign"
    reassignment = resp.data["reassignment_context"]
    assert reassignment["internship_title"] == "Estágio de Continuação"
    assert reassignment["company_name"] == "Empresa Detail Reassign"
    assert reassignment["interruption_reason"] == "Interrupção operacional."
    assert reassignment["approved_minutes"] == 300
    assert reassignment["required_minutes"] == 720
    assert reassignment["remaining_minutes"] == 420
    assert reassignment["progress_source"] == "daily_log"
