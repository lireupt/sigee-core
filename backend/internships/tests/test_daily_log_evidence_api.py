from datetime import date, timedelta

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework import status
from rest_framework.test import APIClient

from internships.models import (
    Internship,
    InternshipAssignment,
    InternshipDailyLogEntry,
    InternshipDailyLogEvidence,
    InternshipExpectedDayException,
    InternshipExpectedDayExceptionAttachment,
)
from internships.services.expected_days import generate_expected_days_for_assignment
from internships.utils.schedule import replace_internship_schedule_days
from tests.helpers.director_scope import (
    assign_director_to_course,
    assign_super_director_to_course,
    ensure_class_group,
)
from users.models import (
    CompanyProfile,
    Course,
    OperationalGroup,
    OperationalGroupCourse,
    OperationalGroupMembership,
    SchoolYear,
    StudentEnrollment,
    StudentProfile,
    User,
)


def _link_director_to_course(director, school_year, course, *, supervisor=False, curricular_year=3):
    if supervisor:
        return assign_super_director_to_course(
            director,
            course,
            group_name=f"Grupo {director.username} {course.code}",
        )
    return assign_director_to_course(
        director,
        course,
        school_year=school_year,
        curricular_year=curricular_year,
        class_group_code=f"{curricular_year}A-{course.code}",
        group_name=f"Grupo {director.username} {course.code}",
    )


def _mk_company(email: str, nif: str) -> CompanyProfile:
    user = User.objects.create_user(username=email.split("@")[0], email=email, role="company", password="pass")
    return CompanyProfile.objects.create(
        user=user,
        nif=nif,
        legal_name="ACME",
        company_email=email,
        contact_name="Contact",
        contact_email="contact@example.com",
        status=CompanyProfile.STATUS_APPROVED,
        activation_status=CompanyProfile.ACTIVATION_ACTIVE,
    )


def _mk_entry(*, status_value=InternshipDailyLogEntry.STATUS_DRAFT, suffix="21"):
    school_year = SchoolYear.objects.create(
        code=f"2025/2026-DL-{suffix}",
        starts_on=date(2025, 9, 1),
        ends_on=date(2026, 8, 31),
        status=SchoolYear.STATUS_ACTIVE if not SchoolYear.objects.filter(status=SchoolYear.STATUS_ACTIVE).exists() else SchoolYear.STATUS_CLOSED,
    )
    course = Course.objects.create(name=f"Curso {suffix}", code=f"TDL{suffix}")
    director = User.objects.create_user(
        username=f"dir_evd_{suffix}",
        email=f"dir_evd_{suffix}@escola.example",
        role="director",
        password="pass",
    )
    _link_director_to_course(director, school_year, course)
    student = User.objects.create_user(
        username=f"stud_evd_{suffix}",
        email=f"stud_evd_{suffix}@escola.example",
        role="student",
        password="pass",
    )
    profile = StudentProfile.objects.create(user=student, course=course, curso=course.name)
    cg_code = f"3A-{course.code}"
    cg = ensure_class_group(course, school_year=school_year, curricular_year=3, code=cg_code)
    enrollment = StudentEnrollment.objects.create(
        student_profile=profile,
        school_year=school_year,
        course=course,
        class_group=cg_code,
        class_group_ref=cg,
        curricular_year=3,
        required_total_minutes=600,
    )
    company = _mk_company(f"company_evd_{suffix}@company.com", str(320000000 + int(suffix)))
    internship = Internship.objects.create(
        company=company,
        course=course,
        school_year=school_year,
        title=f"Estágio Evidência {suffix}",
        description="Descrição",
        slots=1,
        location="Cidade Exemplo",
        status=Internship.STATUS_ACTIVE,
        start_date=school_year.starts_on + timedelta(days=10),
        end_date=school_year.starts_on + timedelta(days=40),
        final_start_date=school_year.starts_on + timedelta(days=10),
        final_end_date=school_year.starts_on + timedelta(days=11),
        final_weekdays=["thu", "fri"],
        final_time_start="09:00",
        final_time_end="16:00",
        final_break_minutes=60,
        final_total_minutes=360,
        required_total_minutes=600,
    )
    replace_internship_schedule_days(
        internship,
        "final",
        [
            {"weekday": "thu", "expected_hours": 6, "is_active": True},
            {"weekday": "fri", "expected_hours": 6, "is_active": True},
        ],
    )
    assignment = InternshipAssignment.objects.create(
        internship=internship,
        enrollment=enrollment,
        proposed_by=director,
        status=InternshipAssignment.STATUS_ACCEPTED,
    )
    generate_expected_days_for_assignment(assignment, refresh=True)
    entry = InternshipDailyLogEntry.objects.create(
        daily_log=assignment.daily_log,
        assignment=assignment,
        entry_date=internship.start_date,
        hours=6,
        activities_summary="Atividades do dia",
        observations_by_student="Observações",
        status=status_value,
    )
    return school_year, course, director, student, company, assignment, entry


def _mk_expected_day_exception(*, suffix="31", exception_status=InternshipExpectedDayException.STATUS_PENDING):
    _school_year, _course, _director, student, _company, assignment, entry = _mk_entry(suffix=suffix)
    expected_day = assignment.expected_log_days.exclude(expected_date=entry.entry_date).first()
    exception = InternshipExpectedDayException.objects.create(
        expected_day=expected_day,
        exception_type=InternshipExpectedDayException.TYPE_ABSENCE,
        reason_code=InternshipExpectedDayException.REASON_MEDICAL,
        student_note="Justificação.",
        status=exception_status,
        submitted_by=student,
    )
    return student, assignment, expected_day, exception


def _mk_image_file(name="evidencia.jpg"):
    return SimpleUploadedFile(name, b"\xff\xd8\xff\xe0valid-jpeg", content_type="image/jpeg")


def _mk_document_file(name="relatorio.pdf"):
    return SimpleUploadedFile(name, b"%PDF-1.4 fake pdf", content_type="application/pdf")


@pytest.mark.django_db
def test_student_can_upload_image_to_draft(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    _school_year, _course, _director, student, _company, _assignment, entry = _mk_entry(
        status_value=InternshipDailyLogEntry.STATUS_DRAFT,
        suffix="21",
    )

    client = APIClient()
    client.force_authenticate(student)
    response = client.post(
        f"/api/daily-log-entries/{entry.id}/evidences/",
        {"file": _mk_image_file(), "caption": "Fotografia do posto de trabalho"},
        format="multipart",
    )

    assert response.status_code == status.HTTP_201_CREATED
    assert response.data["file_type"] == InternshipDailyLogEvidence.FILE_TYPE_IMAGE
    assert response.data["caption"] == "Fotografia do posto de trabalho"
    assert response.data["file_url"]
    assert InternshipDailyLogEvidence.objects.filter(entry=entry).count() == 1


@pytest.mark.django_db
def test_student_can_upload_document_to_needs_changes(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    _school_year, _course, _director, student, _company, _assignment, entry = _mk_entry(
        status_value=InternshipDailyLogEntry.STATUS_NEEDS_CHANGES,
        suffix="22",
    )

    client = APIClient()
    client.force_authenticate(student)
    response = client.post(
        f"/api/daily-log-entries/{entry.id}/evidences/",
        {"file": _mk_document_file("comprovativo.pdf"), "caption": "Documento de apoio"},
        format="multipart",
    )

    assert response.status_code == status.HTTP_201_CREATED
    assert response.data["file_type"] == InternshipDailyLogEvidence.FILE_TYPE_DOCUMENT


@pytest.mark.django_db
def test_student_cannot_upload_to_submitted_or_approved(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    _school_year, _course, _director, student, _company, _assignment, submitted_entry = _mk_entry(
        status_value=InternshipDailyLogEntry.STATUS_SUBMITTED,
        suffix="23",
    )
    _school_year2, _course2, _director2, student2, _company2, _assignment2, approved_entry = _mk_entry(
        status_value=InternshipDailyLogEntry.STATUS_APPROVED,
        suffix="24",
    )

    client = APIClient()
    client.force_authenticate(student)
    submitted_response = client.post(
        f"/api/daily-log-entries/{submitted_entry.id}/evidences/",
        {"file": _mk_image_file()},
        format="multipart",
    )
    assert submitted_response.status_code == status.HTTP_400_BAD_REQUEST

    client.force_authenticate(student2)
    approved_response = client.post(
        f"/api/daily-log-entries/{approved_entry.id}/evidences/",
        {"file": _mk_image_file()},
        format="multipart",
    )
    assert approved_response.status_code == status.HTTP_400_BAD_REQUEST


@pytest.mark.django_db
def test_invalid_file_type_fails(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    _school_year, _course, _director, student, _company, _assignment, entry = _mk_entry(suffix="25")

    client = APIClient()
    client.force_authenticate(student)
    response = client.post(
        f"/api/daily-log-entries/{entry.id}/evidences/",
        {"file": SimpleUploadedFile("video.mp4", b"not-supported", content_type="video/mp4")},
        format="multipart",
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert "file" in response.data.get("error", {}).get("fields", {})


@pytest.mark.django_db
def test_renamed_executable_is_rejected_by_signature(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    _school_year, _course, _director, student, _company, _assignment, entry = _mk_entry(suffix="36")

    client = APIClient()
    client.force_authenticate(student)
    response = client.post(
        f"/api/daily-log-entries/{entry.id}/evidences/",
        {"file": SimpleUploadedFile("evidencia.jpg", b"MZ executable", content_type="image/jpeg")},
        format="multipart",
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert "file" in response.data.get("error", {}).get("fields", {})


@pytest.mark.django_db
def test_wrong_mime_type_is_rejected(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    _school_year, _course, _director, student, _company, _assignment, entry = _mk_entry(suffix="37")

    client = APIClient()
    client.force_authenticate(student)
    response = client.post(
        f"/api/daily-log-entries/{entry.id}/evidences/",
        {"file": SimpleUploadedFile("relatorio.pdf", b"%PDF-1.4\n% valid pdf", content_type="text/plain")},
        format="multipart",
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert "file" in response.data.get("error", {}).get("fields", {})


@pytest.mark.django_db
def test_oversized_file_is_rejected(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    _school_year, _course, _director, student, _company, _assignment, entry = _mk_entry(suffix="38")

    client = APIClient()
    client.force_authenticate(student)
    response = client.post(
        f"/api/daily-log-entries/{entry.id}/evidences/",
        {"file": SimpleUploadedFile("relatorio.pdf", b"%PDF-1.4\n" + (b"x" * (10 * 1024 * 1024)), content_type="application/pdf")},
        format="multipart",
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert "file" in response.data.get("error", {}).get("fields", {})


@pytest.mark.django_db
def test_non_owner_cannot_upload_or_delete(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    _school_year, _course, _director, _student, _company, _assignment, entry = _mk_entry(suffix="26")
    outsider = User.objects.create_user(username="other_student", email="other_student@escola.example", role="student", password="pass")

    evidence = InternshipDailyLogEvidence.objects.create(
        entry=entry,
        file=_mk_image_file("owned.jpg"),
        file_type=InternshipDailyLogEvidence.FILE_TYPE_IMAGE,
        uploaded_by=entry.daily_log.student,
    )

    client = APIClient()
    client.force_authenticate(outsider)

    upload_response = client.post(
        f"/api/daily-log-entries/{entry.id}/evidences/",
        {"file": _mk_image_file("intrusion.jpg")},
        format="multipart",
    )
    assert upload_response.status_code == status.HTTP_404_NOT_FOUND

    delete_response = client.delete(f"/api/daily-log-evidences/{evidence.id}/")
    assert delete_response.status_code == status.HTTP_404_NOT_FOUND


@pytest.mark.django_db
def test_director_can_list_scoped_evidences(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    school_year, _course, director, _student, _company, _assignment, entry = _mk_entry(suffix="27")
    evidence = InternshipDailyLogEvidence.objects.create(
        entry=entry,
        file=_mk_document_file(),
        file_type=InternshipDailyLogEvidence.FILE_TYPE_DOCUMENT,
        uploaded_by=entry.daily_log.student,
        caption="Relatório diário",
    )

    client = APIClient()
    client.force_authenticate(director)
    response = client.get(
        f"/api/daily-log-entries/{entry.id}/evidences/",
        {"school_year": school_year.code},
        HTTP_X_ACTING_CONTEXT="director",
    )

    assert response.status_code == status.HTTP_200_OK
    assert len(response.data) == 1
    assert response.data[0]["id"] == evidence.id


@pytest.mark.django_db
def test_out_of_scope_director_cannot_list_evidences(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    school_year, _course, _director, _student, _company, _assignment, entry = _mk_entry(suffix="28")
    outsider = User.objects.create_user(username="dir_out_evd", email="dir_out_evd@escola.example", role="director", password="pass")
    other_course = Course.objects.create(name="Outro Curso", code="OTH-EVD")
    _link_director_to_course(outsider, school_year, other_course)

    client = APIClient()
    client.force_authenticate(outsider)
    response = client.get(
        f"/api/daily-log-entries/{entry.id}/evidences/",
        HTTP_X_ACTING_CONTEXT="director",
    )

    assert response.status_code == status.HTTP_404_NOT_FOUND


@pytest.mark.django_db
def test_student_can_delete_evidence_while_editable(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    _school_year, _course, _director, student, _company, _assignment, entry = _mk_entry(
        status_value=InternshipDailyLogEntry.STATUS_NEEDS_CHANGES,
        suffix="29",
    )
    evidence = InternshipDailyLogEvidence.objects.create(
        entry=entry,
        file=_mk_image_file(),
        file_type=InternshipDailyLogEvidence.FILE_TYPE_IMAGE,
        uploaded_by=student,
    )

    client = APIClient()
    client.force_authenticate(student)
    response = client.delete(f"/api/daily-log-evidences/{evidence.id}/")

    assert response.status_code == status.HTTP_204_NO_CONTENT
    assert not InternshipDailyLogEvidence.objects.filter(pk=evidence.id).exists()


@pytest.mark.django_db
def test_student_cannot_delete_after_submission(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    _school_year, _course, _director, student, _company, _assignment, entry = _mk_entry(
        status_value=InternshipDailyLogEntry.STATUS_SUBMITTED,
        suffix="30",
    )
    evidence = InternshipDailyLogEvidence.objects.create(
        entry=entry,
        file=_mk_image_file(),
        file_type=InternshipDailyLogEvidence.FILE_TYPE_IMAGE,
        uploaded_by=student,
    )

    client = APIClient()
    client.force_authenticate(student)
    response = client.delete(f"/api/daily-log-evidences/{evidence.id}/")

    assert response.status_code == status.HTTP_400_BAD_REQUEST


@pytest.mark.django_db
def test_student_can_upload_attachment_to_pending_expected_day_exception(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    student, _assignment, expected_day, exception = _mk_expected_day_exception(suffix="31")

    client = APIClient()
    client.force_authenticate(student)
    response = client.post(
        f"/api/student/expected-days/{expected_day.id}/exception/attachments/",
        {"file": _mk_document_file()},
        format="multipart",
    )

    assert response.status_code == status.HTTP_201_CREATED
    assert response.data["file"]
    assert InternshipExpectedDayExceptionAttachment.objects.filter(exception=exception).count() == 1


@pytest.mark.django_db
def test_student_cannot_upload_attachment_when_exception_does_not_exist(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    _school_year, _course, _director, student, _company, assignment, entry = _mk_entry(suffix="32")
    expected_day = assignment.expected_log_days.exclude(expected_date=entry.entry_date).first()

    client = APIClient()
    client.force_authenticate(student)
    response = client.post(
        f"/api/student/expected-days/{expected_day.id}/exception/attachments/",
        {"file": _mk_document_file()},
        format="multipart",
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert response.data["error"]["detail"] == "É necessário existir uma exceção antes de anexar ficheiros."


@pytest.mark.django_db
def test_student_cannot_upload_attachment_to_approved_exception(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    student, _assignment, expected_day, _exception = _mk_expected_day_exception(
        suffix="33",
        exception_status=InternshipExpectedDayException.STATUS_APPROVED,
    )

    client = APIClient()
    client.force_authenticate(student)
    response = client.post(
        f"/api/student/expected-days/{expected_day.id}/exception/attachments/",
        {"file": _mk_document_file()},
        format="multipart",
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert response.data["error"]["detail"] == "A exceção já foi aprovada e não permite novos anexos."


@pytest.mark.django_db
def test_non_owner_cannot_upload_attachment_to_expected_day_exception(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    _student, _assignment, expected_day, _exception = _mk_expected_day_exception(suffix="34")
    outsider = User.objects.create_user(username="other_student_exc", email="other_student_exc@escola.example", role="student", password="pass")

    client = APIClient()
    client.force_authenticate(outsider)
    response = client.post(
        f"/api/student/expected-days/{expected_day.id}/exception/attachments/",
        {"file": _mk_document_file()},
        format="multipart",
    )

    assert response.status_code == status.HTTP_403_FORBIDDEN


@pytest.mark.django_db
def test_invalid_file_type_fails_for_expected_day_exception_attachment(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    student, _assignment, expected_day, _exception = _mk_expected_day_exception(suffix="35")

    client = APIClient()
    client.force_authenticate(student)
    response = client.post(
        f"/api/student/expected-days/{expected_day.id}/exception/attachments/",
        {"file": SimpleUploadedFile("video.mp4", b"not-supported", content_type="video/mp4")},
        format="multipart",
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert "file" in response.data.get("error", {}).get("fields", {})
