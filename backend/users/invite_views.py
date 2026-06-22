import csv
import io
import logging
import secrets
import uuid
import re
import math
import zipfile
from collections import Counter
from xml.etree import ElementTree as ET
from datetime import timedelta

from django.conf import settings
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction, models, IntegrityError
from django.db.models import Q
from django.http import HttpResponse
from django.utils import timezone
from rest_framework import status
from rest_framework.parsers import MultiPartParser, FormParser
from rest_framework.permissions import IsAuthenticated, AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.throttling import ScopedRateThrottle

from core.pagination import DefaultPagination
from core.institution.config import get_student_email_example
from users.auth_utils import update_user_role
from core import audit as domain_audit
from users.models import (
    ClassGroup,
    CurricularYear,
    Invite,
    StudentProfile,
    StudentDetails,
    StudentEnrollment,
    User,
    Course,
    SchoolYear,
    SUPPORTED_SIGEE_CURRICULAR_YEAR_VALUES,
)
from users.permissions import CanInviteStudents
from users.permissions import IsSuperDirector
from core import policies as policy
from users.services.acting_context import DIRECTOR_CONTEXT, SUPER_DIRECTOR_CONTEXT, get_request_acting_context
from users.serializers import (
    InviteSerializer,
    StudentImportConfirmRequestSerializer,
    StudentImportPreviewRequestSerializer,
)
from users.utils.invite_acceptance import validate_student_invite_token
from users.utils.student_identifiers import extract_process_number, normalize_student_display_name, STUDENT_EMAIL_RE
from users.utils.invitation_roles import (
    is_valid_process_number,
    normalize_email_for_target_role,
    normalize_target_role,
    student_email_from_process_number,
    validate_email_for_target_role,
)
from users.models import InviteCourse
from users.utils.course_scopes import get_course_scope_entries_for_context, get_director_course_ids
from users.utils.nif_validation import validate_portuguese_nif
from users.utils.send_student_invite_email import send_student_invite_email
from users.utils.school_years import ActiveSchoolYearResolutionError, get_active_school_year, resolve_school_year

logger = logging.getLogger(__name__)
STUDENT_IMPORT_HEADERS = ["process_number", "nif"]
STUDENT_IMPORT_LOOKUP_CHUNK_SIZE = 1000
STUDENT_IMPORT_TEMPLATE_ROWS = [
    ["15379", "291957064"],
    ["16046", "254823416"],
    ["13114", "274789566"],
]


def _normalize_email(email: str) -> str:
    return (email or "").strip().lower()


def _error_response(code: str, detail: str, fields: dict, http_status: int):
    return Response(
        {
            "error": {
                "code": code,
                "detail": detail,
                "fields": fields or {},
            }
        },
        status=http_status,
    )


class DisableThrottlingMixin:
    def get_throttles(self):
        if getattr(settings, "DISABLE_THROTTLING", False):
            return []
        return super().get_throttles()


def _mark_expired_invites():
    now = timezone.now()
    Invite.objects.filter(status__in=Invite.ACTIVE_INVITE_STATUSES, expires_at__lte=now).update(
        status=Invite.STATUS_EXPIRED
    )


def _parse_csv(file):
    decoded = file.read().decode("utf-8").splitlines()
    return list(csv.DictReader(decoded))


def _xlsx_col_name(index: int) -> str:
    result = ""
    current = index
    while current > 0:
        current, remainder = divmod(current - 1, 26)
        result = chr(65 + remainder) + result
    return result


def _build_student_import_template_csv() -> bytes:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(STUDENT_IMPORT_HEADERS)
    writer.writerows(STUDENT_IMPORT_TEMPLATE_ROWS)
    return buffer.getvalue().encode("utf-8")


def _build_student_import_template_xlsx(headers=None, rows=None) -> bytes:
    sheet_rows_source = rows if rows is not None else STUDENT_IMPORT_TEMPLATE_ROWS
    header_row = headers if headers is not None else STUDENT_IMPORT_HEADERS
    rows = [header_row, *sheet_rows_source]

    def inline_cell(ref: str, value: str) -> str:
        escaped = (
            str(value)
            .replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;")
        )
        return f'<c r="{ref}" t="inlineStr"><is><t>{escaped}</t></is></c>'

    sheet_rows = []
    for row_index, row in enumerate(rows, start=1):
        cells = [inline_cell(f"{_xlsx_col_name(col_index)}{row_index}", value) for col_index, value in enumerate(row, start=1)]
        sheet_rows.append(f'<row r="{row_index}">{"".join(cells)}</row>')

    sheet_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f"<sheetData>{''.join(sheet_rows)}</sheetData>"
        "</worksheet>"
    )
    workbook_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        '<sheets><sheet name="Template" sheetId="1" r:id="rId1"/></sheets>'
        "</workbook>"
    )
    workbook_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
        'Target="worksheets/sheet1.xml"/>'
        "</Relationships>"
    )
    root_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
        'Target="xl/workbook.xml"/>'
        "</Relationships>"
    )
    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        '<Override PartName="/xl/worksheets/sheet1.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        "</Types>"
    )

    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", content_types)
        archive.writestr("_rels/.rels", root_rels)
        archive.writestr("xl/workbook.xml", workbook_xml)
        archive.writestr("xl/_rels/workbook.xml.rels", workbook_rels)
        archive.writestr("xl/worksheets/sheet1.xml", sheet_xml)
    return output.getvalue()


def _read_xlsx_rows(file) -> list[dict]:
    file.seek(0)
    try:
        archive = zipfile.ZipFile(file)
    except zipfile.BadZipFile:
        raise ValueError("Ficheiro XLSX inválido.")

    shared_strings = []
    if "xl/sharedStrings.xml" in archive.namelist():
        shared_root = ET.fromstring(archive.read("xl/sharedStrings.xml"))
        namespace = {"x": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
        for item in shared_root.findall("x:si", namespace):
            text = "".join(node.text or "" for node in item.findall(".//x:t", namespace))
            shared_strings.append(text)

    workbook_root = ET.fromstring(archive.read("xl/workbook.xml"))
    namespace_main = {"x": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    first_sheet = workbook_root.find("x:sheets/x:sheet", namespace_main)
    if first_sheet is None:
        return []
    relationship_id = first_sheet.attrib.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id")
    rels_root = ET.fromstring(archive.read("xl/_rels/workbook.xml.rels"))
    namespace_rels = {"r": "http://schemas.openxmlformats.org/package/2006/relationships"}
    target = None
    for relationship in rels_root.findall("r:Relationship", namespace_rels):
        if relationship.attrib.get("Id") == relationship_id:
            target = relationship.attrib.get("Target")
            break
    if not target:
        return []
    sheet_root = ET.fromstring(archive.read(f"xl/{target}"))

    rows = []
    headers = None
    for row in sheet_root.findall("{http://schemas.openxmlformats.org/spreadsheetml/2006/main}sheetData/{http://schemas.openxmlformats.org/spreadsheetml/2006/main}row"):
        values = []
        for cell in row.findall("{http://schemas.openxmlformats.org/spreadsheetml/2006/main}c"):
            cell_type = cell.attrib.get("t")
            value_node = cell.find("{http://schemas.openxmlformats.org/spreadsheetml/2006/main}v")
            inline_node = cell.find("{http://schemas.openxmlformats.org/spreadsheetml/2006/main}is/{http://schemas.openxmlformats.org/spreadsheetml/2006/main}t")
            value = ""
            if cell_type == "s" and value_node is not None:
                index = int(value_node.text or "0")
                value = shared_strings[index] if index < len(shared_strings) else ""
            elif cell_type == "inlineStr" and inline_node is not None:
                value = inline_node.text or ""
            elif value_node is not None:
                value = value_node.text or ""
            values.append(str(value).strip())
        if headers is None:
            headers = values
            continue
        row_data = {header: values[idx] if idx < len(values) else "" for idx, header in enumerate(headers)}
        rows.append(row_data)
    return rows


def _parse_student_import_csv(file):
    filename = (getattr(file, "name", "") or "").lower()
    if filename.endswith(".xlsx"):
        return _read_xlsx_rows(file)
    raw = file.read()
    if not raw:
        return []
    decoded = raw.decode("utf-8-sig")
    sample = decoded[:2048]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;")
    except csv.Error:
        dialect = csv.excel
    reader = csv.DictReader(io.StringIO(decoded), dialect=dialect)
    return list(reader)


def _resolve_course(value):
    if not value:
        return None
    if isinstance(value, Course):
        return value if value.active else None
    if isinstance(value, str):
        normalized = value.strip()
        if not normalized:
            return None
        return (
            Course.objects.filter(active=True)
            .filter(models.Q(name__iexact=normalized) | models.Q(code__iexact=normalized))
            .first()
        )
    return None


def _resolve_student_import_school_year(request, explicit_school_year=""):
    requested = str(explicit_school_year or request.data.get("school_year") or request.query_params.get("school_year") or "").strip()
    try:
        return resolve_school_year(value=requested or None)
    except (DjangoValidationError, ActiveSchoolYearResolutionError) as exc:
        detail = exc.message_dict if hasattr(exc, "message_dict") else {"school_year": str(exc)}
        raise ValueError(detail)


def _resolve_student_import_course(user, course_id, school_year, request=None):
    course = Course.objects.filter(pk=course_id, active=True).first()
    if not course:
        raise ValueError({"course_id": "Curso inválido."})
    if not policy.can_manage_course(user, course.id, school_year=school_year.code, request=request):
        raise PermissionError("O curso selecionado está fora do seu âmbito operacional.")
    return course


def _resolve_student_import_curricular_year(request, validated_data):
    raw_id = validated_data.get("curricular_year_id") or request.data.get("curricular_year_id")
    raw_value = validated_data.get("curricular_year") or request.data.get("curricular_year")
    if raw_id:
        year = CurricularYear.objects.filter(
            pk=raw_id,
            value__in=SUPPORTED_SIGEE_CURRICULAR_YEAR_VALUES,
            is_active=True,
        ).first()
        if not year:
            raise ValueError({"curricular_year": "Selecione o ano de escolaridade."})
        return year.value
    if not raw_value:
        raise ValueError({"curricular_year": "Selecione o ano de escolaridade."})
    try:
        value = int(raw_value)
    except (TypeError, ValueError):
        raise ValueError({"curricular_year": "Selecione o ano de escolaridade."})
    if value not in SUPPORTED_SIGEE_CURRICULAR_YEAR_VALUES or not CurricularYear.objects.filter(value=value, is_active=True).exists():
        raise ValueError({"curricular_year": "Selecione o ano de escolaridade."})
    return value


def _resolve_student_import_class_group(validated_data, *, course, school_year, curricular_year):
    raw_id = validated_data.get("class_group_id")
    if not raw_id:
        raise ValueError({"class_group_id": "Selecione a turma."})
    class_group = ClassGroup.objects.filter(
        pk=raw_id,
        school_year=school_year,
        course=course,
        curricular_year=curricular_year,
        is_active=True,
    ).first()
    if not class_group:
        raise ValueError({"class_group_id": "Turma inválida para o curso, ano letivo e ano de escolaridade."})
    return class_group


def _student_import_curricular_year_allowed(user, request, *, course, school_year, curricular_year, class_group=None):
    if not policy.can_manage_course(user, course.id, school_year=school_year.code, request=request):
        return False

    acting_context = get_request_acting_context(request, user)
    if not acting_context:
        return True
    scope_entries = get_course_scope_entries_for_context(user, acting_context, school_year=school_year.code)
    if scope_entries is None:
        return True
    for entry in scope_entries:
        if entry["course_id"] != course.id:
            continue
        allowed_years = entry.get("curricular_years") or set()
        if allowed_years and curricular_year not in allowed_years:
            continue
        allowed_class_ids = entry.get("class_group_ids")
        allowed_class_codes = entry.get("class_group_codes")
        if allowed_class_ids is not None:
            if not class_group:
                return False
            class_group_id = getattr(class_group, "id", None)
            class_group_code = getattr(class_group, "code", class_group)
            if class_group_id not in allowed_class_ids and str(class_group_code).strip() not in (allowed_class_codes or set()):
                return False
        return True
    return False


def _normalize_student_import_row(row, row_number, curricular_year=None, class_group=None):
    process_number = str(row.get("process_number") or "").strip()
    nif = str(row.get("nif") or "").strip()
    class_group_code = getattr(class_group, "code", "") if class_group is not None else str(row.get("class_group") or "").strip()
    resolved_curricular_year = curricular_year if curricular_year is not None else row.get("curricular_year")
    return {
        "row_number": row_number,
        "process_number": process_number,
        "nif": nif,
        "class_group": class_group_code,
        "class_group_id": getattr(class_group, "id", None),
        "curricular_year": resolved_curricular_year,
    }


def _validate_student_import_headers(rows):
    header = [str(value).strip() for value in (rows[0].keys() if rows else [])]
    if header == STUDENT_IMPORT_HEADERS:
        return None
    if not header:
        return {"detail": "Ficheiro vazio ou sem cabeçalho."}
    if "class_group" in header:
        return {"detail": "O ficheiro não deve definir a turma; selecione-a na plataforma."}
    if "curricular_year" in header:
        return {"detail": "O ficheiro não deve definir o ano de escolaridade; selecione-o na plataforma."}
    if "year" in header and "curricular_year" not in header:
        return {"detail": "Nome de coluna inválido: year. Use a seleção Ano de escolaridade na plataforma."}

    missing = [column for column in STUDENT_IMPORT_HEADERS if column not in header]
    if missing:
        if len(missing) == 1:
            return {"detail": f"Falta a coluna obrigatória: {missing[0]}"}
        return {"detail": f"Faltam as colunas obrigatórias: {', '.join(missing)}"}

    unsupported = [column for column in header if column not in STUDENT_IMPORT_HEADERS]
    if unsupported:
        if len(unsupported) == 1:
            return {"detail": f"Nome de coluna inválido: {unsupported[0]}"}
        return {"detail": f"Nomes de colunas inválidos: {', '.join(unsupported)}"}

    return {"detail": f"Cabeçalhos inválidos. Esperado: {', '.join(STUDENT_IMPORT_HEADERS)}"}


def _iter_chunks(values, chunk_size=STUDENT_IMPORT_LOOKUP_CHUNK_SIZE):
    cleaned = [value for value in values if value not in {None, ""}]
    for start in range(0, len(cleaned), chunk_size):
        yield cleaned[start : start + chunk_size]


def _batched_values(model, field_name, values, **filters):
    found = set()
    distinct_values = list(dict.fromkeys(values))
    for chunk in _iter_chunks(distinct_values):
        if not chunk:
            continue
        found.update(
            model.objects.filter(**{f"{field_name}__in": chunk}, **filters).values_list(field_name, flat=True)
        )
    return found


def _build_out_of_scope_student_import_rows(rows, course, school_year, curricular_year=None, errors=None, class_group=None):
    invalid_rows = []
    for raw in rows:
        row = _normalize_student_import_row(raw, raw.get("row_number") or raw.get("line") or 0, curricular_year, class_group)
        process_number = row["process_number"]
        invalid_rows.append(
            {
                "row_number": row["row_number"],
                "process_number": process_number,
                "email": student_email_from_process_number(process_number),
                "nif": row["nif"],
                "class_group": row["class_group"],
                "curricular_year": row["curricular_year"],
                "course_id": course.id,
                "course_name": course.name,
                "school_year": school_year.code,
                "status": "out_of_scope",
                "errors": errors or ["O curso selecionado está fora do seu âmbito operacional."],
            }
        )
    return invalid_rows


def _classify_student_import_rows(rows, course, school_year, curricular_year, class_group, request=None):
    now = timezone.now()
    valid_rows = []
    invalid_rows = []
    duplicate_rows = []

    prepared_rows = []
    candidate_process_numbers = []
    candidate_emails = []

    for raw in rows:
        row = _normalize_student_import_row(raw, raw.get("row_number") or raw.get("line") or 0, curricular_year, class_group)
        process_number = row["process_number"]
        nif = row["nif"]
        class_group_code = row["class_group"]
        curricular_year = row["curricular_year"]
        errors = []

        if not process_number:
            errors.append("Número de processo obrigatório.")
        elif not is_valid_process_number(process_number):
            errors.append("Número de processo inválido.")

        normalized_nif = ""
        if not nif:
            errors.append("NIF obrigatório.")
        else:
            try:
                normalized_nif = validate_portuguese_nif(nif)
            except DjangoValidationError as exc:
                errors.append(exc.messages[0] if getattr(exc, "messages", None) else str(exc))

        if not class_group_code:
            errors.append("Turma obrigatória.")
        elif request and not _student_import_curricular_year_allowed(
            request.user,
            request,
            course=course,
            school_year=school_year,
            curricular_year=int(curricular_year),
            class_group=class_group,
        ):
            errors.append("Não tem permissão para importar alunos para esta turma.")

        email = student_email_from_process_number(process_number)
        row_payload = {
            "row_number": row["row_number"],
            "process_number": process_number,
            "email": email,
            "nif": normalized_nif or nif,
            "class_group": class_group_code,
            "class_group_id": row["class_group_id"],
            "curricular_year": int(curricular_year),
            "course_id": course.id,
            "course_name": course.name,
            "school_year": school_year.code,
        }
        prepared_rows.append({**row_payload, "_errors": errors})
        if not errors and process_number:
            candidate_process_numbers.append(process_number)
            candidate_emails.append(email)

    duplicate_process_numbers = {
        process_number
        for process_number, count in Counter(candidate_process_numbers).items()
        if count > 1
    }
    existing_student_numbers = set(_batched_values(StudentProfile, "student_number", candidate_process_numbers))
    existing_user_emails = {value.lower() for value in _batched_values(User, "email", candidate_emails)}
    conflicting_invite_emails = {
        value.lower()
        for value in _batched_values(
            Invite,
            "email_normalized",
            candidate_emails,
            target_role="student",
            scope_course=course,
            scope_school_year=school_year.code,
            status__in=Invite.ACTIVE_INVITE_STATUSES,
            expires_at__gt=now,
        )
    }

    for row in prepared_rows:
        row_payload = {key: value for key, value in row.items() if key != "_errors"}
        errors = row["_errors"]
        process_number = row_payload["process_number"]
        email = (row_payload["email"] or "").lower()

        if errors:
            invalid_rows.append({**row_payload, "status": "invalid", "errors": errors})
            continue

        if process_number in duplicate_process_numbers:
            duplicate_rows.append(
                {
                    **row_payload,
                    "status": "duplicate_in_file",
                    "errors": ["Número de processo duplicado no ficheiro."],
                }
            )
            continue

        if process_number in existing_student_numbers or email in existing_user_emails:
            duplicate_rows.append(
                {
                    **row_payload,
                    "status": "already_exists",
                    "errors": ["O número de processo já existe no sistema."],
                }
            )
            continue

        if email in conflicting_invite_emails:
            duplicate_rows.append(
                {
                    **row_payload,
                    "status": "conflicting_invite",
                    "errors": ["Já existe um convite ativo para este aluno no mesmo curso e ano letivo."],
                }
            )
            continue

        valid_rows.append({**row_payload, "status": "valid", "errors": []})

    return valid_rows, invalid_rows, duplicate_rows


def _validate_invite_meta(meta, email):
    errors = {}
    meta = meta or {}
    course_id = str(meta.get("course_id") or "").strip()
    course_value = str(meta.get("course") or "").strip()
    class_group_id = str(meta.get("class_group_id") or meta.get("class_group_ref") or "").strip()
    class_group_text = str(meta.get("class_group") or "").strip()
    school_year = str(meta.get("school_year") or "").strip()
    curricular_year_id = str(meta.get("curricular_year_id") or "").strip()
    curricular_year_value = str(meta.get("curricular_year") or "").strip()
    nif = str(meta.get("nif") or "").strip()

    if not STUDENT_EMAIL_RE.match(email or ""):
        errors["email"] = f"Email inválido. Use o formato {get_student_email_example()}."
    normalized_nif = ""
    if not nif:
        errors["nif"] = "NIF obrigatório."
    else:
        try:
            normalized_nif = validate_portuguese_nif(nif)
        except DjangoValidationError as exc:
            errors["nif"] = exc.messages[0] if getattr(exc, "messages", None) else str(exc)
    if class_group_text:
        errors["class_group"] = "A turma deve ser selecionada na plataforma."
    if not class_group_id:
        errors["class_group_id"] = "Selecione a turma."
    if not school_year:
        errors["school_year"] = "Ano letivo obrigatório."
    elif not re.match(r"^\d{4}/\d{4}$", school_year):
        errors["school_year"] = "Ano letivo inválido. Ex.: 2025/2026."

    curricular_year = None
    if curricular_year_id:
        year = CurricularYear.objects.filter(
            pk=curricular_year_id,
            value__in=SUPPORTED_SIGEE_CURRICULAR_YEAR_VALUES,
            is_active=True,
        ).first()
        if year:
            curricular_year = year.value
        else:
            errors["curricular_year"] = "Selecione o ano de escolaridade."
    elif curricular_year_value:
        try:
            curricular_year = int(curricular_year_value)
        except (TypeError, ValueError):
            errors["curricular_year"] = "Selecione o ano de escolaridade."
        else:
            if curricular_year not in SUPPORTED_SIGEE_CURRICULAR_YEAR_VALUES or not CurricularYear.objects.filter(value=curricular_year, is_active=True).exists():
                errors["curricular_year"] = "Selecione o ano de escolaridade."
    else:
        errors["curricular_year"] = "Selecione o ano de escolaridade."

    course = None
    if course_id:
        course = Course.objects.filter(id=course_id, active=True).first()
    if not course:
        course = _resolve_course(course_value)
    if not course:
        errors["course"] = "Curso obrigatório ou inválido."

    school_year_obj = SchoolYear.objects.filter(code=school_year).first() if school_year else None
    if school_year and not school_year_obj:
        errors["school_year"] = "Ano letivo inválido."

    class_group = None
    if course and school_year_obj and curricular_year and class_group_id:
        class_group = ClassGroup.objects.filter(
            pk=class_group_id,
            school_year=school_year_obj,
            course=course,
            curricular_year=curricular_year,
            is_active=True,
        ).first()
        if not class_group:
            errors["class_group_id"] = "Turma inválida para o curso, ano letivo e ano de escolaridade."

    if errors:
        return None, errors

    cleaned = {
        "course_id": str(course.id),
        "course_name": course.name,
        "class_group_id": class_group.id,
        "class_group": class_group.code,
        "school_year": school_year,
        "curricular_year": curricular_year,
        "process_number": extract_process_number(email),
        "nif": normalized_nif,
    }
    return cleaned, None


def _course_allowed_for_user(user, course_id: str, school_year=None, request=None) -> bool:
    try:
        course_id = int(course_id)
    except (TypeError, ValueError):
        return False
    return policy.can_manage_course(user, course_id, school_year=school_year, request=request)


def _resolve_scope_for_invite(target_role: str, cleaned_meta: dict):
    if target_role != "student":
        return None, ""
    scope_course = None
    course_id = (cleaned_meta or {}).get("course_id")
    if course_id:
        scope_course = Course.objects.filter(pk=course_id).first()
    scope_school_year = ((cleaned_meta or {}).get("school_year") or "").strip()
    return scope_course, scope_school_year


def _resolve_invite_school_year(invite: Invite):
    code = (getattr(invite, "scope_school_year", "") or "").strip()
    if not code:
        code = str((invite.meta or {}).get("school_year") or "").strip()
    if not code:
        return None
    return SchoolYear.objects.filter(code=code).first()


def _upsert_student_enrollment_from_invite(profile: StudentProfile, invite: Invite):
    school_year = _resolve_invite_school_year(invite)
    if not school_year:
        return None

    meta = invite.meta or {}
    course = getattr(invite, "scope_course", None)
    if not course:
        course_id = (meta.get("course_id") or "").strip()
        if course_id:
            course = Course.objects.filter(pk=course_id).first()

    defaults = {
        "course": course,
        "class_group": (meta.get("class_group") or "").strip(),
        "status": StudentEnrollment.STATUS_ENROLLED,
    }
    class_group_id = meta.get("class_group_id")
    if class_group_id:
        class_group_ref = ClassGroup.objects.filter(
            pk=class_group_id,
            school_year=school_year,
            course=course,
            is_active=True,
        ).first()
        if class_group_ref:
            defaults["class_group_ref"] = class_group_ref
            defaults["class_group"] = class_group_ref.code
    curricular_year = meta.get("curricular_year")
    if str(curricular_year or "").isdigit():
        defaults["curricular_year"] = int(curricular_year)

    enrollment, _ = StudentEnrollment.objects.update_or_create(
        student_profile=profile,
        school_year=school_year,
        defaults=defaults,
    )
    return enrollment


def _lock_scope_rows(scope_course, scope_school_year: str, courses=None):
    course_ids = []
    if scope_course:
        course_ids.append(scope_course.id)
    if courses:
        course_ids.extend([course.id for course in courses])
    if course_ids:
        list(
            Course.objects.select_for_update()
            .filter(id__in=sorted(set(course_ids)))
            .values_list("id", flat=True)
        )
    if scope_school_year:
        list(
            SchoolYear.objects.select_for_update()
            .filter(code=scope_school_year)
            .values_list("id", flat=True)
        )


def _resolve_invite_scope_school_year(request, user) -> str:
    """Return the school-year code to scope invites for this actor.

    Priority: explicit query param → active school year. Returns empty string
    when the year cannot be resolved (caller must decide whether to filter).
    """
    if request is not None:
        param = (request.query_params.get("school_year") or "").strip()
        if param:
            return param
    try:
        year = get_active_school_year()
        return year.code if year else ""
    except Exception:
        return ""


def _scoped_invites_for_user(user, request=None):
    if policy.can_view_all_courses(user):
        return Invite.objects.all()

    # For DC users, narrow to their acting-context courses and the school year
    # derived from the request (or the active global year as fallback).
    school_year = _resolve_invite_scope_school_year(request, user)

    course_ids = policy.director_course_ids(user, request=request, school_year=school_year or None)
    if course_ids:
        course_invite_ids = InviteCourse.objects.filter(course_id__in=course_ids).values_list("invite_id", flat=True)
        qs = Invite.objects.filter(
            Q(created_by=user)
            | Q(scope_course_id__in=course_ids)
            | Q(id__in=course_invite_ids)
        )
    else:
        qs = Invite.objects.filter(created_by=user)

    if school_year:
        qs = qs.filter(scope_school_year=school_year)
    return qs


def _user_can_manage_invite_scope(user, invite: Invite, request=None) -> bool:
    if policy.can_view_all_courses(user):
        return True
    if invite.created_by_id == getattr(user, "id", None):
        return True
    if invite.scope_course_id:
        return policy.can_manage_course(
            user,
            invite.scope_course_id,
            school_year=invite.scope_school_year or None,
            request=request,
        )
    course_ids = policy.director_course_ids(
        user,
        school_year=invite.scope_school_year or None,
        request=request,
    )
    if course_ids is None:
        # Unrestricted scope (super_director acting context).
        return True
    if not course_ids:
        return False
    return InviteCourse.objects.filter(invite=invite, course_id__in=course_ids).exists()


class InviteCreateView(DisableThrottlingMixin, APIView):
    permission_classes = [CanInviteStudents]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "invite_create"

    def get(self, request):
        _mark_expired_invites()
        status_param = (request.query_params.get("status") or "").strip().lower()
        batch_id = (request.query_params.get("batch_id") or "").strip()
        search = (request.query_params.get("search") or "").strip().lower()
        role_param = (request.query_params.get("target_role") or request.query_params.get("role") or "").strip().lower()

        qs = _scoped_invites_for_user(request.user, request=request)

        if status_param:
            qs = qs.filter(status=status_param)
        if batch_id:
            qs = qs.filter(batch_id=batch_id)
        if search:
            qs = qs.filter(email__icontains=search)
        if role_param:
            qs = qs.filter(target_role=role_param)

        paginator = DefaultPagination()
        page = paginator.paginate_queryset(qs, request, view=self)
        serializer = InviteSerializer(page, many=True)
        return paginator.get_paginated_response(serializer.data)

    def post(self, request):
        _mark_expired_invites()
        role = (request.data.get("role") or "student").strip().lower()
        target_role = normalize_target_role(role, request.data.get("target_role"))
        process_number = (request.data.get("process_number") or request.data.get("processo") or "").strip()
        email = normalize_email_for_target_role(request.data.get("email"), target_role, process_number=process_number)
        meta = request.data.get("meta") or {}
        cleaned_meta = {}
        raw_course_ids = request.data.get("course_ids") or request.data.get("courses") or []

        if target_role == "student" and process_number and not is_valid_process_number(process_number):
            return Response({"detail": "Número de processo inválido."}, status=status.HTTP_400_BAD_REQUEST)
        if not email:
            if target_role == "student":
                return Response({"detail": "Número de processo é obrigatório."}, status=status.HTTP_400_BAD_REQUEST)
            return Response({"detail": "Email é obrigatório."}, status=status.HTTP_400_BAD_REQUEST)
        if target_role not in {"student", "course_director", "staff_technician"}:
            return Response({"detail": "Role inválido."}, status=status.HTTP_400_BAD_REQUEST)
        valid_email, _, message = validate_email_for_target_role(email, target_role)
        if not valid_email:
            return Response({"detail": message}, status=status.HTTP_400_BAD_REQUEST)
        if User.objects.filter(email__iexact=email).exists():
            return Response(
                {"detail": "Já existe uma conta com este email."},
                status=status.HTTP_409_CONFLICT,
            )

        if target_role == "student":
            cleaned_meta, meta_errors = _validate_invite_meta(meta, email)
            if meta_errors:
                return Response(meta_errors, status=status.HTTP_400_BAD_REQUEST)
            if not _course_allowed_for_user(
                request.user,
                cleaned_meta.get("course_id"),
                school_year=cleaned_meta.get("school_year"),
                request=request,
            ):
                return Response(
                    {"detail": "Curso fora do âmbito do Diretor de Curso."},
                    status=status.HTTP_403_FORBIDDEN,
                )
            school_year_obj = SchoolYear.objects.filter(code=cleaned_meta.get("school_year")).first()
            course_obj = Course.objects.filter(pk=cleaned_meta.get("course_id")).first()
            if school_year_obj and course_obj and not _student_import_curricular_year_allowed(
                request.user,
                request,
                course=course_obj,
                school_year=school_year_obj,
                curricular_year=cleaned_meta.get("curricular_year"),
                class_group=cleaned_meta.get("class_group"),
            ):
                return Response(
                    {"detail": "Não tem permissão para convidar alunos para esta turma."},
                    status=status.HTTP_403_FORBIDDEN,
                )
        else:
            courses = []
            if not policy.can_invite_directors(request.user):
                return Response(
                    {"detail": "Sem permissões para convidar este tipo de utilizador."},
                    status=status.HTTP_403_FORBIDDEN,
                )
            if raw_course_ids:
                if not isinstance(raw_course_ids, list):
                    return Response({"detail": "Cursos inválidos."}, status=status.HTTP_400_BAD_REQUEST)
                try:
                    course_ids = [int(cid) for cid in raw_course_ids]
                except (TypeError, ValueError):
                    return Response({"detail": "Cursos inválidos."}, status=status.HTTP_400_BAD_REQUEST)
                courses = list(Course.objects.filter(id__in=course_ids, active=True))
                found_ids = {course.id for course in courses}
                if found_ids != set(course_ids):
                    return Response({"detail": "Cursos inválidos."}, status=status.HTTP_400_BAD_REQUEST)
                if any(not policy.can_manage_course(request.user, course.id, request=request) for course in courses):
                    return Response(
                        {"detail": "Curso fora do âmbito do utilizador."},
                        status=status.HTTP_403_FORBIDDEN,
                    )
            elif target_role != "course_director":
                return Response({"detail": "Selecione pelo menos um curso."}, status=status.HTTP_400_BAD_REQUEST)

        scope_course, scope_school_year = _resolve_scope_for_invite(target_role, cleaned_meta)
        conflict = False
        invite = None
        raw_token = None
        with transaction.atomic():
            _lock_scope_rows(scope_course, scope_school_year, courses if target_role != "student" else None)
            raw_token = secrets.token_urlsafe(32)
            token_hash = Invite.hash_token(raw_token)
            expires_at = timezone.now() + timedelta(days=7)
            try:
                with transaction.atomic():
                    invite = Invite.objects.create(
                        email=email,
                        email_normalized=email,
                        role=target_role,
                        target_role=target_role,
                        status=Invite.STATUS_PENDING,
                        token_hash=token_hash,
                        expires_at=expires_at,
                        scope_course=scope_course,
                        scope_school_year=scope_school_year,
                        created_by=request.user,
                        sent_at=timezone.now(),
                        meta=cleaned_meta if target_role == "student" else {},
                    )
                    if target_role != "student":
                        InviteCourse.objects.bulk_create(
                            [InviteCourse(invite=invite, course=course) for course in courses]
                        )
            except IntegrityError:
                conflict = True

        if conflict:
            existing = Invite.objects.filter(
                email_normalized=email,
                target_role=target_role,
                scope_course=scope_course,
                scope_school_year=scope_school_year,
                status__in=Invite.ACTIVE_INVITE_STATUSES,
            ).order_by("-created_at").first()
            payload = {"detail": "Já existe um convite ativo para este âmbito."}
            if existing:
                payload["invite"] = InviteSerializer(existing).data
            return Response(payload, status=status.HTTP_409_CONFLICT)

        try:
            send_student_invite_email(invite.email, raw_token, invite.expires_at)
        except Exception as exc:
            invite.status = Invite.STATUS_FAILED
            invite.error_reason = str(exc)
            invite.save(update_fields=["status", "error_reason"])
        logger.info(
            "invite_created",
            extra={
                "event": "invite_created",
                "invite_id": str(invite.id),
                "target_role": invite.target_role or invite.role,
                "creator_id": request.user.id if request.user and request.user.is_authenticated else None,
                "scope_course_id": invite.scope_course_id,
                "scope_school_year": invite.scope_school_year,
            },
        )

        return Response(InviteSerializer(invite).data, status=status.HTTP_201_CREATED)


class DirectorInviteCreateView(InviteCreateView):
    """Compatibility alias for course-director V2 invite creation."""

    def post(self, request):
        payload = request.data.copy()
        requested_target = normalize_target_role(payload.get("role"), payload.get("target_role"))
        if requested_target not in {"", "course_director"}:
            return Response({"detail": "Este endpoint aceita apenas convites de diretor."}, status=status.HTTP_400_BAD_REQUEST)
        payload["target_role"] = "course_director"
        request._full_data = payload
        return super().post(request)


class InviteResendView(DisableThrottlingMixin, APIView):
    permission_classes = [CanInviteStudents]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "invite_resend"

    def post(self, request, invite_id):
        _mark_expired_invites()
        cooldown_seconds = max(0, int(getattr(settings, "INVITE_RESEND_COOLDOWN_SECONDS", 300) or 0))
        with transaction.atomic():
            invite = _scoped_invites_for_user(request.user, request=request).select_for_update().filter(pk=invite_id).first()
            if not invite:
                return Response({"detail": "Convite não encontrado."}, status=status.HTTP_404_NOT_FOUND)
            if not _user_can_manage_invite_scope(request.user, invite, request=request):
                return Response({"detail": "Convite não encontrado."}, status=status.HTTP_404_NOT_FOUND)
            if invite.status == Invite.STATUS_ACCEPTED:
                return Response({"detail": "Convite já aceite."}, status=status.HTTP_400_BAD_REQUEST)
            if invite.status == Invite.STATUS_PENDING and invite.is_expired():
                invite.status = Invite.STATUS_EXPIRED
                invite.save(update_fields=["status"])
            if invite.status not in (*Invite.ACTIVE_INVITE_STATUSES, Invite.STATUS_FAILED, Invite.STATUS_EXPIRED, Invite.STATUS_REVOKED):
                return Response({"detail": "Convite não pode ser reenviado."}, status=status.HTTP_400_BAD_REQUEST)

            if invite.status != Invite.STATUS_PENDING:
                _lock_scope_rows(getattr(invite, "scope_course", None), invite.scope_school_year or None)
                existing = Invite.objects.filter(
                    email_normalized=invite.email_normalized,
                    target_role=invite.target_role,
                    scope_course=invite.scope_course,
                    scope_school_year=invite.scope_school_year,
                    status__in=Invite.ACTIVE_INVITE_STATUSES,
                ).exclude(pk=invite.pk).order_by("-created_at").first()
                if existing:
                    payload = {"detail": "Já existe um convite ativo para este âmbito."}
                    payload["invite"] = InviteSerializer(existing).data
                    return Response(payload, status=status.HTTP_409_CONFLICT)

            if invite.status == Invite.STATUS_PENDING and cooldown_seconds > 0 and invite.sent_at:
                elapsed = max(0.0, (timezone.now() - invite.sent_at).total_seconds())
                if elapsed < cooldown_seconds:
                    retry_after = max(1, int(math.ceil(cooldown_seconds - elapsed)))
                    last_sent_at = invite.sent_at.isoformat().replace("+00:00", "Z")
                    return _error_response(
                        code="invite_resend_cooldown",
                        detail="Convite reenviado recentemente. Aguarde antes de reenviar novamente.",
                        fields={
                            "cooldown_seconds": [cooldown_seconds],
                            "retry_after_seconds": [retry_after],
                            "last_sent_at": [last_sent_at],
                        },
                        http_status=status.HTTP_409_CONFLICT,
                    )

            raw_token = secrets.token_urlsafe(32)
            invite.token_hash = Invite.hash_token(raw_token)
            invite.status = Invite.STATUS_PENDING
            invite.expires_at = timezone.now() + timedelta(days=7)
            invite.sent_at = timezone.now()
            invite.resend_count += 1
            invite.error_reason = ""
            invite.save(update_fields=["token_hash", "status", "expires_at", "sent_at", "resend_count", "error_reason"])

        try:
            send_student_invite_email(invite.email, raw_token, invite.expires_at)
        except Exception as exc:
            invite.status = Invite.STATUS_FAILED
            invite.error_reason = str(exc)
            invite.save(update_fields=["status", "error_reason"])
        logger.info(
            "invite_resent",
            extra={
                "event": "invite_resent",
                "invite_id": str(invite.id),
                "actor_id": request.user.id if request.user and request.user.is_authenticated else None,
                "resend_count": invite.resend_count,
            },
        )

        return Response(InviteSerializer(invite).data)


class InviteRevokeView(DisableThrottlingMixin, APIView):
    permission_classes = [CanInviteStudents]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "invite_resend"

    def post(self, request, invite_id):
        with transaction.atomic():
            invite = _scoped_invites_for_user(request.user, request=request).select_for_update().filter(pk=invite_id).first()
            if not invite:
                return Response({"detail": "Convite não encontrado."}, status=status.HTTP_404_NOT_FOUND)
            if not _user_can_manage_invite_scope(request.user, invite, request=request):
                return Response({"detail": "Convite não encontrado."}, status=status.HTTP_404_NOT_FOUND)
            if invite.status not in Invite.ACTIVE_INVITE_STATUSES:
                return Response({"detail": "Convite não está ativo."}, status=status.HTTP_400_BAD_REQUEST)
            invite.status = Invite.STATUS_REVOKED
            invite.save(update_fields=["status"])
        school_year = _resolve_invite_school_year(invite)
        domain_audit.log(
            "invite_revoked",
            actor=request.user,
            entity=invite,
            school_year=school_year,
            course=getattr(invite, "scope_course", None),
            metadata={
                "invite_id": str(invite.id),
                "invite_type": invite.role,
                "invited_email": invite.email,
                "target_role": invite.target_role or invite.role,
                "scope_school_year": invite.scope_school_year or "",
                "scope_course_id": invite.scope_course_id,
            },
        )
        logger.info(
            "invite_revoked",
            extra={
                "event": "invite_revoked",
                "invite_id": str(invite.id),
                "actor_id": request.user.id if request.user and request.user.is_authenticated else None,
            },
        )
        return Response(InviteSerializer(invite).data)


class InviteDeleteView(DisableThrottlingMixin, APIView):
    permission_classes = [CanInviteStudents]

    def delete(self, request, invite_id):
        with transaction.atomic():
            invite = _scoped_invites_for_user(request.user, request=request).select_for_update().filter(pk=invite_id).first()
            if not invite:
                return Response({"detail": "Convite não encontrado."}, status=status.HTTP_404_NOT_FOUND)
            if not _user_can_manage_invite_scope(request.user, invite, request=request):
                return Response({"detail": "Convite não encontrado."}, status=status.HTTP_404_NOT_FOUND)
            if invite.status in Invite.ACTIVE_INVITE_STATUSES:
                return Response({"detail": "Use revogar para cancelar convites pendentes."}, status=status.HTTP_400_BAD_REQUEST)

            school_year = _resolve_invite_school_year(invite)
            course = getattr(invite, "scope_course", None)
            domain_audit.log(
                "invite_deleted",
                actor=request.user,
                entity=invite,
                school_year=school_year,
                course=course,
                metadata={
                    "invite_id": str(invite.id),
                    "invite_type": invite.role,
                    "target_role": invite.target_role or invite.role,
                    "invited_email": invite.email,
                    "scope_school_year": invite.scope_school_year or "",
                    "scope_course_id": invite.scope_course_id,
                    "status": invite.status,
                },
            )
            invite.delete()

        logger.info(
            "invite_deleted",
            extra={
                "event": "invite_deleted",
                "invite_id": str(invite_id),
                "actor_id": request.user.id if request.user and request.user.is_authenticated else None,
            },
        )
        return Response(status=status.HTTP_204_NO_CONTENT)


class InviteBulkPreviewView(APIView):
    permission_classes = [CanInviteStudents]
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request):
        _mark_expired_invites()
        file = request.FILES.get("file")
        if not file:
            return Response({"detail": "Ficheiro não enviado."}, status=status.HTTP_400_BAD_REQUEST)

        rows = _parse_csv(file)
        expected = {"email", "course", "class_group", "school_year"}
        if set(rows[0].keys() if rows else []) != expected:
            return Response({"detail": "Cabeçalho do CSV inválido."}, status=status.HTTP_400_BAD_REQUEST)

        valid_rows = []
        invalid_rows = []
        duplicates = []

        for index, row in enumerate(rows, start=2):
            email = _normalize_email(row.get("email"))
            if not email:
                invalid_rows.append({"line": index, "errors": ["Email obrigatório."], "row": row})
                continue
            if User.objects.filter(email__iexact=email).exists():
                duplicates.append({"line": index, "email": email, "reason": "Conta existente."})
                continue

            meta = {
                "course": (row.get("course") or "").strip(),
                "class_group": (row.get("class_group") or "").strip(),
                "school_year": (row.get("school_year") or "").strip(),
            }
            cleaned_meta, meta_errors = _validate_invite_meta(meta, email)
            if meta_errors:
                invalid_rows.append({"line": index, "errors": list(meta_errors.values()), "row": row})
                continue
            if not _course_allowed_for_user(
                request.user,
                cleaned_meta.get("course_id"),
                school_year=cleaned_meta.get("school_year"),
                request=request,
            ):
                invalid_rows.append({"line": index, "errors": ["Curso fora do âmbito do Diretor de Curso."], "row": row})
                continue
            scope_course, scope_school_year = _resolve_scope_for_invite("student", cleaned_meta)
            if Invite.objects.filter(
                email_normalized=email,
                target_role="student",
                scope_course=scope_course,
                scope_school_year=scope_school_year,
                status__in=Invite.ACTIVE_INVITE_STATUSES,
                expires_at__gt=timezone.now(),
            ).exists():
                duplicates.append({"line": index, "email": email, "reason": "Convite ativo existente para o âmbito."})
                continue
            valid_rows.append({"email": email, "meta": cleaned_meta})

        return Response({"valid_rows": valid_rows, "invalid_rows": invalid_rows, "duplicates": duplicates})


class InviteBulkSendView(DisableThrottlingMixin, APIView):
    permission_classes = [CanInviteStudents]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "invite_bulk"

    def post(self, request):
        _mark_expired_invites()
        rows = request.data.get("rows") or []
        if not isinstance(rows, list) or not rows:
            return Response({"detail": "Lista de convites inválida."}, status=status.HTTP_400_BAD_REQUEST)

        batch_id = request.data.get("batch_id") or uuid.uuid4().hex
        created = 0
        invalid = []
        already_exists = []

        for row in rows:
            email = _normalize_email(row.get("email"))
            meta = row.get("meta") or {}

            if not email:
                invalid.append({"email": email, "reason": "Email obrigatório."})
                continue
            if User.objects.filter(email__iexact=email).exists():
                already_exists.append({"email": email, "reason": "Conta existente."})
                continue

            cleaned_meta, meta_errors = _validate_invite_meta(meta, email)
            if meta_errors:
                invalid.append({"email": email, "reason": "Campos obrigatórios em falta."})
                continue
            if not _course_allowed_for_user(
                request.user,
                cleaned_meta.get("course_id"),
                school_year=cleaned_meta.get("school_year"),
                request=request,
            ):
                invalid.append({"email": email, "reason": "Curso fora do âmbito do Diretor de Curso."})
                continue

            scope_course, scope_school_year = _resolve_scope_for_invite("student", cleaned_meta)
            with transaction.atomic():
                _lock_scope_rows(scope_course, scope_school_year)
                raw_token = secrets.token_urlsafe(32)
                token_hash = Invite.hash_token(raw_token)
                expires_at = timezone.now() + timedelta(days=7)
                invite = None
                try:
                    with transaction.atomic():
                        invite = Invite.objects.create(
                            email=email,
                            email_normalized=email,
                            role="student",
                            target_role="student",
                            status=Invite.STATUS_PENDING,
                            token_hash=token_hash,
                            expires_at=expires_at,
                            scope_course=scope_course,
                            scope_school_year=scope_school_year,
                            created_by=request.user,
                            sent_at=timezone.now(),
                            meta=cleaned_meta,
                            batch_id=batch_id,
                        )
                except IntegrityError:
                    already_exists.append({"email": email, "reason": "Convite ativo existente para o âmbito."})
                    continue

            try:
                send_student_invite_email(invite.email, raw_token, invite.expires_at)
            except Exception as exc:
                invite.status = Invite.STATUS_FAILED
                invite.error_reason = str(exc)
                invite.save(update_fields=["status", "error_reason"])
                invalid.append({"email": email, "reason": "Falha no envio de email."})
            created += 1

        return Response(
            {
                "batch_id": batch_id,
                "created": created,
                "already_exists": already_exists,
                "invalid": invalid,
            }
        )


class StudentImportPreviewView(APIView):
    permission_classes = [CanInviteStudents]
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request):
        _mark_expired_invites()
        serializer = StudentImportPreviewRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        file = request.FILES.get("file")
        if not file:
            return Response({"detail": "Ficheiro não enviado."}, status=status.HTTP_400_BAD_REQUEST)
        filename = (getattr(file, "name", "") or "").lower()
        if not (filename.endswith(".csv") or filename.endswith(".xlsx")):
            return Response({"detail": "Formato inválido. Use CSV ou XLSX."}, status=status.HTTP_400_BAD_REQUEST)

        try:
            school_year = _resolve_student_import_school_year(request, serializer.validated_data.get("school_year"))
        except ValueError as exc:
            return Response(exc.args[0], status=status.HTTP_400_BAD_REQUEST)
        try:
            curricular_year = _resolve_student_import_curricular_year(request, serializer.validated_data)
        except ValueError as exc:
            return Response(exc.args[0], status=status.HTTP_400_BAD_REQUEST)

        course = Course.objects.filter(pk=serializer.validated_data["course_id"], active=True).first()
        if not course:
            return Response({"course_id": "Curso inválido."}, status=status.HTTP_400_BAD_REQUEST)
        try:
            class_group = _resolve_student_import_class_group(
                serializer.validated_data,
                course=course,
                school_year=school_year,
                curricular_year=curricular_year,
            )
        except ValueError as exc:
            return Response(exc.args[0], status=status.HTTP_400_BAD_REQUEST)

        rows = _parse_student_import_csv(file)
        header_error = _validate_student_import_headers(rows)
        if header_error:
            return Response(header_error, status=status.HTTP_400_BAD_REQUEST)

        indexed_rows = [{**row, "row_number": index} for index, row in enumerate(rows, start=2)]
        if not policy.can_manage_course(request.user, course.id, school_year=school_year.code, request=request):
            valid_rows = []
            duplicate_rows = []
            invalid_rows = _build_out_of_scope_student_import_rows(indexed_rows, course, school_year, curricular_year, class_group=class_group)
        elif not _student_import_curricular_year_allowed(
            request.user,
            request,
            course=course,
            school_year=school_year,
            curricular_year=curricular_year,
            class_group=class_group,
        ):
            valid_rows = []
            duplicate_rows = []
            invalid_rows = _build_out_of_scope_student_import_rows(
                indexed_rows,
                course,
                school_year,
                curricular_year,
                class_group=class_group,
                errors=["Não tem permissão para importar alunos para este ano de escolaridade."],
            )
        else:
            valid_rows, invalid_rows, duplicate_rows = _classify_student_import_rows(
                indexed_rows,
                course,
                school_year,
                curricular_year,
                class_group,
                request=request,
            )
        preview_id = uuid.uuid4().hex
        domain_audit.log(
            "student_import_previewed",
            actor=request.user,
            entity=course,
            school_year=school_year,
            metadata={
                "preview_id": preview_id,
                "course_id": course.id,
                "school_year": school_year.code,
                "curricular_year": curricular_year,
                "class_group_id": class_group.id,
                "class_group": class_group.code,
                "total_rows": len(indexed_rows),
                "valid_count": len(valid_rows),
                "invalid_count": len(invalid_rows),
                "duplicate_count": len(duplicate_rows),
            },
        )
        return Response(
            {
                "preview_id": preview_id,
                "accepted_formats": ["csv", "xlsx"],
                "expected_headers": STUDENT_IMPORT_HEADERS,
                "course_id": course.id,
                "course_name": course.name,
                "school_year": school_year.code,
                "curricular_year": curricular_year,
                "class_group_id": class_group.id,
                "class_group": class_group.code,
                "total_rows": len(indexed_rows),
                "valid_count": len(valid_rows),
                "invalid_count": len(invalid_rows),
                "duplicate_count": len(duplicate_rows),
                "valid_rows": valid_rows,
                "invalid_rows": invalid_rows,
                "duplicate_rows": duplicate_rows,
            }
        )


class StudentImportConfirmView(DisableThrottlingMixin, APIView):
    permission_classes = [CanInviteStudents]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "invite_bulk"

    def post(self, request):
        _mark_expired_invites()
        serializer = StudentImportConfirmRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            school_year = _resolve_student_import_school_year(request, serializer.validated_data.get("school_year"))
        except ValueError as exc:
            return Response(exc.args[0], status=status.HTTP_400_BAD_REQUEST)
        try:
            curricular_year = _resolve_student_import_curricular_year(request, serializer.validated_data)
        except ValueError as exc:
            return Response(exc.args[0], status=status.HTTP_400_BAD_REQUEST)

        course = Course.objects.filter(pk=serializer.validated_data["course_id"], active=True).first()
        if not course:
            return Response({"course_id": "Curso inválido."}, status=status.HTTP_400_BAD_REQUEST)
        try:
            class_group = _resolve_student_import_class_group(
                serializer.validated_data,
                course=course,
                school_year=school_year,
                curricular_year=curricular_year,
            )
        except ValueError as exc:
            return Response(exc.args[0], status=status.HTTP_400_BAD_REQUEST)

        if not policy.can_manage_course(request.user, course.id, school_year=school_year.code, request=request):
            valid_rows = []
            duplicate_rows = []
            invalid_rows = _build_out_of_scope_student_import_rows(
                serializer.validated_data["rows"],
                course,
                school_year,
                curricular_year,
                class_group=class_group,
            )
        elif not _student_import_curricular_year_allowed(
            request.user,
            request,
            course=course,
            school_year=school_year,
            curricular_year=curricular_year,
            class_group=class_group,
        ):
            valid_rows = []
            duplicate_rows = []
            invalid_rows = _build_out_of_scope_student_import_rows(
                serializer.validated_data["rows"],
                course,
                school_year,
                curricular_year,
                class_group=class_group,
                errors=["Não tem permissão para importar alunos para este ano de escolaridade."],
            )
        else:
            valid_rows, invalid_rows, duplicate_rows = _classify_student_import_rows(
                serializer.validated_data["rows"],
                course,
                school_year,
                curricular_year,
                class_group,
                request=request,
            )
        created = 0
        created_invites = []
        failed_rows = []
        batch_id = uuid.uuid4().hex

        for row in valid_rows:
            cleaned_meta = {
                "course_id": str(course.id),
                "course_name": course.name,
                "class_group": row["class_group"],
                "class_group_id": class_group.id,
                "school_year": school_year.code,
                "process_number": row["process_number"],
                "nif": row["nif"],
                "curricular_year": int(curricular_year),
            }
            with transaction.atomic():
                _lock_scope_rows(course, school_year.code)
                raw_token = secrets.token_urlsafe(32)
                token_hash = Invite.hash_token(raw_token)
                expires_at = timezone.now() + timedelta(days=7)
                try:
                    invite = Invite.objects.create(
                        email=row["email"],
                        email_normalized=row["email"],
                        role="student",
                        target_role="student",
                        status=Invite.STATUS_PENDING,
                        token_hash=token_hash,
                        expires_at=expires_at,
                        scope_course=course,
                        scope_school_year=school_year.code,
                        created_by=request.user,
                        sent_at=timezone.now(),
                        meta=cleaned_meta,
                        batch_id=batch_id,
                    )
                except IntegrityError:
                    duplicate_rows.append(
                        {
                            **row,
                            "status": "conflicting_invite",
                            "errors": ["Já existe um convite ativo para este aluno no mesmo curso e ano letivo."],
                        }
                    )
                    continue

            try:
                send_student_invite_email(invite.email, raw_token, invite.expires_at)
            except Exception as exc:
                invite.status = Invite.STATUS_FAILED
                invite.error_reason = str(exc)
                invite.save(update_fields=["status", "error_reason"])
                failed_rows.append({**row, "status": "invalid", "errors": ["Falha no envio de email."]})
                continue

            created += 1
            created_invites.append({"invite_id": str(invite.id), "email": invite.email, "row_number": row["row_number"]})

        domain_audit.log(
            "student_import_confirmed",
            actor=request.user,
            entity=course,
            school_year=school_year,
            metadata={
                "preview_id": serializer.validated_data.get("preview_id") or "",
                "batch_id": batch_id,
                "course_id": course.id,
                "school_year": school_year.code,
                "curricular_year": curricular_year,
                "requested_rows": len(serializer.validated_data["rows"]),
                "created_count": created,
                "invalid_count": len(invalid_rows) + len(failed_rows),
                "duplicate_count": len(duplicate_rows),
            },
        )
        domain_audit.log(
            "student_import_invites_created",
            actor=request.user,
            entity=course,
            school_year=school_year,
            metadata={
                "preview_id": serializer.validated_data.get("preview_id") or "",
                "batch_id": batch_id,
                "course_id": course.id,
                "school_year": school_year.code,
                "curricular_year": curricular_year,
                "created_count": created,
                "invite_ids": [row["invite_id"] for row in created_invites],
            },
        )

        return Response(
            {
                "preview_id": serializer.validated_data.get("preview_id") or "",
                "batch_id": batch_id,
                "course_id": course.id,
                "course_name": course.name,
                "school_year": school_year.code,
                "curricular_year": curricular_year,
                "created": created,
                "invalid": invalid_rows + failed_rows,
                "duplicates": duplicate_rows,
                "created_invites": created_invites,
            }
        )


class StudentImportTemplateView(APIView):
    permission_classes = [CanInviteStudents]

    def get(self, request):
        template_format = (
            request.query_params.get("file_format")
            or request.query_params.get("template_format")
            or "csv"
        ).strip().lower()
        if template_format == "csv":
            content = _build_student_import_template_csv()
            response = HttpResponse(content, content_type="text/csv; charset=utf-8")
            response["Content-Disposition"] = 'attachment; filename="student-import-template.csv"'
            return response
        if template_format == "xlsx":
            content = _build_student_import_template_xlsx()
            response = HttpResponse(
                content,
                content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
            response["Content-Disposition"] = 'attachment; filename="student-import-template.xlsx"'
            return response
        return Response({"detail": "Formato inválido. Use csv ou xlsx."}, status=status.HTTP_400_BAD_REQUEST)


class InviteAcceptView(DisableThrottlingMixin, APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "invite_accept"

    def post(self, request):
        token = (request.data.get("token") or "").strip()
        if not token:
            return Response({"detail": "Token inválido."}, status=status.HTTP_400_BAD_REQUEST)

        with transaction.atomic():
            invite = Invite.objects.select_for_update().filter(token_hash=Invite.hash_token(token)).first()
            if not invite:
                return Response({"detail": "Convite não encontrado."}, status=status.HTTP_404_NOT_FOUND)
            if invite.role != "student":
                return Response({"detail": "Convite inválido para este utilizador."}, status=status.HTTP_400_BAD_REQUEST)
            if invite.email.lower() != request.user.email.lower():
                return Response({"detail": "Email do convite não corresponde ao utilizador autenticado."}, status=status.HTTP_403_FORBIDDEN)
            if request.user.role == "company":
                return Response({"detail": "Conta inválida para este convite."}, status=status.HTTP_403_FORBIDDEN)

            if invite.status in Invite.ACTIVE_INVITE_STATUSES and invite.is_expired():
                invite.status = Invite.STATUS_EXPIRED
                invite.save(update_fields=["status"])
                return Response({"detail": "Convite expirado."}, status=status.HTTP_400_BAD_REQUEST)

            if invite.status == Invite.STATUS_ACCEPTED:
                if invite.accepted_by_id == request.user.id or invite.email.lower() == request.user.email.lower():
                    StudentProfile.objects.get_or_create(user=request.user)
                    logger.info(
                        "invite_accepted",
                        extra={
                            "event": "invite_accepted",
                            "invite_id": str(invite.id),
                            "actor_id": request.user.id if request.user and request.user.is_authenticated else None,
                            "target_role": invite.target_role or invite.role,
                            "scope_course_id": invite.scope_course_id,
                            "scope_school_year": invite.scope_school_year,
                            "idempotent": True,
                        },
                    )
                    return Response({"detail": "Convite já aceite para este utilizador."}, status=status.HTTP_200_OK)
                return Response({"detail": "Convite já utilizado."}, status=status.HTTP_400_BAD_REQUEST)
            if invite.status == Invite.STATUS_REVOKED:
                return Response({"detail": "Convite revogado."}, status=status.HTTP_400_BAD_REQUEST)
            if invite.status == Invite.STATUS_EXPIRED:
                return Response({"detail": "Convite expirado."}, status=status.HTTP_400_BAD_REQUEST)
            if invite.status not in Invite.ACTIVE_INVITE_STATUSES:
                return Response({"detail": "Convite inválido."}, status=status.HTTP_400_BAD_REQUEST)

            update_user_role(request.user, "student", actor=request.user)
            profile, _ = StudentProfile.objects.get_or_create(user=request.user)
            meta = invite.meta or {}
            process_number = (meta.get("process_number") or "").strip() or extract_process_number(request.user.email)
            course_id = (meta.get("course_id") or "").strip()
            course_name = (meta.get("course_name") or "").strip()
            course = None
            if course_id:
                course = Course.objects.filter(id=course_id).first()
            if not course and course_name:
                course = _resolve_course(course_name)
            if course:
                profile.course = course
                profile.curso = course.name
            elif course_name:
                profile.curso = course_name
            if process_number:
                profile.student_number = process_number
            if meta.get("class_group"):
                profile.class_group = meta.get("class_group")
            if meta.get("school_year"):
                profile.school_year = meta.get("school_year")
            if str(meta.get("curricular_year") or "").isdigit():
                profile.ano = int(meta.get("curricular_year"))
            profile.save()
            details, _ = StudentDetails.objects.get_or_create(
                profile=profile,
                defaults={
                    "full_name": normalize_student_display_name(
                        request.user.get_full_name() or "",
                        email=request.user.email,
                        process_number=process_number or profile.student_number or "",
                    ),
                    "student_number": process_number or profile.student_number or "",
                    "nif": (meta.get("nif") or "").strip(),
                    "curso": profile.curso or "",
                },
            )
            detail_updates = []
            if process_number and details.student_number != process_number:
                details.student_number = process_number
                detail_updates.append("student_number")
            if meta.get("nif") and details.nif != meta.get("nif"):
                details.nif = meta.get("nif")
                detail_updates.append("nif")
            if detail_updates:
                details.save(update_fields=detail_updates)
            _upsert_student_enrollment_from_invite(profile, invite)

            invite.status = Invite.STATUS_ACCEPTED
            invite.accepted_at = timezone.now()
            invite.accepted_by = request.user
            invite.save(update_fields=["status", "accepted_at", "accepted_by"])
        school_year = _resolve_invite_school_year(invite)
        domain_audit.log(
            "invite_accepted",
            actor=request.user,
            entity=invite,
            school_year=school_year,
            course=getattr(invite, "scope_course", None),
            metadata={
                "invite_id": str(invite.id),
                "invite_type": invite.role,
                "invited_email": invite.email,
                "resulting_role": request.user.role,
                "target_role": invite.target_role or invite.role,
                "scope_school_year": invite.scope_school_year or "",
                "scope_course_id": invite.scope_course_id,
            },
        )
        logger.info(
            "invite_accepted",
            extra={
                "event": "invite_accepted",
                "invite_id": str(invite.id),
                "actor_id": request.user.id if request.user and request.user.is_authenticated else None,
                "target_role": invite.target_role or invite.role,
                "scope_course_id": invite.scope_course_id,
                "scope_school_year": invite.scope_school_year,
            },
        )

        return Response({"detail": "Convite aceite com sucesso."})


class InviteValidateView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request, token):
        invite = validate_student_invite_token(token)
        target_role = invite.target_role or invite.role
        role_labels = {
            "student": "Aluno",
            "course_director": "Diretor de Curso",
            "staff_technician": "Técnico",
        }
        return Response(
            {
                "email": invite.email,
                "role": invite.role,
                "target_role": target_role,
                "target_role_label": role_labels.get(target_role, target_role or ""),
                "status": invite.status,
                "expires_at": invite.expires_at,
                "meta": invite.meta or {},
            }
        )
