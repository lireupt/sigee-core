"""Disponibilidade de vagas de uma proposta de estágio.

Cobre o bug em que uma proposta com vagas livres deixava de aparecer no modal
"Propor estágio" assim que passava a `active` (após a primeira aceitação), bem
como a contagem correta de vagas (total / ocupadas / disponíveis) exposta pelo
serializer e a guarda de criação de novas atribuições enquanto há vagas.
"""

from datetime import date, timedelta

import pytest
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from internships.models import Internship, InternshipAssignment
from tests.helpers.director_scope import assign_director_to_course, ensure_class_group
from users.models import (
    CompanyCourse,
    CompanyCourseScope,
    CompanyProfile,
    CompanySchoolYearActivation,
    Course,
    DirectorProfile,
    SchoolYear,
    StudentEnrollment,
    StudentProfile,
    User,
)


def _mk_school_year(code="2025/2026", status_value=SchoolYear.STATUS_ACTIVE):
    return SchoolYear.objects.create(
        code=code,
        starts_on=date(2025, 9, 1),
        ends_on=date(2026, 8, 31),
        status=status_value,
    )


def _mk_company(course, school_year, slug="base"):
    user = User.objects.create_user(
        username=f"company_{slug}",
        email=f"{slug}@company.com",
        role="company",
        password="pass",
    )
    company = CompanyProfile.objects.create(
        user=user,
        nif=f"{500000000 + User.objects.count():09d}",
        legal_name=f"Empresa {slug}",
        company_email=f"{slug}@company.com",
        contact_name="Contacto",
        contact_email="contacto@example.com",
        status=CompanyProfile.STATUS_APPROVED,
        activation_status=CompanyProfile.ACTIVATION_ACTIVE,
    )
    CompanyCourse.objects.create(company=company, course=course, is_active=True)
    CompanyCourseScope.objects.create(
        company=company, course=course, school_year=school_year, is_active=True
    )
    CompanySchoolYearActivation.objects.get_or_create(
        company=company, school_year=school_year, defaults={"is_active": True}
    )
    return user, company


def _mk_director(course, school_year, slug="base"):
    user = User.objects.create_user(
        username=f"director_{slug}",
        email=f"director_{slug}@escola.example",
        role="director",
        password="pass",
    )
    DirectorProfile.objects.create(user=user)
    assign_director_to_course(
        user,
        course,
        school_year=school_year,
        curricular_year=2,
        class_group_code="2A",
        group_name=f"Grupo {slug}",
    )
    return user


def _mk_internship(company, course, school_year, *, slots=4, status_value=Internship.STATUS_APPROVED, title="Estágio"):
    return Internship.objects.create(
        company=company,
        course=course,
        school_year=school_year,
        title=title,
        description="Descricao",
        slots=slots,
        location="Cidade Exemplo",
        status=status_value,
        start_date=timezone.localdate(),
        end_date=timezone.localdate() + timedelta(days=30),
    )


def _mk_student_enrollment(course, school_year, slug, *, class_group_code="2A"):
    user = User.objects.create_user(
        username=f"student_{slug}",
        email=f"student_{slug}@escola.example",
        role="student",
        password="pass",
        first_name="Aluno",
        last_name=slug.upper(),
    )
    profile = StudentProfile.objects.create(user=user, course=course, curso=course.name)
    cg = ensure_class_group(
        course, school_year=school_year, curricular_year=2, code=class_group_code
    )
    enrollment = StudentEnrollment.objects.create(
        student_profile=profile,
        school_year=school_year,
        course=course,
        class_group=class_group_code,
        class_group_ref=cg,
        curricular_year=2,
        required_total_minutes=720,
    )
    return user, enrollment


def _assign(internship, enrollment, *, status_value=InternshipAssignment.STATUS_ACCEPTED, proposed_by=None):
    return InternshipAssignment.objects.create(
        internship=internship,
        enrollment=enrollment,
        proposed_by=proposed_by,
        status=status_value,
    )


def _rows(payload):
    if isinstance(payload, dict):
        return payload.get("results", [])
    return payload


def _find(rows, internship):
    return next((item for item in rows if str(item["id"]) == str(internship.id)), None)


# --------------------------------------------------------------------------- #
# Serializer / contagem de vagas
# --------------------------------------------------------------------------- #


@pytest.mark.django_db
def test_serializer_exposes_total_occupied_and_available_slots():
    year = _mk_school_year()
    course = Course.objects.create(name="Informática", code="INF")
    _, company = _mk_company(course, year, "vagas")
    director = _mk_director(course, year, "vagas")
    internship = _mk_internship(company, course, year, slots=4)

    _, e1 = _mk_student_enrollment(course, year, "a")
    _, e2 = _mk_student_enrollment(course, year, "b")
    _assign(internship, e1, status_value=InternshipAssignment.STATUS_ACCEPTED)
    _assign(internship, e2, status_value=InternshipAssignment.STATUS_PROPOSED)

    client = APIClient()
    client.force_authenticate(user=director)
    resp = client.get(f"/api/internships/{internship.id}/")

    assert resp.status_code == status.HTTP_200_OK
    assert resp.data["total_vagas"] == 4
    assert resp.data["vagas_ocupadas"] == 2
    assert resp.data["vagas_disponiveis"] == 2


@pytest.mark.django_db
def test_declined_and_cancelled_assignments_do_not_consume_slots():
    year = _mk_school_year()
    course = Course.objects.create(name="Informática", code="INF")
    _, company = _mk_company(course, year, "free")
    director = _mk_director(course, year, "free")
    internship = _mk_internship(company, course, year, slots=4)

    _, e1 = _mk_student_enrollment(course, year, "a")
    _, e2 = _mk_student_enrollment(course, year, "b")
    _, e3 = _mk_student_enrollment(course, year, "c")
    _, e4 = _mk_student_enrollment(course, year, "d")
    _assign(internship, e1, status_value=InternshipAssignment.STATUS_ACCEPTED)
    _assign(internship, e2, status_value=InternshipAssignment.STATUS_PROPOSED)
    _assign(internship, e3, status_value=InternshipAssignment.STATUS_DECLINED)
    _assign(internship, e4, status_value=InternshipAssignment.STATUS_CANCELLED)

    client = APIClient()
    client.force_authenticate(user=director)
    resp = client.get(f"/api/internships/{internship.id}/")

    assert resp.data["vagas_ocupadas"] == 2
    assert resp.data["vagas_disponiveis"] == 2


# --------------------------------------------------------------------------- #
# Listagem / filtro available
# --------------------------------------------------------------------------- #


@pytest.mark.django_db
def test_active_offer_with_free_slots_still_listed_as_available():
    year = _mk_school_year()
    course = Course.objects.create(name="Informática", code="INF")
    _, company = _mk_company(course, year, "active")
    director = _mk_director(course, year, "active")
    # Proposta com 4 vagas e 2 atribuições, já passada a `active`.
    internship = _mk_internship(company, course, year, slots=4, status_value=Internship.STATUS_ACTIVE)

    _, e1 = _mk_student_enrollment(course, year, "a")
    _, e2 = _mk_student_enrollment(course, year, "b")
    _assign(internship, e1)
    _assign(internship, e2)

    client = APIClient()
    client.force_authenticate(user=director)
    resp = client.get("/api/internships/", {"available": "1"})

    assert resp.status_code == status.HTTP_200_OK
    row = _find(_rows(resp.data), internship)
    assert row is not None
    assert row["vagas_disponiveis"] == 2


@pytest.mark.django_db
def test_full_offer_excluded_from_available_filter():
    year = _mk_school_year()
    course = Course.objects.create(name="Informática", code="INF")
    _, company = _mk_company(course, year, "full")
    director = _mk_director(course, year, "full")
    internship = _mk_internship(company, course, year, slots=4, status_value=Internship.STATUS_ACTIVE)

    for slug in ("a", "b", "c", "d"):
        _, enrollment = _mk_student_enrollment(course, year, slug)
        _assign(internship, enrollment)

    client = APIClient()
    client.force_authenticate(user=director)
    resp = client.get("/api/internships/", {"available": "1"})

    assert resp.status_code == status.HTTP_200_OK
    assert _find(_rows(resp.data), internship) is None

    # Sem o filtro continua visível, com 0 vagas disponíveis.
    resp_all = client.get("/api/internships/")
    row = _find(_rows(resp_all.data), internship)
    assert row is not None
    assert row["vagas_disponiveis"] == 0


@pytest.mark.django_db
def test_available_filter_excludes_other_course_and_year():
    year = _mk_school_year()
    other_year = _mk_school_year("2024/2025", status_value=SchoolYear.STATUS_CLOSED)
    course = Course.objects.create(name="Informática", code="INF")
    other_course = Course.objects.create(name="Eletrónica", code="ELE")
    _, company = _mk_company(course, year, "mix")
    _, other_company = _mk_company(other_course, year, "mix-other")
    director = _mk_director(course, year, "mix")

    target = _mk_internship(company, course, year, slots=4)
    other_course_offer = _mk_internship(other_company, other_course, year, slots=4, title="Outro curso")
    other_year_offer = _mk_internship(company, course, other_year, slots=4, title="Outro ano")

    client = APIClient()
    client.force_authenticate(user=director)
    resp = client.get("/api/internships/", {"available": "1"})
    ids = {str(item["id"]) for item in _rows(resp.data)}

    assert str(target.id) in ids
    assert str(other_course_offer.id) not in ids
    assert str(other_year_offer.id) not in ids


# --------------------------------------------------------------------------- #
# Criação de atribuição respeita as vagas
# --------------------------------------------------------------------------- #


@pytest.mark.django_db
def test_active_offer_with_free_slots_accepts_new_proposal():
    year = _mk_school_year()
    course = Course.objects.create(name="Informática", code="INF")
    _, company = _mk_company(course, year, "propose")
    director = _mk_director(course, year, "propose")
    internship = _mk_internship(company, course, year, slots=4, status_value=Internship.STATUS_ACTIVE)

    _, e1 = _mk_student_enrollment(course, year, "a")
    _, e2 = _mk_student_enrollment(course, year, "b")
    _assign(internship, e1)
    _assign(internship, e2)

    third_user, _ = _mk_student_enrollment(course, year, "c")

    client = APIClient()
    client.force_authenticate(user=director)
    resp = client.post(
        "/api/assignments/",
        {"internship_id": str(internship.id), "student_id": third_user.id},
        format="json",
        HTTP_X_ACTING_CONTEXT="director",
    )

    assert resp.status_code == status.HTTP_201_CREATED
    assert internship.assignments.filter(
        status__in=InternshipAssignment.SLOT_OCCUPYING_STATUSES
    ).count() == 3


@pytest.mark.django_db
def test_full_offer_rejects_new_proposal():
    year = _mk_school_year()
    course = Course.objects.create(name="Informática", code="INF")
    _, company = _mk_company(course, year, "rejectfull")
    director = _mk_director(course, year, "rejectfull")
    internship = _mk_internship(company, course, year, slots=2, status_value=Internship.STATUS_ACTIVE)

    _, e1 = _mk_student_enrollment(course, year, "a")
    _, e2 = _mk_student_enrollment(course, year, "b")
    _assign(internship, e1)
    _assign(internship, e2)

    third_user, _ = _mk_student_enrollment(course, year, "c")

    client = APIClient()
    client.force_authenticate(user=director)
    resp = client.post(
        "/api/assignments/",
        {"internship_id": str(internship.id), "student_id": third_user.id},
        format="json",
        HTTP_X_ACTING_CONTEXT="director",
    )

    assert resp.status_code == status.HTTP_409_CONFLICT


# --------------------------------------------------------------------------- #
# Desistências / substituições libertam a vaga
# --------------------------------------------------------------------------- #


@pytest.mark.django_db
def test_full_offer_frees_slot_after_cancellation():
    year = _mk_school_year()
    course = Course.objects.create(name="Informática", code="INF")
    _, company = _mk_company(course, year, "freeup")
    director = _mk_director(course, year, "freeup")
    internship = _mk_internship(company, course, year, slots=4, status_value=Internship.STATUS_ACTIVE)

    enrollments = []
    for slug in ("a", "b", "c", "d"):
        _, enrollment = _mk_student_enrollment(course, year, slug)
        enrollments.append(enrollment)
        _assign(internship, enrollment)

    client = APIClient()
    client.force_authenticate(user=director)

    # Cheia: nova proposta é recusada.
    fifth_user, _ = _mk_student_enrollment(course, year, "e")
    full_resp = client.post(
        "/api/assignments/",
        {"internship_id": str(internship.id), "student_id": fifth_user.id},
        format="json",
        HTTP_X_ACTING_CONTEXT="director",
    )
    assert full_resp.status_code == status.HTTP_409_CONFLICT

    # Um aluno desiste/é cancelado → liberta a vaga.
    InternshipAssignment.objects.filter(internship=internship, enrollment=enrollments[0]).update(
        status=InternshipAssignment.STATUS_CANCELLED
    )
    detail = client.get(f"/api/internships/{internship.id}/")
    assert detail.data["vagas_ocupadas"] == 3
    assert detail.data["vagas_disponiveis"] == 1

    # A vaga libertada permite uma nova atribuição.
    freed_resp = client.post(
        "/api/assignments/",
        {"internship_id": str(internship.id), "student_id": fifth_user.id},
        format="json",
        HTTP_X_ACTING_CONTEXT="director",
    )
    assert freed_resp.status_code == status.HTTP_201_CREATED


@pytest.mark.django_db
def test_terminal_states_do_not_consume_slots():
    year = _mk_school_year()
    course = Course.objects.create(name="Informática", code="INF")
    _, company = _mk_company(course, year, "terminal")
    director = _mk_director(course, year, "terminal")
    internship = _mk_internship(company, course, year, slots=5)

    statuses = [
        InternshipAssignment.STATUS_ACCEPTED,
        InternshipAssignment.STATUS_DECLINED,
        InternshipAssignment.STATUS_CANCELLED,
        InternshipAssignment.STATUS_INTERRUPTED,
        InternshipAssignment.STATUS_COMPLETED,
    ]
    for index, status_value in enumerate(statuses):
        _, enrollment = _mk_student_enrollment(course, year, f"s{index}")
        _assign(internship, enrollment, status_value=status_value)

    client = APIClient()
    client.force_authenticate(user=director)
    detail = client.get(f"/api/internships/{internship.id}/")

    # Apenas o aluno aceite continua a ocupar vaga.
    assert detail.data["vagas_ocupadas"] == 1
    assert detail.data["vagas_disponiveis"] == 4


@pytest.mark.django_db
def test_interruption_requested_still_consumes_slot():
    year = _mk_school_year()
    course = Course.objects.create(name="Informática", code="INF")
    _, company = _mk_company(course, year, "interrupt")
    director = _mk_director(course, year, "interrupt")
    internship = _mk_internship(company, course, year, slots=4)

    _, e1 = _mk_student_enrollment(course, year, "a")
    _, e2 = _mk_student_enrollment(course, year, "b")
    _, e3 = _mk_student_enrollment(course, year, "c")
    _assign(internship, e1, status_value=InternshipAssignment.STATUS_ACCEPTED)
    _assign(internship, e2, status_value=InternshipAssignment.STATUS_ACCEPTED)
    # Pedido de interrupção ainda não decidido: o aluno continua colocado.
    _assign(internship, e3, status_value=InternshipAssignment.STATUS_INTERRUPTION_REQUESTED)

    client = APIClient()
    client.force_authenticate(user=director)
    detail = client.get(f"/api/internships/{internship.id}/")

    assert detail.data["vagas_ocupadas"] == 3
    assert detail.data["vagas_disponiveis"] == 1


@pytest.mark.django_db
def test_historical_assignments_do_not_block_capacity():
    year = _mk_school_year()
    course = Course.objects.create(name="Informática", code="INF")
    _, company = _mk_company(course, year, "history")
    director = _mk_director(course, year, "history")
    internship = _mk_internship(company, course, year, slots=2, status_value=Internship.STATUS_ACTIVE)

    # Histórico: 3 colocações antigas já terminadas/canceladas.
    for slug, status_value in (
        ("h1", InternshipAssignment.STATUS_COMPLETED),
        ("h2", InternshipAssignment.STATUS_CANCELLED),
        ("h3", InternshipAssignment.STATUS_DECLINED),
    ):
        _, enrollment = _mk_student_enrollment(course, year, slug)
        _assign(internship, enrollment, status_value=status_value)

    client = APIClient()
    client.force_authenticate(user=director)

    # Capacidade total disponível apesar do histórico.
    detail = client.get(f"/api/internships/{internship.id}/")
    assert detail.data["vagas_ocupadas"] == 0
    assert detail.data["vagas_disponiveis"] == 2

    # O histórico continua visível via listagem de atribuições.
    assert internship.assignments.count() == 3

    # E não bloqueia novas atribuições.
    new_user, _ = _mk_student_enrollment(course, year, "novo")
    resp = client.post(
        "/api/assignments/",
        {"internship_id": str(internship.id), "student_id": new_user.id},
        format="json",
        HTTP_X_ACTING_CONTEXT="director",
    )
    assert resp.status_code == status.HTTP_201_CREATED
