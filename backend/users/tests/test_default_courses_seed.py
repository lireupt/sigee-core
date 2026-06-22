import pytest
from django.core.management import call_command
from django.test import override_settings

from users.models import Course
from users.seed_data.default_courses import DEFAULT_COURSES, seed_default_courses


@pytest.mark.django_db
def test_seed_default_courses_idempotent():
    Course.objects.all().delete()
    created = seed_default_courses(force=True)
    assert created == len(DEFAULT_COURSES)
    assert Course.objects.count() == len(DEFAULT_COURSES)

    created_again = seed_default_courses(force=True)
    assert created_again == 0
    assert Course.objects.count() == len(DEFAULT_COURSES)


@pytest.mark.django_db
def test_seed_preserves_custom_courses():
    Course.objects.all().delete()
    Course.objects.create(name="Curso Customizado", active=True)
    seed_default_courses(force=True)
    assert Course.objects.filter(name="Curso Customizado").exists()
    assert Course.objects.count() == len(DEFAULT_COURSES) + 1


@pytest.mark.django_db
@override_settings(SEED_DEFAULT_COURSES=True)
def test_management_command_runs():
    Course.objects.all().delete()
    call_command("seed_default_courses")
    assert Course.objects.count() == len(DEFAULT_COURSES)
