import pytest

from users.models import CompanyProfile, User
from users.services.profile_completeness import required_fields_for_activation, get_missing_fields


@pytest.mark.django_db
def test_required_fields_for_activation_is_stable():
    required = required_fields_for_activation()
    assert isinstance(required, tuple)
    assert "nif" in required
    assert "legal_name" in required


@pytest.mark.django_db
def test_get_missing_fields_incomplete_profile():
    user = User.objects.create_user(
        username="comp",
        email="comp@example.com",
        role="company",
        password="pass",
    )
    profile = CompanyProfile.objects.create(
        user=user,
        nif="123456789",
        legal_name="Co",
        company_email="comp@example.com",
        contact_name="Contact",
        contact_email="contact@example.com",
        status=CompanyProfile.STATUS_APPROVED,
    )
    missing = get_missing_fields(profile)
    assert isinstance(missing, list)
    assert missing
