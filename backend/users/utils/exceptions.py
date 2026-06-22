from rest_framework.exceptions import APIException


class RoleConflict(APIException):
    status_code = 409
    default_detail = "Utilizador existente com role diferente."
    default_code = "role_conflict"
