from __future__ import annotations

import uuid

from users.models import (
    DirectorCourse,
    DirectorProfile,
    InvitationCourse,
    InviteCourse,
    SchoolResponsibility,
    StudentDetails,
    StudentProfile,
    User,
)
from users.utils.student_identifiers import extract_process_number, normalize_student_display_name


def generate_unique_username(email: str) -> str:
    base = email.split("@")[0]
    username = base
    counter = 1
    max_len = User._meta.get_field("username").max_length
    while User.objects.filter(username=username).exists():
        username = f"{base}{counter}"
        counter += 1
        if len(username) > max_len:
            base = uuid.uuid4().hex[:max_len]
            username = base
            counter = 1
    return username


def student_claim_names(claims: dict, email: str, process_number: str = "") -> tuple[str, str]:
    raw_name = claims.get("name") or " ".join(
        part for part in [claims.get("given_name", ""), claims.get("family_name", "")] if part
    )
    cleaned = normalize_student_display_name(raw_name, email=email, process_number=process_number)
    if not cleaned:
        return claims.get("given_name", "") or "", claims.get("family_name", "") or ""
    first, _, last = cleaned.partition(" ")
    return first, last


def create_google_user_from_claims(
    *,
    email: str,
    role: str,
    claims: dict,
    process_number: str = "",
) -> User:
    first_name = claims.get("given_name", "")
    last_name = claims.get("family_name", "")
    if role == "student":
        first_name, last_name = student_claim_names(claims, email, process_number)

    return User.objects.create_user(
        username=generate_unique_username(email),
        email=email,
        role=role,
        password=None,
        first_name=first_name,
        last_name=last_name,
        picture=claims.get("picture"),
    )


def update_google_staff_user_from_claims(user: User, *, role: str, claims: dict) -> User:
    if user.role != role:
        user.role = role
    if not user.first_name and claims.get("given_name"):
        user.first_name = claims.get("given_name", "")
        user.last_name = claims.get("family_name", "")
    if claims.get("picture") and user.picture != claims.get("picture"):
        user.picture = claims.get("picture")
    user.save(update_fields=["role", "first_name", "last_name", "picture"])
    return user


def update_existing_google_user_from_claims(user: User, claims: dict) -> User:
    if user.role == "student":
        profile, _ = StudentProfile.objects.get_or_create(user=user)
        process_number = profile.student_number or extract_process_number(user.email)
        if not profile.student_number:
            if process_number:
                profile.student_number = process_number
                profile.save(update_fields=["student_number"])
        first_name, last_name = student_claim_names(claims, user.email, process_number)
        current_name = (user.get_full_name() or "").strip()
        cleaned_current = normalize_student_display_name(
            current_name,
            email=user.email,
            process_number=process_number,
        )
        if (
            (not user.first_name and first_name)
            or (current_name and cleaned_current and cleaned_current != current_name)
        ):
            user.first_name = first_name or cleaned_current.partition(" ")[0]
            user.last_name = last_name or cleaned_current.partition(" ")[2]
            user.save(update_fields=["first_name", "last_name"])
    if user.role != "student" and not user.first_name and claims.get("given_name"):
        user.first_name = claims.get("given_name", "")
        user.last_name = claims.get("family_name", "")
        user.save(update_fields=["first_name", "last_name"])
    if claims.get("picture") and user.picture != claims.get("picture"):
        user.picture = claims.get("picture")
        user.save(update_fields=["picture"])
    return user


def ensure_invited_student_profile(user: User, *, process_number: str, invitation=None) -> StudentProfile:
    profile, _ = StudentProfile.objects.get_or_create(user=user)
    if process_number:
        profile.student_number = process_number
        profile.save(update_fields=["student_number"])
    if invitation and getattr(invitation, "student_invitation_data", None):
        data = invitation.student_invitation_data
        StudentDetails.objects.get_or_create(
            profile=profile,
            defaults={
                "full_name": normalize_student_display_name(
                    data.full_name,
                    email=user.email,
                    process_number=data.student_number or process_number,
                ),
                "student_number": data.student_number,
                "nif": data.nif,
            },
        )
    return profile


def ensure_director_identity(user: User) -> DirectorProfile:
    director_profile, _ = DirectorProfile.objects.get_or_create(user=user)
    responsibility, created = SchoolResponsibility.objects.get_or_create(
        user=user,
        responsibility=SchoolResponsibility.RESPONSIBILITY_DIRECTOR,
        defaults={"is_active": True},
    )
    if not created and not responsibility.is_active:
        responsibility.is_active = True
        responsibility.save(update_fields=["is_active", "updated_at"])
    return director_profile


def ensure_director_profile(user: User, *, role: str) -> DirectorProfile:
    if role == "director":
        return ensure_director_identity(user)
    return DirectorProfile.objects.get_or_create(user=user)[0]


def assign_director_courses_from_v2_invite(director: DirectorProfile, invite) -> None:
    invite_courses = InviteCourse.objects.filter(invite=invite).select_related("course")
    for invite_course in invite_courses:
        DirectorCourse.objects.update_or_create(
            director=director,
            course=invite_course.course,
            defaults={"is_active": True},
        )


def assign_director_courses_from_legacy_invitation(director: DirectorProfile, invitation) -> None:
    invite_courses = InvitationCourse.objects.filter(invitation=invitation).select_related("course")
    for invite_course in invite_courses:
        DirectorCourse.objects.update_or_create(
            director=director,
            course=invite_course.course,
            defaults={"is_active": True},
        )
