from django.test import TestCase
from users.models import User

class UserModelTest(TestCase):
    def test_create_student(self):
        student = User.objects.create_user(username="aluno", password="1234", role="student")
        self.assertEqual(student.username, "aluno")
        self.assertTrue(student.check_password("1234"))
        self.assertEqual(student.role, "student")

    def test_create_director(self):
        director = User.objects.create_user(username="diretor", password="abcd", role="director")
        self.assertEqual(director.role, "director")

    def test_create_company(self):
        company = User.objects.create_user(username="empresa", password="pass", role="company")
        self.assertEqual(company.role, "company")
    
    def test_create_super_director(self):
        sd = User.objects.create_user(username="chef", password="chefpass", role="super_director")
        self.assertEqual(sd.role, "super_director")

    def test_create_superuser(self):
        admin = User.objects.create_superuser(username="admin", password="adminpass")
        self.assertTrue(admin.is_superuser)
        self.assertTrue(admin.is_staff)
