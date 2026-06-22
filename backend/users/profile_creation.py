from allauth.socialaccount.signals import social_account_added
from django.dispatch import receiver
from users.models import Invitation, InvitationCourse, StudentProfile, DirectorProfile, DirectorCourse, StudentDetails

@receiver(social_account_added)
def create_profile_automatically(request, sociallogin, **kwargs):
    email = sociallogin.user.email.lower()

    invitation = Invitation.objects.filter(email=email, accepted=True).first()
    if not invitation:
        return

    user = sociallogin.user
    user.role = invitation.role
    user.save()

    if invitation.role == "student" and not hasattr(user, "student_profile"):
        profile = StudentProfile.objects.create(user=user)
        data = getattr(invitation, "student_invitation_data", None)  # atualizado
        if data:
            StudentDetails.objects.create(
                profile=profile,
                full_name=data.full_name,
                student_number=data.student_number,
                nif=data.nif
            )

    elif invitation.role == "director" and not hasattr(user, "director_profile"):
        director = DirectorProfile.objects.create(user=user)
        invite_courses = InvitationCourse.objects.filter(invitation=invitation).select_related("course")
        for invite_course in invite_courses:
            DirectorCourse.objects.update_or_create(
                director=director,
                course=invite_course.course,
                defaults={"is_active": True},
            )

    invitation.delete()
