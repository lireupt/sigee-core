"""Phase 1 — pure-logic tests for company-tutor policy helpers.

These tests cover the new helpers introduced in ``core.policies.roles`` and
``core.policies.assignment_actors``. They use lightweight objects rather
than database fixtures because the helpers themselves only inspect
attributes on the user/assignment instances.
"""

from types import SimpleNamespace

import pytest

from core.policies import (
    assignment_operational_actor,
    is_company,
    is_company_side,
    is_company_tutor,
    resolve_company_profile_for_user,
    user_can_operate_assignment,
    user_can_read_assignment,
)


class _User(SimpleNamespace):
    """Minimal stand-in for ``users.User`` for pure-logic checks."""

    is_authenticated = True


def _user(role: str, **extra):
    return _User(id=extra.pop("id", 1), role=role, **extra)


def _assignment(*, company_user=None, tutor=None, company_id=10):
    """Build a lightweight assignment stand-in.

    The operational-tutor predicates check that the tutor is active and
    actually belongs to a company with ``uses_tutors=True``, so the fixture
    has to expose those attributes — otherwise the operational actor falls
    back to the company user even when a tutor was passed in.
    """

    company = SimpleNamespace(user=company_user, id=company_id, uses_tutors=True)
    internship = SimpleNamespace(company=company)
    if tutor is not None and not hasattr(tutor, "company_tutor"):
        tutor.company_tutor = SimpleNamespace(is_active=True, company_id=company.id)
    return SimpleNamespace(
        internship=internship,
        company_tutor=tutor,
        company_tutor_id=getattr(tutor, "id", None),
    )


# ----------------------------
# is_company_tutor / is_company_side
# ----------------------------

def test_is_company_tutor_only_matches_tutor_role():
    assert is_company_tutor(_user("company_tutor")) is True
    assert is_company_tutor(_user("company")) is False
    assert is_company_tutor(_user("director")) is False
    assert is_company_tutor(None) is False


def test_is_company_side_matches_company_and_tutor():
    assert is_company_side(_user("company")) is True
    assert is_company_side(_user("company_tutor")) is True
    assert is_company_side(_user("director")) is False
    assert is_company_side(_user("student")) is False
    assert is_company_side(_user("staff_technician")) is False


def test_is_company_remains_strict():
    assert is_company(_user("company")) is True
    assert is_company(_user("company_tutor")) is False


# ----------------------------
# resolve_company_profile_for_user
# ----------------------------

def test_resolve_company_profile_for_company_user():
    profile = SimpleNamespace(id=10)
    user = _user("company", company_profile=profile)
    assert resolve_company_profile_for_user(user) is profile


def test_resolve_company_profile_for_tutor_user():
    profile = SimpleNamespace(id=10)
    tutor_record = SimpleNamespace(company=profile)
    user = _user("company_tutor", company_tutor=tutor_record)
    assert resolve_company_profile_for_user(user) is profile


def test_resolve_company_profile_returns_none_for_other_roles():
    assert resolve_company_profile_for_user(_user("director")) is None
    assert resolve_company_profile_for_user(_user("student")) is None


def test_resolve_company_profile_returns_none_when_missing_relation():
    user = _user("company_tutor", company_tutor=None)
    assert resolve_company_profile_for_user(user) is None


# ----------------------------
# assignment_operational_actor
# ----------------------------

def test_actor_falls_back_to_company_user_without_tutor():
    company_user = _user("company", id=1)
    assignment = _assignment(company_user=company_user, tutor=None)
    assert assignment_operational_actor(assignment) is company_user


def test_actor_returns_tutor_when_set():
    company_user = _user("company", id=1)
    tutor = _user("company_tutor", id=2)
    assignment = _assignment(company_user=company_user, tutor=tutor)
    assert assignment_operational_actor(assignment) is tutor


def test_actor_returns_none_for_missing_assignment():
    assert assignment_operational_actor(None) is None


# ----------------------------
# user_can_read_assignment
# ----------------------------

def test_company_can_read_assignment_of_their_company():
    company_user = _user("company", id=1)
    assignment = _assignment(company_user=company_user, tutor=None)
    assert user_can_read_assignment(company_user, assignment) is True


def test_company_cannot_read_assignment_of_another_company():
    company_user = _user("company", id=1)
    other_user = _user("company", id=99)
    assignment = _assignment(company_user=other_user, tutor=None)
    assert user_can_read_assignment(company_user, assignment) is False


def test_tutor_reads_only_their_own_assignments():
    company_user = _user("company", id=1)
    tutor_a = _user("company_tutor", id=2)
    tutor_b = _user("company_tutor", id=3)
    assignment = _assignment(company_user=company_user, tutor=tutor_a)

    assert user_can_read_assignment(tutor_a, assignment) is True
    assert user_can_read_assignment(tutor_b, assignment) is False


def test_other_roles_get_false_from_company_side_read():
    company_user = _user("company", id=1)
    assignment = _assignment(company_user=company_user, tutor=None)
    assert user_can_read_assignment(_user("director"), assignment) is False
    assert user_can_read_assignment(_user("student"), assignment) is False


# ----------------------------
# user_can_operate_assignment
# ----------------------------

def test_company_can_operate_when_no_tutor():
    company_user = _user("company", id=1)
    assignment = _assignment(company_user=company_user, tutor=None)
    assert user_can_operate_assignment(company_user, assignment) is True


def test_company_cannot_operate_when_tutor_is_attached():
    company_user = _user("company", id=1)
    tutor = _user("company_tutor", id=2)
    assignment = _assignment(company_user=company_user, tutor=tutor)
    assert user_can_operate_assignment(company_user, assignment) is False


def test_tutor_can_operate_only_their_assignments():
    company_user = _user("company", id=1)
    tutor_a = _user("company_tutor", id=2)
    tutor_b = _user("company_tutor", id=3)
    assignment = _assignment(company_user=company_user, tutor=tutor_a)
    assert user_can_operate_assignment(tutor_a, assignment) is True
    assert user_can_operate_assignment(tutor_b, assignment) is False


def test_director_or_student_cannot_operate():
    company_user = _user("company", id=1)
    assignment = _assignment(company_user=company_user, tutor=None)
    assert user_can_operate_assignment(_user("director"), assignment) is False
    assert user_can_operate_assignment(_user("student"), assignment) is False
