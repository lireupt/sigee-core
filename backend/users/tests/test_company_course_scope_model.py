from django.db import IntegrityError, transaction
from django.test import TestCase

from users.models import CompanyCourseScope, CompanyProfile, Course, SchoolYear, User


class CompanyCourseScopeModelTests(TestCase):
    def setUp(self):
        self.company_user = User.objects.create_user(
            username="company",
            email="company@example.com",
            password="1234",
            role="company",
        )
        self.company = CompanyProfile.objects.create(
            user=self.company_user,
            nif="509123123",
            nome_empresa="Empresa Teste",
        )
        self.course = Course.objects.create(name="GPSI", code="GPSI")
        self.year_1 = SchoolYear.objects.create(
            code="2025/2026",
            starts_on="2025-09-01",
            ends_on="2026-07-31",
            status=SchoolYear.STATUS_PLANNED,
        )
        self.year_2 = SchoolYear.objects.create(
            code="2026/2027",
            starts_on="2026-09-01",
            ends_on="2027-07-31",
            status=SchoolYear.STATUS_PLANNED,
        )

    def test_unique_per_company_course_school_year(self):
        CompanyCourseScope.objects.create(
            company=self.company,
            course=self.course,
            school_year=self.year_1,
            is_active=True,
        )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                CompanyCourseScope.objects.create(
                    company=self.company,
                    course=self.course,
                    school_year=self.year_1,
                    is_active=False,
                )

    def test_same_company_course_can_exist_in_different_school_years(self):
        CompanyCourseScope.objects.create(
            company=self.company,
            course=self.course,
            school_year=self.year_1,
            is_active=True,
        )
        CompanyCourseScope.objects.create(
            company=self.company,
            course=self.course,
            school_year=self.year_2,
            is_active=False,
        )

        self.assertEqual(
            CompanyCourseScope.objects.filter(company=self.company, course=self.course).count(),
            2,
        )
