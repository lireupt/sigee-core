from datetime import date, timedelta

import pytest
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from internships.models import Internship, InternshipAssignment, InternshipFollowUpRecord
from tests.helpers.director_scope import assign_director_to_course, assign_super_director_to_course, ensure_class_group
from users.models import CompanyProfile, CompanyTutor, Course, SchoolYear, StudentEnrollment, StudentProfile, User


def _mk_user(username, role, *, email=None):
    return User.objects.create_user(
        username=username,
        email=email or f"{username}@example.com",
        role=role,
        password="pass",
    )


def _mk_company(slug, *, uses_tutors=False):
    user = _mk_user(f"company_{slug}", "company", email=f"company_{slug}@company.test")
    return CompanyProfile.objects.create(
        user=user,
        nif=f"{800000000 + User.objects.count():09d}",
        legal_name=f"Empresa {slug}",
        company_email=user.email,
        contact_name="Contact",
        contact_email="contact@company.test",
        status=CompanyProfile.STATUS_APPROVED,
        activation_status=CompanyProfile.ACTIVATION_ACTIVE,
        uses_tutors=uses_tutors,
    )


def _mk_assignment(*, slug, course, school_year, director, curricular_year=3, company=None, tutor_user=None):
    student = _mk_user(f"student_{slug}", "student", email=f"student_{slug}@escola.example")
    profile = StudentProfile.objects.create(user=student, course=course, curso=course.name)
    class_group = ensure_class_group(
        course,
        school_year=school_year,
        curricular_year=curricular_year,
        code=f"{curricular_year}A-{course.code}",
    )
    enrollment = StudentEnrollment.objects.create(
        student_profile=profile,
        school_year=school_year,
        course=course,
        class_group=f"{curricular_year}A-{course.code}",
        class_group_ref=class_group,
        curricular_year=curricular_year,
    )
    company = company or _mk_company(slug)
    internship = Internship.objects.create(
        company=company,
        course=course,
        school_year=school_year,
        title=f"Estágio {slug}",
        description="Desc",
        status=Internship.STATUS_ACTIVE,
        start_date=school_year.starts_on + timedelta(days=1),
        end_date=school_year.starts_on + timedelta(days=30),
        slots=1,
    )
    return InternshipAssignment.objects.create(
        internship=internship,
        enrollment=enrollment,
        proposed_by=director,
        company_tutor=tutor_user,
        status=InternshipAssignment.STATUS_PROPOSED,
    )


def _payload(**overrides):
    data = {
        "contact_date": timezone.now().isoformat(),
        "contact_type": InternshipFollowUpRecord.CONTACT_PHONE,
        "participants": InternshipFollowUpRecord.PARTICIPANTS_STUDENT,
        "summary": "Contacto de acompanhamento",
        "visibility": InternshipFollowUpRecord.VISIBILITY_INTERNAL_SCHOOL,
    }
    data.update(overrides)
    return data


@pytest.fixture
def follow_up_context():
    school_year = SchoolYear.objects.create(
        code="2044/2045",
        starts_on=date(2044, 9, 1),
        ends_on=date(2045, 8, 31),
        status=SchoolYear.STATUS_ACTIVE,
    )
    course = Course.objects.create(name="Informática", code="INF44")
    director = _mk_user("dir_follow", "director", email="dir_follow@escola.example")
    assign_director_to_course(
        director,
        course,
        school_year=school_year,
        curricular_year=3,
        class_group_code=f"3A-{course.code}",
    )
    assignment = _mk_assignment(slug="follow", course=course, school_year=school_year, director=director)
    return {
        "school_year": school_year,
        "course": course,
        "director": director,
        "assignment": assignment,
        "student": assignment.enrollment.student_profile.user,
        "company": assignment.internship.company,
    }


@pytest.mark.django_db
def test_director_creates_follow_up_record_for_in_scope_assignment(follow_up_context):
    client = APIClient()
    client.force_authenticate(follow_up_context["director"])

    resp = client.post(
        f"/api/assignments/{follow_up_context['assignment'].id}/follow-up-records/",
        _payload(),
        format="json",
    )

    assert resp.status_code == status.HTTP_201_CREATED
    assert str(resp.data["assignment"]) == str(follow_up_context["assignment"].id)
    assert resp.data["created_by"] == follow_up_context["director"].id
    assert resp.data["visibility"] == InternshipFollowUpRecord.VISIBILITY_INTERNAL_SCHOOL


@pytest.mark.django_db
def test_director_cannot_create_follow_up_record_outside_scope(follow_up_context):
    other_course = Course.objects.create(name="Turismo", code="TUR44")
    other_director = _mk_user("dir_follow_other", "director", email="dir_follow_other@escola.example")
    assign_director_to_course(
        other_director,
        other_course,
        school_year=follow_up_context["school_year"],
        curricular_year=3,
        class_group_code=f"3A-{other_course.code}",
    )
    other_assignment = _mk_assignment(
        slug="follow_other",
        course=other_course,
        school_year=follow_up_context["school_year"],
        director=other_director,
    )

    client = APIClient()
    client.force_authenticate(follow_up_context["director"])
    resp = client.post(f"/api/assignments/{other_assignment.id}/follow-up-records/", _payload(), format="json")

    assert resp.status_code == status.HTTP_404_NOT_FOUND


@pytest.mark.django_db
def test_super_director_lists_records_inside_supervised_scope(follow_up_context):
    supervisor = _mk_user("super_follow", "super_director", email="super_follow@escola.example")
    assign_super_director_to_course(supervisor, follow_up_context["course"], group_name="Grupo follow super")
    record = InternshipFollowUpRecord.objects.create(
        assignment=follow_up_context["assignment"],
        created_by=follow_up_context["director"],
        **_payload(summary="Registo supervisionado"),
    )

    client = APIClient()
    client.force_authenticate(supervisor)
    resp = client.get(
        f"/api/assignments/{follow_up_context['assignment'].id}/follow-up-records/",
        HTTP_X_ACTING_CONTEXT="super_director",
    )

    assert resp.status_code == status.HTTP_200_OK
    assert [item["id"] for item in resp.data] == [str(record.id)]


@pytest.mark.django_db
def test_student_visibility_respects_shared_student(follow_up_context):
    internal = InternshipFollowUpRecord.objects.create(
        assignment=follow_up_context["assignment"],
        created_by=follow_up_context["director"],
        **_payload(summary="Interno"),
    )
    shared = InternshipFollowUpRecord.objects.create(
        assignment=follow_up_context["assignment"],
        created_by=follow_up_context["director"],
        **_payload(
            summary="Partilhado aluno",
            visibility=InternshipFollowUpRecord.VISIBILITY_SHARED_STUDENT,
        ),
    )

    client = APIClient()
    client.force_authenticate(follow_up_context["student"])
    resp = client.get(f"/api/assignments/{follow_up_context['assignment'].id}/follow-up-records/")

    assert resp.status_code == status.HTTP_200_OK
    ids = {item["id"] for item in resp.data}
    assert str(shared.id) in ids
    assert str(internal.id) not in ids
    assert "internal_notes" in resp.data[0]
    assert resp.data[0]["internal_notes"] == ""


@pytest.mark.django_db
def test_company_and_tutor_visibility_respects_shared_company(follow_up_context):
    company = follow_up_context["company"]
    company.uses_tutors = True
    company.save(update_fields=["uses_tutors"])
    tutor_user = _mk_user("tutor_follow", "company_tutor", email="tutor_follow@company.test")
    CompanyTutor.objects.create(user=tutor_user, company=company, is_active=True)
    assignment = follow_up_context["assignment"]
    assignment.company_tutor = tutor_user
    assignment.save(update_fields=["company_tutor"])
    internal = InternshipFollowUpRecord.objects.create(
        assignment=assignment,
        created_by=follow_up_context["director"],
        **_payload(summary="Interno empresa"),
    )
    shared = InternshipFollowUpRecord.objects.create(
        assignment=assignment,
        created_by=follow_up_context["director"],
        **_payload(
            summary="Partilhado empresa",
            internal_notes="Nota interna escola",
            visibility=InternshipFollowUpRecord.VISIBILITY_SHARED_COMPANY,
        ),
    )

    for actor in [company.user, tutor_user]:
        client = APIClient()
        client.force_authenticate(actor)
        resp = client.get(f"/api/assignments/{assignment.id}/follow-up-records/")

        assert resp.status_code == status.HTTP_200_OK
        ids = {item["id"] for item in resp.data}
        assert str(shared.id) in ids
        assert str(internal.id) not in ids
        visible = next(item for item in resp.data if item["id"] == str(shared.id))
        assert visible["internal_notes"] == ""


@pytest.mark.django_db
def test_requires_follow_up_requires_due_date(follow_up_context):
    client = APIClient()
    client.force_authenticate(follow_up_context["director"])

    resp = client.post(
        f"/api/assignments/{follow_up_context['assignment'].id}/follow-up-records/",
        _payload(requires_follow_up=True),
        format="json",
    )

    assert resp.status_code == status.HTTP_400_BAD_REQUEST
    assert "follow_up_due_date" in resp.data["error"]["fields"]


@pytest.mark.django_db
def test_follow_up_records_are_ordered_by_contact_date_desc(follow_up_context):
    older = InternshipFollowUpRecord.objects.create(
        assignment=follow_up_context["assignment"],
        created_by=follow_up_context["director"],
        **_payload(contact_date=(timezone.now() - timedelta(days=3)).isoformat(), summary="Antigo"),
    )
    newer = InternshipFollowUpRecord.objects.create(
        assignment=follow_up_context["assignment"],
        created_by=follow_up_context["director"],
        **_payload(contact_date=timezone.now().isoformat(), summary="Recente"),
    )

    client = APIClient()
    client.force_authenticate(follow_up_context["director"])
    resp = client.get(f"/api/assignments/{follow_up_context['assignment'].id}/follow-up-records/")

    assert resp.status_code == status.HTTP_200_OK
    assert [item["id"] for item in resp.data] == [str(newer.id), str(older.id)]


@pytest.mark.django_db
def test_follow_up_record_creation_does_not_change_assignment_progress_or_status(follow_up_context):
    assignment = follow_up_context["assignment"]
    original_status = assignment.status
    original_approved = assignment.company_completion_confirmed

    client = APIClient()
    client.force_authenticate(follow_up_context["director"])
    resp = client.post(f"/api/assignments/{assignment.id}/follow-up-records/", _payload(), format="json")

    assert resp.status_code == status.HTTP_201_CREATED
    assignment.refresh_from_db()
    assert assignment.status == original_status
    assert assignment.company_completion_confirmed == original_approved


@pytest.mark.django_db
def test_delete_archives_follow_up_record_instead_of_removing_it(follow_up_context):
    record = InternshipFollowUpRecord.objects.create(
        assignment=follow_up_context["assignment"],
        created_by=follow_up_context["director"],
        **_payload(summary="A arquivar"),
    )

    client = APIClient()
    client.force_authenticate(follow_up_context["director"])
    resp = client.delete(
        f"/api/assignment-follow-up-records/{record.id}/",
        {"archive_reason": "Registo duplicado"},
        format="json",
    )

    assert resp.status_code == status.HTTP_204_NO_CONTENT
    record.refresh_from_db()
    assert record.archived_at is not None
    assert record.archived_by == follow_up_context["director"]
    assert record.archive_reason == "Registo duplicado"


@pytest.mark.django_db
def test_archived_record_is_hidden_by_default_and_visible_to_director_with_filter(follow_up_context):
    record = InternshipFollowUpRecord.objects.create(
        assignment=follow_up_context["assignment"],
        created_by=follow_up_context["director"],
        archived_at=timezone.now(),
        archived_by=follow_up_context["director"],
        archive_reason="Sem efeito",
        **_payload(summary="Arquivado"),
    )

    client = APIClient()
    client.force_authenticate(follow_up_context["director"])

    default_resp = client.get(f"/api/assignments/{follow_up_context['assignment'].id}/follow-up-records/")
    archived_resp = client.get(
        f"/api/assignments/{follow_up_context['assignment'].id}/follow-up-records/",
        {"include_archived": "true"},
    )

    assert default_resp.status_code == status.HTTP_200_OK
    assert archived_resp.status_code == status.HTTP_200_OK
    assert str(record.id) not in {item["id"] for item in default_resp.data}
    assert str(record.id) in {item["id"] for item in archived_resp.data}


@pytest.mark.django_db
def test_student_cannot_see_archived_shared_record(follow_up_context):
    record = InternshipFollowUpRecord.objects.create(
        assignment=follow_up_context["assignment"],
        created_by=follow_up_context["director"],
        archived_at=timezone.now(),
        archived_by=follow_up_context["director"],
        visibility=InternshipFollowUpRecord.VISIBILITY_SHARED_STUDENT,
        contact_date=timezone.now(),
        contact_type=InternshipFollowUpRecord.CONTACT_PHONE,
        participants=InternshipFollowUpRecord.PARTICIPANTS_STUDENT,
        summary="Partilhado mas arquivado",
    )

    client = APIClient()
    client.force_authenticate(follow_up_context["student"])
    resp = client.get(
        f"/api/assignments/{follow_up_context['assignment'].id}/follow-up-records/",
        {"include_archived": "true"},
    )

    assert resp.status_code == status.HTTP_200_OK
    assert str(record.id) not in {item["id"] for item in resp.data}
