from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework.exceptions import APIException


FORMALLY_CLOSED_ASSIGNMENT_STATUSES = {"completed", "closed_early"}
ASSIGNMENT_CLOSED_MUTATION_MESSAGE = "Não é possível alterar o estágio após o seu encerramento formal."


class AssignmentClosedConflict(APIException):
    status_code = 409
    default_detail = ASSIGNMENT_CLOSED_MUTATION_MESSAGE
    default_code = "assignment_closed"


def is_assignment_formally_closed(assignment) -> bool:
    return bool(assignment and getattr(assignment, "status", None) in FORMALLY_CLOSED_ASSIGNMENT_STATUSES)


def ensure_assignment_not_closed(assignment, *, exception_class=AssignmentClosedConflict):
    if not is_assignment_formally_closed(assignment):
        return

    if exception_class is DjangoValidationError:
        raise exception_class({"assignment": ASSIGNMENT_CLOSED_MUTATION_MESSAGE})

    raise exception_class(ASSIGNMENT_CLOSED_MUTATION_MESSAGE)
