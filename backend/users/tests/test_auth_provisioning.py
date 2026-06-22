from datetime import timedelta

import pytest
from django.utils import timezone

from users.models import (
    Course,
    DirectorCourse,
    Invitation,
    InvitationCourse,
    Invite,
    InviteCourse,
    SchoolResponsibility,
    StudentDetails,
    StudentInvitationData,
    StudentProfile,
    User,
)
from users.services.provisioning import (
    assign_director_courses_from_legacy_invitation,
    assign_director_courses_from_v2_invite,
    create_google_user_from_claims,
    ensure_director_identity,
    ensure_invited_student_profile,
    generate_unique_username,
    student_claim_names,
    update_existing_google_user_from_claims,
)


@pytest.fixture(autouse=True)
def escola_school_domain(monkeypatch):
    """Pin school-domain config to escola.example for this module."""
    monkeypatch.setenv("SIGEE_SCHOOL_EMAIL_DOMAIN", "escola.example")
    monkeypatch.setenv("SIGEE_STUDENT_EMAIL_TEMPLATE", "a{process_number}@escola.example")
    monkeypatch.setenv("SIGEE_STUDENT_EMAIL_REGEX", r"^a(?P<process_number>\d+)@escola.example$")
    monkeypatch.setenv("SIGEE_DIRECTOR_EMAIL_REGEX", r"^[a-z]+(?:\.[a-z]+)+@escola.example$")
    monkeypatch.setenv("SIGEE_TECHNICIAN_EMAIL_REGEX", r"^[a-z]+(?:-[a-z]+)+@escola.example$")
    monkeypatch.delenv("AUTH_ALLOWED_EMAIL_DOMAINS", raising=False)


def test_student_claim_names_removes_process_prefix():
    claims = {
        "name": "a12345 Ana Silva",
        "given_name": "a12345 Ana",
        "family_name": "Silva",
    }

    assert student_claim_names(claims, "a12345@escola.example", "12345") == ("Ana", "Silva")


@pytest.mark.django_db
def test_generate_unique_username_preserves_current_suffix_strategy():
    User.objects.create_user(username="person", email="person1@escola.example", role="student")
    User.objects.create_user(username="person1", email="person2@escola.example", role="student")

    assert generate_unique_username("person@escola.example") == "person2"


@pytest.mark.django_db
def test_create_google_user_from_claims_creates_student_with_normalized_claim_name():
    user = create_google_user_from_claims(
        email="a24680@escola.example",
        role="student",
        claims={
            "name": "a24680 Maria Teste",
            "given_name": "a24680 Maria",
            "family_name": "Teste",
            "picture": "https://profiles.example/maria.png",
        },
        process_number="24680",
    )

    assert user.email == "a24680@escola.example"
    assert user.role == "student"
    assert user.first_name == "Maria"
    assert user.last_name == "Teste"
    assert user.picture == "https://profiles.example/maria.png"
    assert not user.has_usable_password()


@pytest.mark.django_db
def test_update_existing_google_user_from_claims_keeps_single_student_profile_and_updates_picture():
    user = User.objects.create_user(
        username="a13579",
        email="a13579@escola.example",
        role="student",
        first_name="a13579",
        last_name="Old Name",
    )
    profile = StudentProfile.objects.create(user=user)

    update_existing_google_user_from_claims(
        user,
        {
            "name": "a13579 New Name",
            "given_name": "a13579 New",
            "family_name": "Name",
            "picture": "https://profiles.example/new.png",
        },
    )

    user.refresh_from_db()
    profile.refresh_from_db()
    assert StudentProfile.objects.filter(user=user).count() == 1
    assert profile.student_number == "13579"
    assert user.get_full_name() == "New Name"
    assert user.picture == "https://profiles.example/new.png"


@pytest.mark.django_db
def test_ensure_invited_student_profile_creates_details_from_legacy_invitation():
    user = User.objects.create_user(username="student", email="a11111@escola.example", role="student")
    invitation = Invitation.objects.create(email=user.email, role="student")
    StudentInvitationData.objects.create(
        invitation=invitation,
        full_name="a11111 Aluno Teste",
        student_number="11111",
        nif="123456789",
    )

    profile = ensure_invited_student_profile(user, process_number="11111", invitation=invitation)

    details = StudentDetails.objects.get(profile=profile)
    assert profile.student_number == "11111"
    assert details.full_name == "Aluno Teste"
    assert details.student_number == "11111"
    assert details.nif == "123456789"


@pytest.mark.django_db
def test_ensure_director_identity_creates_profile_and_active_responsibility():
    user = User.objects.create_user(username="director", email="director@escola.example", role="director")

    profile = ensure_director_identity(user)

    assert profile.user == user
    assert SchoolResponsibility.objects.filter(
        user=user,
        responsibility=SchoolResponsibility.RESPONSIBILITY_DIRECTOR,
        is_active=True,
    ).exists()


@pytest.mark.django_db
def test_assign_director_courses_from_legacy_invitation_is_idempotent():
    user = User.objects.create_user(username="legacy_dir", email="legacy.dir@escola.example", role="director")
    profile = ensure_director_identity(user)
    course = Course.objects.create(name="Informática", code="TIS")
    invitation = Invitation.objects.create(email=user.email, role="director")
    InvitationCourse.objects.create(invitation=invitation, course=course)

    assign_director_courses_from_legacy_invitation(profile, invitation)
    assign_director_courses_from_legacy_invitation(profile, invitation)

    assert DirectorCourse.objects.filter(director=profile, course=course, is_active=True).count() == 1


@pytest.mark.django_db
def test_assign_director_courses_from_v2_invite_is_idempotent():
    user = User.objects.create_user(username="v2_dir", email="v2.dir@escola.example", role="director")
    profile = ensure_director_identity(user)
    course = Course.objects.create(name="Turismo", code="TUR")
    invite = Invite.objects.create(
        email=user.email,
        role="course_director",
        target_role="course_director",
        status=Invite.STATUS_PENDING,
        token_hash=Invite.hash_token("director-token"),
        expires_at=timezone.now() + timedelta(days=7),
    )
    InviteCourse.objects.create(invite=invite, course=course)

    assign_director_courses_from_v2_invite(profile, invite)
    assign_director_courses_from_v2_invite(profile, invite)

    assert DirectorCourse.objects.filter(director=profile, course=course, is_active=True).count() == 1
