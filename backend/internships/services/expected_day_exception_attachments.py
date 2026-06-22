from rest_framework.exceptions import PermissionDenied, ValidationError


def add_exception_attachment(expected_day, user, file):
    assignment = expected_day.assignment
    owner = getattr(getattr(getattr(assignment, "enrollment", None), "student_profile", None), "user", None)
    if getattr(owner, "id", None) != getattr(user, "id", None):
        raise PermissionDenied("Sem permissões para este dia esperado.")

    exception = getattr(expected_day, "exception", None)
    if exception is None:
        raise ValidationError({"detail": "É necessário existir uma exceção antes de anexar ficheiros."})
    if exception.status == "approved":
        raise ValidationError({"detail": "A exceção já foi aprovada e não permite novos anexos."})

    return exception
