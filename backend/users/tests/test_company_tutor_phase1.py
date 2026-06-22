"""Phase 1 — schema-level tests for company-tutor groundwork.

Covers:
- the ``company_tutor`` role exists on ``User.ROLE_CHOICES``;
- ``CompanyTutor.clean()`` rejects users with the wrong role;
- ``CompanyLocation`` uniqueness per (company, name);
- ``CompanyProfile.uses_tutors`` defaults to False and is editable.
"""

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction

import pytest

from users.models import CompanyLocation, CompanyProfile, CompanyTutor, User


def _make_company(*, suffix: str = "alpha") -> CompanyProfile:
    company_user = User.objects.create_user(
        username=f"company_{suffix}",
        email=f"{suffix}@company.test",
        role="company",
        password="pass",
    )
    return CompanyProfile.objects.create(
        user=company_user,
        nif=f"5{suffix.encode().hex()[:8]:0<8}"[:9],
        legal_name=f"Empresa {suffix}",
    )


@pytest.mark.django_db
def test_company_tutor_role_choice_is_registered():
    role_keys = {key for key, _label in User.ROLE_CHOICES}
    assert "company_tutor" in role_keys


@pytest.mark.django_db
def test_company_profile_uses_tutors_defaults_to_false():
    company = _make_company(suffix="default")
    company.refresh_from_db()
    assert company.uses_tutors is False


@pytest.mark.django_db
def test_company_profile_uses_tutors_can_be_toggled():
    company = _make_company(suffix="toggle")
    company.uses_tutors = True
    company.save(update_fields=["uses_tutors"])
    company.refresh_from_db()
    assert company.uses_tutors is True


@pytest.mark.django_db
def test_company_location_unique_per_company_and_name():
    company = _make_company(suffix="loc1")
    CompanyLocation.objects.create(company=company, name="Localidade Exemplo")

    with pytest.raises(IntegrityError):
        with transaction.atomic():
            CompanyLocation.objects.create(company=company, name="Localidade Exemplo")


@pytest.mark.django_db
def test_company_location_allows_same_name_across_companies():
    company_a = _make_company(suffix="locA")
    company_b = _make_company(suffix="locB")
    CompanyLocation.objects.create(company=company_a, name="Centro")
    # Same name on a different company is fine.
    CompanyLocation.objects.create(company=company_b, name="Centro")
    assert CompanyLocation.objects.filter(name="Centro").count() == 2


@pytest.mark.django_db
def test_company_tutor_rejects_user_with_wrong_role():
    company = _make_company(suffix="tutw")
    wrong_role_user = User.objects.create_user(
        username="wrong_role_tutor",
        email="wrong@company.test",
        role="company",  # NOT company_tutor
        password="pass",
    )
    tutor = CompanyTutor(user=wrong_role_user, company=company)
    with pytest.raises(ValidationError) as exc_info:
        tutor.full_clean()
    assert "user" in exc_info.value.message_dict


@pytest.mark.django_db
def test_company_tutor_accepts_user_with_company_tutor_role():
    company = _make_company(suffix="tutok")
    tutor_user = User.objects.create_user(
        username="tutor_ok",
        email="tutor_ok@company.test",
        role="company_tutor",
        password="pass",
    )
    tutor = CompanyTutor.objects.create(user=tutor_user, company=company)
    tutor.refresh_from_db()
    assert tutor.is_active is True
    assert tutor.company_id == company.id


@pytest.mark.django_db
def test_company_tutor_default_location_must_belong_to_company():
    company_a = _make_company(suffix="cdla")
    company_b = _make_company(suffix="cdlb")
    other_location = CompanyLocation.objects.create(company=company_b, name="Outra")

    tutor_user = User.objects.create_user(
        username="tutor_loc",
        email="tutor_loc@company.test",
        role="company_tutor",
        password="pass",
    )
    tutor = CompanyTutor(
        user=tutor_user,
        company=company_a,
        default_location=other_location,
    )
    with pytest.raises(ValidationError) as exc_info:
        tutor.full_clean()
    assert "default_location" in exc_info.value.message_dict
