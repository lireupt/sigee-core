from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Iterable

from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone

from internships.models import (
    CandidateApplication,
    CourseYearRequirement,
    Internship,
    InternshipAssignment,
    TimesheetEntry,
)
from users.models import (
    CompanyProfile,
    Course,
    DirectorCourse,
    DirectorProfile,
    Invitation,
    Invite,
    OperationalGroup,
    OperationalGroupCourse,
    OperationalGroupMembership,
    SchoolYear,
    SchoolResponsibility,
    StudentDetails,
    StudentEnrollment,
    StudentProfile,
)
from users.services.company_course_scopes import write_company_course_scopes
from users.services.company_school_year_activation import activate_company_for_school_year
from users.services.school_year_management import activate_school_year
from consents.constants import (
    CODE_ADULT_PLATFORM_USAGE_CONSENT,
    CODE_STUDENT_GUARDIAN_AUTHORIZATION,
)
from consents.models import ConsentDocument


User = get_user_model()

DEV_PASSWORD = "Dev123456!"
ACTIVE_SCHOOL_YEAR_CODE = "2025/2026"
ACTIVE_SCHOOL_YEAR_START = date(2025, 9, 1)
ACTIVE_SCHOOL_YEAR_END = date(2026, 8, 31)
SEED_BASE_AT = timezone.make_aware(datetime(2026, 1, 15, 10, 0, 0))

SUPER_DIRECTOR_EMAIL = "super.director@escola.example"
DUAL_CONTEXT_SUPER_DIRECTOR_EMAIL = "super.diretor2@escola.example"
DIRECTOR_TURISMO_EMAIL = "diretora.turismo@escola.example"
DIRECTOR_INFORMATICA_EMAIL = "diretor.informatica@escola.example"
DIRECTOR_MECANICA_EMAIL = "diretor.mecanica@escola.example"
DIRECTOR_MARKETING_EMAIL = "diretora.marketing@escola.example"

# ---------------------------------------------------------------------------
# Informed-consent documents (DEV/SEED ONLY)
#
# These rows exist so developers can exercise the adult blocking modal and the
# student documental section locally. They are intentionally created *only* by
# this seed command (which requires DEBUG=True) and never by a data migration —
# production must stay free of consent documents until real, academically
# validated texts are introduced by hand via the Django admin.
#
# Behaviour reminders the texts below depend on:
#   * The student never gets blocked by a pending/absent consent — the guardian
#     authorization is purely informative/documental.
#   * Adults are only blocked when an active *and* required document applies to
#     their role; until such a document exists, no modal appears.
#   * The ``content`` strings here are placeholders and MUST be validated
#     academically before any production use.
# ---------------------------------------------------------------------------
CONSENT_DOCUMENT_SPECS = [
    {
        "code": CODE_ADULT_PLATFORM_USAGE_CONSENT,
        "title": "Consentimento informado para participação no estudo",
        "version": "1.0",
        "applies_to_roles": ["director", "super_director", "company", "company_tutor", "platform_admin"],
        "is_active": True,
        "is_required": True,
        "description": "Consentimento obrigatório para utilizadores adultos (apenas desenvolvimento).",
        "content": (
            "AVISO — TEXTO PROVISÓRIO DE DESENVOLVIMENTO. Este conteúdo serve apenas "
            "para testar o fluxo de consentimento em ambiente de desenvolvimento e "
            "NÃO substitui o consentimento informado final.\n\n"
            "Ao aceitar, declara que foi informado/a sobre a participação no estudo "
            "associado à plataforma SIGEE, incluindo a recolha e o tratamento de "
            "dados para fins de investigação académica, e que participa de forma "
            "livre e esclarecida.\n\n"
            "O texto definitivo deve ser validado academicamente antes de qualquer "
            "utilização em produção."
        ),
    },
    {
        "code": CODE_STUDENT_GUARDIAN_AUTHORIZATION,
        "title": "Autorização do Encarregado de Educação para participação do aluno no estudo",
        "version": "1.0",
        "applies_to_roles": ["student"],
        "is_active": True,
        # Never required for blocking — students are not gated by consent.
        "is_required": False,
        "description": "Documento documental/informativo da autorização parental (apenas desenvolvimento).",
        "content": (
            "Documento informativo/documental — TEXTO PROVISÓRIO DE DESENVOLVIMENTO.\n\n"
            "Autorização do Encarregado de Educação para a participação do/a aluno/a "
            "no estudo associado à plataforma SIGEE. Destina-se a ser recolhido e "
            "gerido pela escola (Diretor de Curso / Super Diretor).\n\n"
            "A ausência ou o estado pendente desta autorização NÃO impede o acesso do "
            "aluno à plataforma nem qualquer funcionalidade operacional. O texto "
            "definitivo deve ser validado academicamente antes de produção."
        ),
    },
]

COURSE_SPECS = [
    {"code": "TUR", "name": "Turismo", "required_minutes": 600},
    {"code": "INF", "name": "Informática", "required_minutes": 720},
    {"code": "MEC", "name": "Mecanica", "required_minutes": 700},
    {"code": "MKT", "name": "Marketing Digital", "required_minutes": 660},
]

DIRECTOR_SPECS = [
    {
        "email": DIRECTOR_TURISMO_EMAIL,
        "username": "director_turismo_seed",
        "first_name": "Diretora",
        "last_name": "Turismo",
        "course_code": "TUR",
    },
    {
        "email": DIRECTOR_INFORMATICA_EMAIL,
        "username": "director_informatica_seed",
        "first_name": "Diretor",
        "last_name": "Informatica",
        "course_code": "INF",
    },
    {
        "email": DIRECTOR_MECANICA_EMAIL,
        "username": "director_mecanica_seed",
        "first_name": "Diretor",
        "last_name": "Mecanica",
        "course_code": "MEC",
    },
    {
        "email": DIRECTOR_MARKETING_EMAIL,
        "username": "director_marketing_seed",
        "first_name": "Diretora",
        "last_name": "Marketing",
        "course_code": "MKT",
    },
]

COURSE_DIRECTOR_EMAILS = {
    "TUR": DIRECTOR_TURISMO_EMAIL,
    "INF": DIRECTOR_INFORMATICA_EMAIL,
    "MEC": DIRECTOR_MECANICA_EMAIL,
    "MKT": DIRECTOR_MARKETING_EMAIL,
}

STUDENT_SPECS = [
    {
        "key": "tur_mariana",
        "username": "stu_tur_mariana",
        "email": "mariana.lopes@escola.example",
        "first_name": "Mariana",
        "last_name": "Lopes",
        "course_code": "TUR",
        "student_number": "TUR25001",
        "class_group": "12TUR-A",
        "curricular_year": 3,
        "telephone": "910000101",
    },
    {
        "key": "tur_ricardo",
        "username": "stu_tur_ricardo",
        "email": "ricardo.costa@escola.example",
        "first_name": "Ricardo",
        "last_name": "Costa",
        "course_code": "TUR",
        "student_number": "TUR25002",
        "class_group": "12TUR-A",
        "curricular_year": 3,
        "telephone": "910000102",
    },
    {
        "key": "tur_sofia",
        "username": "stu_tur_sofia",
        "email": "sofia.martins@escola.example",
        "first_name": "Sofia",
        "last_name": "Martins",
        "course_code": "TUR",
        "student_number": "TUR25003",
        "class_group": "12TUR-B",
        "curricular_year": 3,
        "telephone": "910000103",
    },
    {
        "key": "tur_beatriz",
        "username": "stu_tur_beatriz",
        "email": "beatriz.rocha@escola.example",
        "first_name": "Beatriz",
        "last_name": "Rocha",
        "course_code": "TUR",
        "student_number": "TUR25004",
        "class_group": "12TUR-B",
        "curricular_year": 3,
        "telephone": "910000104",
    },
    {
        "key": "inf_tiago",
        "username": "stu_inf_tiago",
        "email": "tiago.silva@escola.example",
        "first_name": "Tiago",
        "last_name": "Silva",
        "course_code": "INF",
        "student_number": "INF25001",
        "class_group": "12INF-A",
        "curricular_year": 3,
        "telephone": "910000201",
    },
    {
        "key": "inf_joana",
        "username": "stu_inf_joana",
        "email": "joana.ribeiro@escola.example",
        "first_name": "Joana",
        "last_name": "Ribeiro",
        "course_code": "INF",
        "student_number": "INF25002",
        "class_group": "12INF-A",
        "curricular_year": 3,
        "telephone": "910000202",
    },
    {
        "key": "inf_miguel",
        "username": "stu_inf_miguel",
        "email": "miguel.santos@escola.example",
        "first_name": "Miguel",
        "last_name": "Santos",
        "course_code": "INF",
        "student_number": "INF25003",
        "class_group": "12INF-B",
        "curricular_year": 3,
        "telephone": "910000203",
    },
    {
        "key": "inf_ines",
        "username": "stu_inf_ines",
        "email": "ines.pinto@escola.example",
        "first_name": "Ines",
        "last_name": "Pinto",
        "course_code": "INF",
        "student_number": "INF25004",
        "class_group": "12INF-B",
        "curricular_year": 3,
        "telephone": "910000204",
    },
    {
        "key": "mec_afonso",
        "username": "stu_mec_afonso",
        "email": "afonso.guerreiro@escola.example",
        "first_name": "Afonso",
        "last_name": "Guerreiro",
        "course_code": "MEC",
        "student_number": "MEC25001",
        "class_group": "12MEC-A",
        "curricular_year": 3,
        "telephone": "910000301",
    },
    {
        "key": "mec_lara",
        "username": "stu_mec_lara",
        "email": "lara.teixeira@escola.example",
        "first_name": "Lara",
        "last_name": "Teixeira",
        "course_code": "MEC",
        "student_number": "MEC25002",
        "class_group": "12MEC-A",
        "curricular_year": 3,
        "telephone": "910000302",
    },
    {
        "key": "mec_diogo",
        "username": "stu_mec_diogo",
        "email": "diogo.pires@escola.example",
        "first_name": "Diogo",
        "last_name": "Pires",
        "course_code": "MEC",
        "student_number": "MEC25003",
        "class_group": "12MEC-B",
        "curricular_year": 3,
        "telephone": "910000303",
    },
    {
        "key": "mec_clara",
        "username": "stu_mec_clara",
        "email": "clara.fonseca@escola.example",
        "first_name": "Clara",
        "last_name": "Fonseca",
        "course_code": "MEC",
        "student_number": "MEC25004",
        "class_group": "12MEC-B",
        "curricular_year": 3,
        "telephone": "910000304",
    },
    {
        "key": "mkt_catarina",
        "username": "stu_mkt_catarina",
        "email": "catarina.leal@escola.example",
        "first_name": "Catarina",
        "last_name": "Leal",
        "course_code": "MKT",
        "student_number": "MKT25001",
        "class_group": "12MKT-A",
        "curricular_year": 3,
        "telephone": "910000401",
    },
    {
        "key": "mkt_duarte",
        "username": "stu_mkt_duarte",
        "email": "duarte.nunes@escola.example",
        "first_name": "Duarte",
        "last_name": "Nunes",
        "course_code": "MKT",
        "student_number": "MKT25002",
        "class_group": "12MKT-A",
        "curricular_year": 3,
        "telephone": "910000402",
    },
    {
        "key": "mkt_matilde",
        "username": "stu_mkt_matilde",
        "email": "matilde.correia@escola.example",
        "first_name": "Matilde",
        "last_name": "Correia",
        "course_code": "MKT",
        "student_number": "MKT25003",
        "class_group": "12MKT-B",
        "curricular_year": 3,
        "telephone": "910000403",
    },
    {
        "key": "mkt_goncalo",
        "username": "stu_mkt_goncalo",
        "email": "goncalo.sousa@escola.example",
        "first_name": "Goncalo",
        "last_name": "Sousa",
        "course_code": "MKT",
        "student_number": "MKT25004",
        "class_group": "12MKT-B",
        "curricular_year": 3,
        "telephone": "910000404",
    },
]

PENDING_STUDENT_INVITES = [
    {
        "email": "pending.turismo.student@sigee.local",
        "course_code": "TUR",
        "created_by_email": DIRECTOR_TURISMO_EMAIL,
        "status": Invite.STATUS_PENDING,
    },
    {
        "email": "pending.informatica.student@sigee.local",
        "course_code": "INF",
        "created_by_email": DIRECTOR_INFORMATICA_EMAIL,
        "status": Invite.STATUS_PENDING,
    },
    {
        "email": "pending.mecanica.student@sigee.local",
        "course_code": "MEC",
        "created_by_email": DIRECTOR_MECANICA_EMAIL,
        "status": Invite.STATUS_PENDING,
    },
    {
        "email": "pending.marketing.student@sigee.local",
        "course_code": "MKT",
        "created_by_email": DIRECTOR_MARKETING_EMAIL,
        "status": Invite.STATUS_PENDING,
    },
]

PENDING_DIRECTOR_INVITES = [
    {
        "email": "future.turismo.director@sigee.local",
        "course_codes": ["TUR"],
        "created_by_email": SUPER_DIRECTOR_EMAIL,
        "status": Invite.STATUS_PENDING,
    },
    {
        "email": "future.mecanica.director@sigee.local",
        "course_codes": ["MEC"],
        "created_by_email": SUPER_DIRECTOR_EMAIL,
        "status": Invite.STATUS_PENDING,
    },
    {
        "email": "future.marketing.director@sigee.local",
        "course_codes": ["MKT"],
        "created_by_email": SUPER_DIRECTOR_EMAIL,
        "status": Invite.STATUS_PENDING,
    },
]

COMPANY_SPECS = [
    {
        "key": "hotel_atlantico",
        "username": "company_hotel_atlantico",
        "email": "hotel.atlantico@sigee.local",
        "nif": "509100101",
        "legal_name": "Hotel Atlantico",
        "trade_name": "Hotel Atlantico",
        "city": "Barreiro",
        "contact_name": "Marta Vieira",
        "contact_email": "marta.vieira@hotelatlantico.local",
        "contact_mobile": "910100101",
        "phone": "289100101",
        "course_codes": ["TUR"],
    },
    {
        "key": "agencia_serra",
        "username": "company_agencia_serra",
        "email": "agencia.serra@sigee.local",
        "nif": "509100102",
        "legal_name": "Agencia Serra",
        "trade_name": "Agencia Serra",
        "city": "Évora",
        "contact_name": "Luis Campos",
        "contact_email": "luis.monteiro@agenciaserra.local",
        "contact_mobile": "910100102",
        "phone": "282100102",
        "course_codes": ["TUR"],
    },
    {
        "key": "inovasoft",
        "username": "company_inovasoft",
        "email": "inovasoft@sigee.local",
        "nif": "509100201",
        "legal_name": "InovaSoft",
        "trade_name": "InovaSoft",
        "city": "Setúbal",
        "contact_name": "Rui Tavares",
        "contact_email": "rui.tavares@inovasoft.local",
        "contact_mobile": "910100201",
        "phone": "289100201",
        "course_codes": ["INF"],
    },
    {
        "key": "byterepair",
        "username": "company_byterepair",
        "email": "byterepair@sigee.local",
        "nif": "509100202",
        "legal_name": "ByteRepair",
        "trade_name": "ByteRepair",
        "city": "Viseu",
        "contact_name": "Sara Neves",
        "contact_email": "sara.neves@byterepair.local",
        "contact_mobile": "910100202",
        "phone": "282100202",
        "course_codes": ["INF"],
    },
    {
        "key": "auto_metal",
        "username": "company_auto_metal",
        "email": "auto.metal@sigee.local",
        "nif": "509100301",
        "legal_name": "Auto Metal",
        "trade_name": "Auto Metal",
        "city": "Évora",
        "contact_name": "Nuno Esteves",
        "contact_email": "nuno.esteves@autometal.local",
        "contact_mobile": "910100301",
        "phone": "282100301",
        "course_codes": ["MEC"],
    },
    {
        "key": "garagem_sul",
        "username": "company_garagem_sul",
        "email": "garagem.sul@sigee.local",
        "nif": "509100302",
        "legal_name": "Garagem Sul",
        "trade_name": "Garagem Sul",
        "city": "Leiria",
        "contact_name": "Helena Cruz",
        "contact_email": "helena.cruz@garagemsul.local",
        "contact_mobile": "910100302",
        "phone": "282100302",
        "course_codes": ["MEC"],
    },
    {
        "key": "pixel_lab",
        "username": "company_pixel_lab",
        "email": "pixel.lab@sigee.local",
        "nif": "509100401",
        "legal_name": "Pixel Lab",
        "trade_name": "Pixel Lab",
        "city": "Setúbal",
        "contact_name": "Rita Valente",
        "contact_email": "rita.valente@pixellab.local",
        "contact_mobile": "910100401",
        "phone": "289100401",
        "course_codes": ["MKT"],
    },
    {
        "key": "media_vision",
        "username": "company_media_vision",
        "email": "media.vision@sigee.local",
        "nif": "509100402",
        "legal_name": "Media Vision",
        "trade_name": "Media Vision",
        "city": "Viseu",
        "contact_name": "Paulo Moreira",
        "contact_email": "paulo.moreira@mediavision.local",
        "contact_mobile": "910100402",
        "phone": "282100402",
        "course_codes": ["MKT"],
    },
]

COMPANY_INVITATION_SPECS = [
    {
        "email": "hotel.atlantico@sigee.local",
        "accepted": True,
        "created_by_email": SUPER_DIRECTOR_EMAIL,
    },
    {
        "email": "inovasoft@sigee.local",
        "accepted": True,
        "created_by_email": SUPER_DIRECTOR_EMAIL,
    },
    {
        "email": "auto.metal@sigee.local",
        "accepted": True,
        "created_by_email": SUPER_DIRECTOR_EMAIL,
    },
    {
        "email": "pixel.lab@sigee.local",
        "accepted": True,
        "created_by_email": SUPER_DIRECTOR_EMAIL,
    },
    {
        "email": "new.company.pending@sigee.local",
        "accepted": False,
        "created_by_email": SUPER_DIRECTOR_EMAIL,
    },
]

INTERNSHIP_SPECS = [
    {
        "key": "tur_hotel_frontoffice",
        "company_key": "hotel_atlantico",
        "course_code": "TUR",
        "title": "Rececao e Operacao de Front Office",
        "description": "Apoio operacional em rececao, reservas e acolhimento de clientes.",
        "location": "Barreiro",
        "slots": 2,
        "required_total_minutes": 600,
        "status": Internship.STATUS_ACTIVE,
        "start_date": date(2026, 2, 2),
        "end_date": date(2026, 5, 29),
        "created_by_email": "hotel.atlantico@sigee.local",
        "approved_by_email": DIRECTOR_TURISMO_EMAIL,
    },
    {
        "key": "tur_hotel_events",
        "company_key": "hotel_atlantico",
        "course_code": "TUR",
        "title": "Eventos e Atendimento Turistico",
        "description": "Suporte a operacao de eventos, atendimento e logistica turistica.",
        "location": "Barreiro",
        "slots": 1,
        "required_total_minutes": 600,
        "status": Internship.STATUS_APPROVED,
        "start_date": date(2026, 3, 9),
        "end_date": date(2026, 6, 30),
        "created_by_email": "hotel.atlantico@sigee.local",
        "approved_by_email": DIRECTOR_TURISMO_EMAIL,
    },
    {
        "key": "tur_agencia_routes",
        "company_key": "agencia_serra",
        "course_code": "TUR",
        "title": "Assistencia a Programacao Turistica",
        "description": "Apoio ao desenho de roteiros, reservas e relacao com parceiros.",
        "location": "Évora",
        "slots": 2,
        "required_total_minutes": 600,
        "status": Internship.STATUS_APPROVED,
        "start_date": date(2026, 3, 16),
        "end_date": date(2026, 7, 15),
        "created_by_email": "agencia.serra@sigee.local",
        "approved_by_email": DIRECTOR_TURISMO_EMAIL,
    },
    {
        "key": "inf_inovasoft_dev",
        "company_key": "inovasoft",
        "course_code": "INF",
        "title": "Desenvolvimento Web Full Stack Junior",
        "description": "Apoio a equipa de desenvolvimento em frontend, APIs e testes.",
        "location": "Setúbal",
        "slots": 2,
        "required_total_minutes": 720,
        "status": Internship.STATUS_ACTIVE,
        "start_date": date(2026, 1, 19),
        "end_date": date(2026, 6, 19),
        "created_by_email": "inovasoft@sigee.local",
        "approved_by_email": DIRECTOR_INFORMATICA_EMAIL,
    },
    {
        "key": "inf_byterepair_support",
        "company_key": "byterepair",
        "course_code": "INF",
        "title": "Suporte Tecnico e Redes",
        "description": "Diagnostico, suporte onsite e manutencao basica de redes.",
        "location": "Viseu",
        "slots": 2,
        "required_total_minutes": 720,
        "status": Internship.STATUS_APPROVED,
        "start_date": date(2026, 3, 2),
        "end_date": date(2026, 7, 3),
        "created_by_email": "byterepair@sigee.local",
        "approved_by_email": DIRECTOR_INFORMATICA_EMAIL,
    },
    {
        "key": "mec_auto_metal_maintenance",
        "company_key": "auto_metal",
        "course_code": "MEC",
        "title": "Manutencao Automovel e Diagnostico",
        "description": "Apoio a manutencao preventiva, diagnostico mecanico e organizacao de oficina.",
        "location": "Évora",
        "slots": 2,
        "required_total_minutes": 700,
        "status": Internship.STATUS_ACTIVE,
        "start_date": date(2026, 2, 9),
        "end_date": date(2026, 6, 26),
        "created_by_email": "auto.metal@sigee.local",
        "approved_by_email": DIRECTOR_MECANICA_EMAIL,
    },
    {
        "key": "mec_garagem_sul_cad",
        "company_key": "garagem_sul",
        "course_code": "MEC",
        "title": "Apoio Tecnico de Oficina e CAD",
        "description": "Suporte a rececao tecnica, desenho basico e planeamento de intervencoes.",
        "location": "Leiria",
        "slots": 2,
        "required_total_minutes": 700,
        "status": Internship.STATUS_APPROVED,
        "start_date": date(2026, 3, 9),
        "end_date": date(2026, 7, 10),
        "created_by_email": "garagem.sul@sigee.local",
        "approved_by_email": DIRECTOR_MECANICA_EMAIL,
    },
    {
        "key": "mkt_pixel_lab_content",
        "company_key": "pixel_lab",
        "course_code": "MKT",
        "title": "Conteudos Digitais e Redes Sociais",
        "description": "Apoio a calendarios editoriais, criativos e acompanhamento de campanhas sociais.",
        "location": "Setúbal",
        "slots": 2,
        "required_total_minutes": 660,
        "status": Internship.STATUS_ACTIVE,
        "start_date": date(2026, 2, 16),
        "end_date": date(2026, 6, 19),
        "created_by_email": "pixel.lab@sigee.local",
        "approved_by_email": DIRECTOR_MARKETING_EMAIL,
    },
    {
        "key": "mkt_media_vision_campaigns",
        "company_key": "media_vision",
        "course_code": "MKT",
        "title": "Apoio a Campanhas e Analise Digital",
        "description": "Suporte a planeamento de campanhas, reporting e analise de desempenho.",
        "location": "Viseu",
        "slots": 2,
        "required_total_minutes": 660,
        "status": Internship.STATUS_APPROVED,
        "start_date": date(2026, 3, 2),
        "end_date": date(2026, 7, 3),
        "created_by_email": "media.vision@sigee.local",
        "approved_by_email": DIRECTOR_MARKETING_EMAIL,
    },
]

APPLICATION_SPECS = [
    {
        "student_key": "tur_mariana",
        "internship_key": "tur_hotel_frontoffice",
        "status": CandidateApplication.STATUS_SHORTLISTED,
    },
    {
        "student_key": "tur_ricardo",
        "internship_key": "tur_hotel_events",
        "status": CandidateApplication.STATUS_SHORTLISTED,
    },
    {
        "student_key": "tur_sofia",
        "internship_key": "tur_agencia_routes",
        "status": CandidateApplication.STATUS_APPLIED,
    },
    {
        "student_key": "tur_beatriz",
        "internship_key": "tur_hotel_frontoffice",
        "status": CandidateApplication.STATUS_REJECTED,
    },
    {
        "student_key": "inf_tiago",
        "internship_key": "inf_inovasoft_dev",
        "status": CandidateApplication.STATUS_SHORTLISTED,
    },
    {
        "student_key": "inf_joana",
        "internship_key": "inf_byterepair_support",
        "status": CandidateApplication.STATUS_SHORTLISTED,
    },
    {
        "student_key": "inf_miguel",
        "internship_key": "inf_inovasoft_dev",
        "status": CandidateApplication.STATUS_REJECTED,
    },
    {
        "student_key": "inf_ines",
        "internship_key": "inf_byterepair_support",
        "status": CandidateApplication.STATUS_WITHDRAWN,
    },
    {
        "student_key": "mec_afonso",
        "internship_key": "mec_auto_metal_maintenance",
        "status": CandidateApplication.STATUS_SHORTLISTED,
    },
    {
        "student_key": "mec_lara",
        "internship_key": "mec_garagem_sul_cad",
        "status": CandidateApplication.STATUS_SHORTLISTED,
    },
    {
        "student_key": "mec_diogo",
        "internship_key": "mec_auto_metal_maintenance",
        "status": CandidateApplication.STATUS_SHORTLISTED,
    },
    {
        "student_key": "mkt_catarina",
        "internship_key": "mkt_pixel_lab_content",
        "status": CandidateApplication.STATUS_SHORTLISTED,
    },
    {
        "student_key": "mkt_duarte",
        "internship_key": "mkt_media_vision_campaigns",
        "status": CandidateApplication.STATUS_APPLIED,
    },
    {
        "student_key": "mkt_matilde",
        "internship_key": "mkt_pixel_lab_content",
        "status": CandidateApplication.STATUS_SHORTLISTED,
    },
    {
        "student_key": "mkt_goncalo",
        "internship_key": "mkt_media_vision_campaigns",
        "status": CandidateApplication.STATUS_SHORTLISTED,
    },
]

ASSIGNMENT_SPECS = [
    {
        "student_key": "tur_mariana",
        "internship_key": "tur_hotel_frontoffice",
        "status": InternshipAssignment.STATUS_ACCEPTED,
        "proposed_by_email": DIRECTOR_TURISMO_EMAIL,
        "note": "Atribuicao aceite apos shortlist e validacao do hotel.",
    },
    {
        "student_key": "tur_ricardo",
        "internship_key": "tur_hotel_events",
        "status": InternshipAssignment.STATUS_PROPOSED,
        "proposed_by_email": DIRECTOR_TURISMO_EMAIL,
        "note": "Aguardar resposta do aluno para proposta de eventos.",
    },
    {
        "student_key": "inf_tiago",
        "internship_key": "inf_inovasoft_dev",
        "status": InternshipAssignment.STATUS_ACCEPTED,
        "proposed_by_email": DIRECTOR_INFORMATICA_EMAIL,
        "note": "Atribuicao aceite e em acompanhamento operacional.",
    },
    {
        "student_key": "inf_joana",
        "internship_key": "inf_byterepair_support",
        "status": InternshipAssignment.STATUS_ACCEPTED,
        "proposed_by_email": DIRECTOR_INFORMATICA_EMAIL,
        "note": "Atribuicao aceite com registos por rever e um rascunho em aberto.",
    },
    {
        "student_key": "mec_afonso",
        "internship_key": "mec_auto_metal_maintenance",
        "status": InternshipAssignment.STATUS_COMPLETED,
        "proposed_by_email": DIRECTOR_MECANICA_EMAIL,
        "note": "Estagio concluido com horas fechadas e avaliacao final pendente.",
    },
    {
        "student_key": "mec_lara",
        "internship_key": "mec_garagem_sul_cad",
        "status": InternshipAssignment.STATUS_PROPOSED,
        "proposed_by_email": DIRECTOR_MECANICA_EMAIL,
        "note": "Proposta enviada e a aguardar resposta da aluna.",
    },
    {
        "student_key": "mec_diogo",
        "internship_key": "mec_auto_metal_maintenance",
        "status": InternshipAssignment.STATUS_DECLINED,
        "proposed_by_email": DIRECTOR_MECANICA_EMAIL,
        "note": "Aluno recusou por incompatibilidade de deslocacao.",
    },
    {
        "student_key": "mkt_catarina",
        "internship_key": "mkt_pixel_lab_content",
        "status": InternshipAssignment.STATUS_ACCEPTED,
        "proposed_by_email": DIRECTOR_MARKETING_EMAIL,
        "note": "Atribuicao aceite mas sem registos submetidos ate ao momento.",
    },
    {
        "student_key": "mkt_goncalo",
        "internship_key": "mkt_media_vision_campaigns",
        "status": InternshipAssignment.STATUS_CANCELLED,
        "proposed_by_email": DIRECTOR_MARKETING_EMAIL,
        "note": "Atribuicao cancelada apos reorganizacao interna da empresa.",
    },
]

TIMESHEET_SPECS = [
    {
        "student_key": "tur_mariana",
        "internship_key": "tur_hotel_frontoffice",
        "date": date(2026, 2, 10),
        "start_time": time(9, 0),
        "end_time": time(12, 0),
        "break_minutes": 0,
        "status": TimesheetEntry.STATUS_APPROVED,
        "approved_by_email": DIRECTOR_TURISMO_EMAIL,
        "notes": "Rececao e check-in de grupos.",
    },
    {
        "student_key": "tur_mariana",
        "internship_key": "tur_hotel_frontoffice",
        "date": date(2026, 2, 17),
        "start_time": time(9, 0),
        "end_time": time(12, 0),
        "break_minutes": 0,
        "status": TimesheetEntry.STATUS_APPROVED,
        "approved_by_email": DIRECTOR_TURISMO_EMAIL,
        "notes": "Atualizacao de reservas e acolhimento.",
    },
    {
        "student_key": "tur_mariana",
        "internship_key": "tur_hotel_frontoffice",
        "date": date(2026, 2, 24),
        "start_time": time(9, 0),
        "end_time": time(12, 0),
        "break_minutes": 0,
        "status": TimesheetEntry.STATUS_APPROVED,
        "approved_by_email": DIRECTOR_TURISMO_EMAIL,
        "notes": "Apoio a clientes internacionais.",
    },
    {
        "student_key": "tur_mariana",
        "internship_key": "tur_hotel_frontoffice",
        "date": date(2026, 3, 3),
        "start_time": time(9, 0),
        "end_time": time(12, 0),
        "break_minutes": 0,
        "status": TimesheetEntry.STATUS_APPROVED,
        "approved_by_email": DIRECTOR_TURISMO_EMAIL,
        "notes": "Fecho de caixa e relatorio de ocupacao.",
    },
    {
        "student_key": "inf_tiago",
        "internship_key": "inf_inovasoft_dev",
        "date": date(2026, 2, 5),
        "start_time": time(9, 0),
        "end_time": time(13, 0),
        "break_minutes": 0,
        "status": TimesheetEntry.STATUS_APPROVED,
        "approved_by_email": DIRECTOR_INFORMATICA_EMAIL,
        "notes": "Implementacao de componentes frontend.",
    },
    {
        "student_key": "inf_tiago",
        "internship_key": "inf_inovasoft_dev",
        "date": date(2026, 2, 12),
        "start_time": time(9, 0),
        "end_time": time(12, 0),
        "break_minutes": 0,
        "status": TimesheetEntry.STATUS_SUBMITTED,
        "notes": "Correcao de bugs e testes de regressao.",
    },
    {
        "student_key": "inf_tiago",
        "internship_key": "inf_inovasoft_dev",
        "date": date(2026, 2, 19),
        "start_time": time(9, 0),
        "end_time": time(12, 30),
        "break_minutes": 0,
        "status": TimesheetEntry.STATUS_SUBMITTED,
        "notes": "Apoio a integracao de API externa.",
    },
    {
        "student_key": "inf_tiago",
        "internship_key": "inf_inovasoft_dev",
        "date": date(2026, 2, 26),
        "start_time": time(9, 0),
        "end_time": time(11, 0),
        "break_minutes": 0,
        "status": TimesheetEntry.STATUS_REJECTED,
        "approved_by_email": DIRECTOR_INFORMATICA_EMAIL,
        "rejection_reason": "Resumo insuficiente para validacao.",
        "notes": "Entrada com detalhe insuficiente no resumo.",
    },
    {
        "student_key": "inf_joana",
        "internship_key": "inf_byterepair_support",
        "date": date(2026, 3, 10),
        "start_time": time(9, 0),
        "end_time": time(12, 0),
        "break_minutes": 0,
        "status": TimesheetEntry.STATUS_SUBMITTED,
        "notes": "Configuracao de postos e apoio a tickets internos.",
    },
    {
        "student_key": "inf_joana",
        "internship_key": "inf_byterepair_support",
        "date": date(2026, 3, 17),
        "start_time": time(9, 30),
        "end_time": time(12, 30),
        "break_minutes": 0,
        "status": TimesheetEntry.STATUS_DRAFT,
        "notes": "Rascunho ainda por submeter para revisao.",
    },
    {
        "student_key": "mec_afonso",
        "internship_key": "mec_auto_metal_maintenance",
        "date": date(2026, 2, 18),
        "start_time": time(8, 30),
        "end_time": time(12, 30),
        "break_minutes": 0,
        "status": TimesheetEntry.STATUS_APPROVED,
        "approved_by_email": DIRECTOR_MECANICA_EMAIL,
        "notes": "Diagnostico mecanico e revisao de travoes.",
    },
    {
        "student_key": "mec_afonso",
        "internship_key": "mec_auto_metal_maintenance",
        "date": date(2026, 2, 25),
        "start_time": time(8, 30),
        "end_time": time(12, 30),
        "break_minutes": 0,
        "status": TimesheetEntry.STATUS_APPROVED,
        "approved_by_email": DIRECTOR_MECANICA_EMAIL,
        "notes": "Manutencao preventiva e organizacao de oficina.",
    },
    {
        "student_key": "mec_afonso",
        "internship_key": "mec_auto_metal_maintenance",
        "date": date(2026, 3, 4),
        "start_time": time(8, 30),
        "end_time": time(12, 30),
        "break_minutes": 0,
        "status": TimesheetEntry.STATUS_APPROVED,
        "approved_by_email": DIRECTOR_MECANICA_EMAIL,
        "notes": "Substituicao de componentes e teste final.",
    },
]


@dataclass
class Counter:
    created: int = 0
    updated: int = 0

    def track(self, created: bool) -> None:
        if created:
            self.created += 1
        else:
            self.updated += 1


def _seed_at(days: int = 0, hours: int = 0) -> datetime:
    return SEED_BASE_AT + timedelta(days=days, hours=hours)


def _stable_token_hash(key: str) -> str:
    return Invite.hash_token(f"sigee-dev-seed::{key}")


def _minute_delta(start: time, end: time, break_minutes: int) -> int:
    start_dt = datetime.combine(date(2026, 1, 1), start)
    end_dt = datetime.combine(date(2026, 1, 1), end)
    return max(int((end_dt - start_dt).total_seconds() // 60) - int(break_minutes or 0), 0)


def _full_name(first_name: str, last_name: str) -> str:
    return f"{first_name} {last_name}".strip()


def _ensure_user(*, email: str, username: str, role: str, first_name: str = "", last_name: str = ""):
    user = User.objects.filter(email__iexact=email).first()
    created = user is None
    if created:
        user = User.objects.create_user(
            username=username,
            email=email,
            password=DEV_PASSWORD,
            role=role,
            first_name=first_name,
            last_name=last_name,
        )
        return user, True

    dirty_fields: list[str] = []
    if user.username != username:
        user.username = username
        dirty_fields.append("username")
    if user.role != role:
        user.role = role
        dirty_fields.append("role")
    if user.first_name != first_name:
        user.first_name = first_name
        dirty_fields.append("first_name")
    if user.last_name != last_name:
        user.last_name = last_name
        dirty_fields.append("last_name")
    if not user.is_active:
        user.is_active = True
        dirty_fields.append("is_active")
    if dirty_fields:
        user.save(update_fields=dirty_fields)
    if not user.check_password(DEV_PASSWORD):
        user.set_password(DEV_PASSWORD)
        user.save(update_fields=["password"])
    return user, False


def _ensure_school_year(*, actor):
    school_year, created = SchoolYear.objects.get_or_create(
        code=ACTIVE_SCHOOL_YEAR_CODE,
        defaults={
            "starts_on": ACTIVE_SCHOOL_YEAR_START,
            "ends_on": ACTIVE_SCHOOL_YEAR_END,
            "status": SchoolYear.STATUS_PLANNED,
        },
    )
    dirty_fields: list[str] = []
    if school_year.starts_on != ACTIVE_SCHOOL_YEAR_START:
        school_year.starts_on = ACTIVE_SCHOOL_YEAR_START
        dirty_fields.append("starts_on")
    if school_year.ends_on != ACTIVE_SCHOOL_YEAR_END:
        school_year.ends_on = ACTIVE_SCHOOL_YEAR_END
        dirty_fields.append("ends_on")
    if dirty_fields:
        school_year.save(update_fields=dirty_fields)
    if school_year.status != SchoolYear.STATUS_ACTIVE:
        activate_school_year(school_year, actor=actor)
    return SchoolYear.objects.get(pk=school_year.pk), created


def _ensure_course(*, code: str, name: str):
    course = Course.objects.filter(code=code).first() or Course.objects.filter(name__iexact=name).first()
    created = course is None
    if created:
        course = Course.objects.create(code=code, name=name, active=True)
        return course, True
    dirty_fields: list[str] = []
    if course.code != code:
        course.code = code
        dirty_fields.append("code")
    if course.name != name:
        course.name = name
        dirty_fields.append("name")
    if not course.active:
        course.active = True
        dirty_fields.append("active")
    if dirty_fields:
        course.save(update_fields=dirty_fields)
    return course, False


def _ensure_course_requirement(*, course: Course, required_minutes: int):
    requirement, created = CourseYearRequirement.objects.update_or_create(
        course=course,
        academic_year=ACTIVE_SCHOOL_YEAR_CODE,
        defaults={
            "required_minutes": required_minutes,
            "active": True,
        },
    )
    return requirement, created


def _ensure_consent_document(*, spec: dict):
    """Idempotently materialise a dev consent document.

    Keyed on ``(code, version)`` so re-running the seed never duplicates a row.
    When the exact version already exists we leave it untouched — we do not
    re-save it, so manually edited rows (e.g. a deactivated version) keep their
    state and other versions are never deactivated by the model's save hook.
    """
    document, created = ConsentDocument.objects.get_or_create(
        code=spec["code"],
        version=spec["version"],
        defaults={
            "title": spec["title"],
            "description": spec.get("description", ""),
            "content": spec["content"],
            "applies_to_roles": list(spec["applies_to_roles"]),
            "is_active": spec["is_active"],
            "is_required": spec["is_required"],
        },
    )
    return document, created


def _ensure_director_scope(*, director_user, course: Course, school_year: SchoolYear, super_director):
    director_profile, _ = DirectorProfile.objects.get_or_create(user=director_user)
    SchoolResponsibility.objects.update_or_create(
        user=director_user,
        responsibility=SchoolResponsibility.RESPONSIBILITY_DIRECTOR,
        defaults={"is_active": True},
    )
    DirectorCourse.objects.update_or_create(
        director=director_profile,
        course=course,
        school_year=school_year,
        defaults={"is_active": True},
    )

    group_name = f"Coordenação {course.code}"
    group = OperationalGroup.objects.filter(group_courses__course=course, is_active=True).first()
    if group is None:
        group = OperationalGroup.objects.create(
            name=group_name,
            description=f"Área de coordenação de {course.name}",
            is_active=True,
        )
    dirty_fields: list[str] = []
    if not group.is_active:
        group.is_active = True
        dirty_fields.append("is_active")
    if (group.description or "") != f"Área de coordenação de {course.name}":
        group.description = f"Área de coordenação de {course.name}"
        dirty_fields.append("description")
    if dirty_fields:
        group.save(update_fields=dirty_fields)

    OperationalGroupMembership.objects.get_or_create(
        group=group,
        user=director_user,
        role_in_group=OperationalGroupMembership.ROLE_DIRECTOR,
    )
    OperationalGroupMembership.objects.get_or_create(
        group=group,
        user=super_director,
        role_in_group=OperationalGroupMembership.ROLE_SUPERVISOR,
    )
    OperationalGroupCourse.objects.get_or_create(group=group, course=course)
    return group


def _ensure_school_responsibility(*, user, responsibility: str, is_active: bool = True):
    SchoolResponsibility.objects.update_or_create(
        user=user,
        responsibility=responsibility,
        defaults={"is_active": is_active},
    )


def _ensure_supervisor_scope(*, supervisor_user, course: Course, school_year: SchoolYear):
    _ensure_school_responsibility(
        user=supervisor_user,
        responsibility=SchoolResponsibility.RESPONSIBILITY_SUPER_DIRECTOR,
    )
    del school_year
    group_name = f"Coordenação {course.code}"
    group = OperationalGroup.objects.filter(group_courses__course=course, is_active=True).first()
    if not group:
        group = OperationalGroup.objects.create(
            name=group_name,
            description=f"Área de coordenação de {course.name}",
            is_active=True,
        )
    OperationalGroupMembership.objects.get_or_create(
        group=group,
        user=supervisor_user,
        role_in_group=OperationalGroupMembership.ROLE_SUPERVISOR,
    )
    OperationalGroupCourse.objects.get_or_create(group=group, course=course)
    return group


def _ensure_student(*, spec: dict, course: Course, school_year: SchoolYear, required_minutes: int):
    user, created_user = _ensure_user(
        email=spec["email"],
        username=spec["username"],
        role="student",
        first_name=spec["first_name"],
        last_name=spec["last_name"],
    )
    profile, created_profile = StudentProfile.objects.get_or_create(user=user)
    dirty_profile_fields: list[str] = []
    profile_values = {
        "course": course,
        "curso": course.name,
        "student_number": spec["student_number"],
        "ano": spec["curricular_year"],
        "telefone": spec["telephone"],
        "class_group": spec["class_group"],
        "school_year": school_year.code,
    }
    for field, value in profile_values.items():
        if getattr(profile, field) != value:
            setattr(profile, field, value)
            dirty_profile_fields.append(field)
    if dirty_profile_fields:
        profile.save(update_fields=dirty_profile_fields)

    StudentDetails.objects.update_or_create(
        profile=profile,
        defaults={
            "full_name": _full_name(spec["first_name"], spec["last_name"]),
            "student_number": spec["student_number"],
            "nif": f"23{spec['student_number'][-7:]}",
            "telefone": spec["telephone"],
            "morada": f"Rua Dev {spec['student_number'][-2:]}",
            "curso": course.name,
        },
    )

    enrollment, created_enrollment = StudentEnrollment.objects.update_or_create(
        student_profile=profile,
        school_year=school_year,
        defaults={
            "course": course,
            "class_group": spec["class_group"],
            "curricular_year": spec["curricular_year"],
            "required_total_minutes": required_minutes,
            "status": StudentEnrollment.STATUS_ENROLLED,
        },
    )
    return {
        "user": user,
        "profile": profile,
        "enrollment": enrollment,
        "created_user": created_user,
        "created_profile": created_profile,
        "created_enrollment": created_enrollment,
    }


def _ensure_company(*, spec: dict, school_year: SchoolYear, courses_by_code: dict[str, Course], actor):
    user, created_user = _ensure_user(
        email=spec["email"],
        username=spec["username"],
        role="company",
    )
    company = CompanyProfile.objects.filter(user=user).first()
    created_company = company is None
    if created_company:
        company = CompanyProfile.objects.create(
            user=user,
            nif=spec["nif"],
            legal_name=spec["legal_name"],
            trade_name=spec["trade_name"],
            nome_empresa=spec["trade_name"],
            email=spec["email"],
            company_email=spec["email"],
            phone=spec["phone"],
            mobile=spec["contact_mobile"],
            website=f"https://{spec['key']}.local",
            address_line=f"Parque Empresarial {spec['city']}",
            postal_code="8000-000",
            city=spec["city"],
            description=f"Empresa seed SIGEE para {spec['trade_name']}.",
            contact_name=spec["contact_name"],
            contact_role="Responsavel RH",
            contact_email=spec["contact_email"],
            contact_mobile=spec["contact_mobile"],
            status=CompanyProfile.STATUS_APPROVED,
            activation_status=CompanyProfile.ACTIVATION_ACTIVE,
            approved_at=_seed_at(days=-40),
            approved_by=actor,
        )
    else:
        dirty_fields: list[str] = []
        defaults = {
            "nif": spec["nif"],
            "legal_name": spec["legal_name"],
            "trade_name": spec["trade_name"],
            "nome_empresa": spec["trade_name"],
            "email": spec["email"],
            "company_email": spec["email"],
            "phone": spec["phone"],
            "mobile": spec["contact_mobile"],
            "website": f"https://{spec['key']}.local",
            "address_line": f"Parque Empresarial {spec['city']}",
            "postal_code": "8000-000",
            "city": spec["city"],
            "description": f"Empresa seed SIGEE para {spec['trade_name']}.",
            "contact_name": spec["contact_name"],
            "contact_role": "Responsavel RH",
            "contact_email": spec["contact_email"],
            "contact_mobile": spec["contact_mobile"],
            "status": CompanyProfile.STATUS_APPROVED,
            "activation_status": CompanyProfile.ACTIVATION_ACTIVE,
            "approved_by": actor,
        }
        for field, value in defaults.items():
            if getattr(company, field) != value:
                setattr(company, field, value)
                dirty_fields.append(field)
        if company.approved_at is None:
            company.approved_at = _seed_at(days=-40)
            dirty_fields.append("approved_at")
        if dirty_fields:
            company.save(update_fields=dirty_fields)

    activation, _ = activate_company_for_school_year(company=company, school_year=school_year, actor=actor)
    write_company_course_scopes(
        company=company,
        school_year=school_year,
        replace=True,
        updates=[
            {"course": courses_by_code[course_code], "is_active": True, "notes": "SIGEE dev seed scope"}
            for course_code in spec["course_codes"]
        ],
    )
    return {
        "user": user,
        "company": company,
        "activation": activation,
        "created_user": created_user,
        "created_company": created_company,
    }


def _ensure_invitation(*, email: str, accepted: bool, created_by):
    invitation = Invitation.objects.filter(email__iexact=email, target_role="company").order_by("created_at").first()
    created = invitation is None
    if created:
        invitation = Invitation.objects.create(
            email=email,
            role="company",
            target_role="company",
            accepted=accepted,
            created_by=created_by,
            expires_at=_seed_at(days=7 if not accepted else 30),
        )
        return invitation, True

    dirty_fields: list[str] = []
    if invitation.role != "company":
        invitation.role = "company"
        dirty_fields.append("role")
    if invitation.target_role != "company":
        invitation.target_role = "company"
        dirty_fields.append("target_role")
    if invitation.accepted != accepted:
        invitation.accepted = accepted
        dirty_fields.append("accepted")
    expires_at = _seed_at(days=7 if not accepted else 30)
    if not invitation.expires_at or invitation.expires_at.date() != expires_at.date():
        invitation.expires_at = expires_at
        dirty_fields.append("expires_at")
    if invitation.created_by_id != getattr(created_by, "id", None):
        invitation.created_by = created_by
        dirty_fields.append("created_by")
    if dirty_fields:
        invitation.save(update_fields=dirty_fields)
    return invitation, False


def _ensure_student_invite(
    *,
    email: str,
    scope_course: Course,
    created_by,
    status_value: str,
    accepted_by=None,
):
    invite = Invite.objects.filter(
        email_normalized=email.lower(),
        target_role="student",
        scope_course=scope_course,
        scope_school_year=ACTIVE_SCHOOL_YEAR_CODE,
    ).order_by("-created_at").first()
    created = invite is None
    defaults = {
        "email": email.lower(),
        "email_normalized": email.lower(),
        "role": "student",
        "target_role": "student",
        "status": status_value,
        "token_hash": _stable_token_hash(f"student::{scope_course.code}::{email.lower()}"),
        "expires_at": _seed_at(days=7),
        "scope_course": scope_course,
        "scope_school_year": ACTIVE_SCHOOL_YEAR_CODE,
        "created_by": created_by,
        "sent_at": _seed_at(days=-35),
        "meta": {"course_id": str(scope_course.id), "school_year": ACTIVE_SCHOOL_YEAR_CODE},
    }
    if created:
        invite = Invite.objects.create(**defaults)
    else:
        dirty_fields: list[str] = []
        for field, value in defaults.items():
            current = getattr(invite, field)
            if current != value:
                setattr(invite, field, value)
                dirty_fields.append(field)
        if dirty_fields:
            invite.save(update_fields=dirty_fields)

    accepted_at = None
    accepted_by_id = None
    if status_value == Invite.STATUS_ACCEPTED:
        accepted_at = _seed_at(days=-30)
        accepted_by_id = getattr(accepted_by, "id", None)
    dirty_fields = []
    if invite.accepted_at != accepted_at:
        invite.accepted_at = accepted_at
        dirty_fields.append("accepted_at")
    if invite.accepted_by_id != accepted_by_id:
        invite.accepted_by = accepted_by if accepted_by_id else None
        dirty_fields.append("accepted_by")
    if dirty_fields:
        invite.save(update_fields=dirty_fields)
    return invite, created


def _ensure_director_invite(*, email: str, course_codes: Iterable[str], courses_by_code: dict[str, Course], created_by, status_value: str):
    invite = Invite.objects.filter(
        email_normalized=email.lower(),
        target_role="course_director",
        scope_course__isnull=True,
        scope_school_year="",
    ).order_by("-created_at").first()
    created = invite is None
    if created:
        invite = Invite.objects.create(
            email=email.lower(),
            email_normalized=email.lower(),
            role="director",
            target_role="course_director",
            status=status_value,
            token_hash=_stable_token_hash(f"director::{email.lower()}"),
            expires_at=_seed_at(days=7),
            created_by=created_by,
            sent_at=_seed_at(days=-10),
        )
    else:
        dirty_fields: list[str] = []
        desired = {
            "email": email.lower(),
            "email_normalized": email.lower(),
            "role": "director",
            "target_role": "course_director",
            "status": status_value,
            "token_hash": _stable_token_hash(f"director::{email.lower()}"),
            "expires_at": _seed_at(days=7),
            "created_by": created_by,
            "sent_at": _seed_at(days=-10),
        }
        for field, value in desired.items():
            if getattr(invite, field) != value:
                setattr(invite, field, value)
                dirty_fields.append(field)
        if dirty_fields:
            invite.save(update_fields=dirty_fields)

    existing_ids = set(invite.invite_courses.values_list("course_id", flat=True))
    target_ids = {courses_by_code[code].id for code in course_codes}
    for course_code in course_codes:
        invite.invite_courses.get_or_create(course=courses_by_code[course_code])
    if existing_ids - target_ids:
        invite.invite_courses.exclude(course_id__in=target_ids).delete()
    return invite, created


def _ensure_internship_state(*, internship: Internship, desired_status: str, created_by, approved_by):
    if internship.status == desired_status:
        return

    if internship.status == Internship.STATUS_DRAFT and desired_status in {Internship.STATUS_APPROVED, Internship.STATUS_ACTIVE}:
        internship.mark_submitted(created_by)
        internship.save()
    if internship.status == Internship.STATUS_SUBMITTED and desired_status in {Internship.STATUS_APPROVED, Internship.STATUS_ACTIVE}:
        internship.mark_approved(approved_by)
        internship.save()
    if internship.status == Internship.STATUS_APPROVED and desired_status == Internship.STATUS_ACTIVE:
        internship.mark_active(approved_by)
        internship.save()
    if internship.status != desired_status:
        internship.status = desired_status
        if desired_status == Internship.STATUS_APPROVED and internship.approved_at is None:
            internship.approved_at = _seed_at(days=-32)
            internship.reviewed_at = internship.approved_at
        if desired_status == Internship.STATUS_ACTIVE and internship.activated_at is None:
            internship.activated_at = _seed_at(days=-30)
        internship.updated_by = approved_by
        internship.save(update_fields=["status", "approved_at", "reviewed_at", "activated_at", "updated_by"])


def _ensure_internship(*, spec: dict, school_year: SchoolYear, companies_by_key: dict, courses_by_code: dict[str, Course], users_by_email: dict[str, User]):
    company = companies_by_key[spec["company_key"]]["company"]
    course = courses_by_code[spec["course_code"]]
    internship = Internship.objects.filter(
        company=company,
        course=course,
        school_year=school_year,
        title=spec["title"],
    ).first()
    created = internship is None
    created_by = users_by_email[spec["created_by_email"]]
    approved_by = users_by_email[spec["approved_by_email"]]
    defaults = {
        "description": spec["description"],
        "location": spec["location"],
        "start_date": spec["start_date"],
        "end_date": spec["end_date"],
        "schedule": "09:00-12:00 / 13:00-17:00",
        "suggested_start_date": spec["start_date"],
        "suggested_end_date": spec["end_date"],
        "suggested_weekdays": [1, 2, 3, 4, 5],
        "suggested_time_start": time(9, 0),
        "suggested_time_end": time(17, 0),
        "suggested_break_minutes": 60,
        "suggested_total_minutes": spec["required_total_minutes"],
        "suggested_daily_minutes": 420,
        "required_total_minutes": spec["required_total_minutes"],
        "planned_start_date": spec["start_date"],
        "proposed_start_date": spec["start_date"],
        "proposed_end_date": spec["end_date"],
        "proposed_weekdays": [1, 2, 3, 4, 5],
        "proposed_time_start": time(9, 0),
        "proposed_time_end": time(17, 0),
        "proposed_break_minutes": 60,
        "proposed_total_minutes": spec["required_total_minutes"],
        "final_start_date": spec["start_date"],
        "final_end_date": spec["end_date"],
        "final_weekdays": [1, 2, 3, 4, 5],
        "final_time_start": time(9, 0),
        "final_time_end": time(17, 0),
        "final_break_minutes": 60,
        "final_total_minutes": spec["required_total_minutes"],
        "created_by": created_by,
        "updated_by": approved_by,
        "slots": spec["slots"],
        "course_review_required": False,
        "required_skills": "Comunicacao e responsabilidade" if course.code == "TUR" else "Python, SQL e Git",
    }
    if created:
        internship = Internship.objects.create(
            company=company,
            course=course,
            school_year=school_year,
            title=spec["title"],
            status=Internship.STATUS_DRAFT,
            **defaults,
        )
    else:
        dirty_fields: list[str] = []
        for field, value in defaults.items():
            if getattr(internship, field) != value:
                setattr(internship, field, value)
                dirty_fields.append(field)
        if internship.school_year_id != school_year.id:
            internship.school_year = school_year
            dirty_fields.append("school_year")
        if dirty_fields:
            internship.save(update_fields=dirty_fields)

    _ensure_internship_state(
        internship=internship,
        desired_status=spec["status"],
        created_by=created_by,
        approved_by=approved_by,
    )
    internship.refresh_from_db()
    return internship, created


def _ensure_application(*, student, internship, school_year: SchoolYear, status_value: str):
    application, created = CandidateApplication.objects.update_or_create(
        student=student,
        internship_offer=internship,
        school_year=school_year,
        defaults={"status": status_value},
    )
    return application, created


def _ensure_assignment(*, student_info: dict, internship: Internship, status_value: str, proposed_by, note: str):
    enrollment = student_info["enrollment"]
    assignment = InternshipAssignment.objects.filter(internship=internship, enrollment=enrollment).first()
    created = assignment is None
    if created:
        assignment = InternshipAssignment.objects.create(
            internship=internship,
            enrollment=enrollment,
            status=status_value,
            proposed_by=proposed_by,
            proposed_at=_seed_at(days=-25),
            note=note,
        )
    else:
        dirty_fields: list[str] = []
        desired = {
            "status": status_value,
            "proposed_by": proposed_by,
            "note": note,
        }
        for field, value in desired.items():
            if getattr(assignment, field) != value:
                setattr(assignment, field, value)
                dirty_fields.append(field)
        if dirty_fields:
            assignment.save(update_fields=dirty_fields)
    responded_at = _seed_at(days=-23) if status_value != InternshipAssignment.STATUS_PROPOSED else None
    if assignment.responded_at != responded_at:
        assignment.responded_at = responded_at
        assignment.save(update_fields=["responded_at"])
    return assignment, created


def _ensure_timesheet(*, student, internship: Internship, spec: dict, approved_by_lookup: dict[str, User]):
    total_minutes = _minute_delta(spec["start_time"], spec["end_time"], spec["break_minutes"])
    entry, created = TimesheetEntry.objects.get_or_create(
        internship=internship,
        student=student,
        date=spec["date"],
        defaults={
            "academic_year": ACTIVE_SCHOOL_YEAR_CODE,
            "start_time": spec["start_time"],
            "end_time": spec["end_time"],
            "break_minutes": spec["break_minutes"],
            "total_minutes": total_minutes,
            "notes": spec.get("notes", ""),
            "status": spec["status"],
            "created_by": student,
            "updated_by": student,
            "source": TimesheetEntry.SOURCE_STUDENT,
        },
    )
    approved_by = approved_by_lookup.get(spec.get("approved_by_email", ""))
    submitted_at = _seed_at(days=-20) if spec["status"] in {TimesheetEntry.STATUS_SUBMITTED, TimesheetEntry.STATUS_APPROVED, TimesheetEntry.STATUS_REJECTED} else None
    approved_at = _seed_at(days=-18) if spec["status"] == TimesheetEntry.STATUS_APPROVED else None
    rejection_reason = spec.get("rejection_reason", "") if spec["status"] == TimesheetEntry.STATUS_REJECTED else ""
    updated_fields: list[str] = []
    desired = {
        "academic_year": ACTIVE_SCHOOL_YEAR_CODE,
        "start_time": spec["start_time"],
        "end_time": spec["end_time"],
        "break_minutes": spec["break_minutes"],
        "total_minutes": total_minutes,
        "notes": spec.get("notes", ""),
        "status": spec["status"],
        "submitted_at": submitted_at,
        "approved_at": approved_at,
        "approved_by": approved_by,
        "rejection_reason": rejection_reason,
        "created_by": student,
        "updated_by": approved_by or student,
        "source": TimesheetEntry.SOURCE_STUDENT,
    }
    for field, value in desired.items():
        if getattr(entry, field) != value:
            setattr(entry, field, value)
            updated_fields.append(field)
    if updated_fields:
        entry.save(update_fields=updated_fields)
    return entry, created


def seed_dev_operational_data():
    counters = {
        "school_years": Counter(),
        "users": Counter(),
        "students": Counter(),
        "companies": Counter(),
        "internships": Counter(),
        "applications": Counter(),
        "assignments": Counter(),
        "timesheets": Counter(),
        "invites": Counter(),
        "consent_documents": Counter(),
    }

    with transaction.atomic():
        users_by_email: dict[str, User] = {}
        courses_by_code: dict[str, Course] = {}
        companies_by_key = {}
        students_by_key = {}
        internships_by_key = {}

        super_director, created = _ensure_user(
            email=SUPER_DIRECTOR_EMAIL,
            username="super_director_seed",
            role="super_director",
            first_name="Super",
            last_name="Director",
        )
        users_by_email[SUPER_DIRECTOR_EMAIL] = super_director
        counters["users"].track(created)
        _ensure_school_responsibility(
            user=super_director,
            responsibility=SchoolResponsibility.RESPONSIBILITY_SUPER_DIRECTOR,
        )

        school_year, created = _ensure_school_year(actor=super_director)
        counters["school_years"].track(created)

        for course_spec in COURSE_SPECS:
            course, created = _ensure_course(code=course_spec["code"], name=course_spec["name"])
            courses_by_code[course.code] = course
            _ensure_course_requirement(course=course, required_minutes=course_spec["required_minutes"])

        for director_spec in DIRECTOR_SPECS:
            director_user, created = _ensure_user(
                email=director_spec["email"],
                username=director_spec["username"],
                role="director",
                first_name=director_spec["first_name"],
                last_name=director_spec["last_name"],
            )
            users_by_email[director_user.email] = director_user
            counters["users"].track(created)
            _ensure_director_scope(
                director_user=director_user,
                course=courses_by_code[director_spec["course_code"]],
                school_year=school_year,
                super_director=super_director,
            )

        dual_ctx_user, created = _ensure_user(
            email=DUAL_CONTEXT_SUPER_DIRECTOR_EMAIL,
            username="super_diretor2_seed",
            role="super_director",
            first_name="Super",
            last_name="Diretor2",
        )
        users_by_email[DUAL_CONTEXT_SUPER_DIRECTOR_EMAIL] = dual_ctx_user
        counters["users"].track(created)
        _ensure_school_responsibility(
            user=dual_ctx_user,
            responsibility=SchoolResponsibility.RESPONSIBILITY_SUPER_DIRECTOR,
        )
        _ensure_school_responsibility(
            user=dual_ctx_user,
            responsibility=SchoolResponsibility.RESPONSIBILITY_DIRECTOR,
        )
        _ensure_director_scope(
            director_user=dual_ctx_user,
            course=courses_by_code["INF"],
            school_year=school_year,
            super_director=super_director,
        )
        for course in courses_by_code.values():
            _ensure_supervisor_scope(
                supervisor_user=dual_ctx_user,
                course=course,
                school_year=school_year,
            )

        for spec in STUDENT_SPECS:
            course = courses_by_code[spec["course_code"]]
            required_minutes = next(item["required_minutes"] for item in COURSE_SPECS if item["code"] == spec["course_code"])
            student_info = _ensure_student(
                spec=spec,
                course=course,
                school_year=school_year,
                required_minutes=required_minutes,
            )
            users_by_email[spec["email"]] = student_info["user"]
            students_by_key[spec["key"]] = student_info
            counters["users"].track(student_info["created_user"])
            counters["students"].track(student_info["created_enrollment"])

        for company_spec in COMPANY_SPECS:
            company_info = _ensure_company(
                spec=company_spec,
                school_year=school_year,
                courses_by_code=courses_by_code,
                actor=super_director,
            )
            users_by_email[company_spec["email"]] = company_info["user"]
            companies_by_key[company_spec["key"]] = company_info
            counters["users"].track(company_info["created_user"])
            counters["companies"].track(company_info["created_company"])

        for company_invitation_spec in COMPANY_INVITATION_SPECS:
            _, created = _ensure_invitation(
                email=company_invitation_spec["email"],
                accepted=company_invitation_spec["accepted"],
                created_by=users_by_email[company_invitation_spec["created_by_email"]],
            )
            counters["invites"].track(created)

        for student_spec in STUDENT_SPECS:
            course = courses_by_code[student_spec["course_code"]]
            _, created = _ensure_student_invite(
                email=student_spec["email"],
                scope_course=course,
                created_by=users_by_email[COURSE_DIRECTOR_EMAILS[student_spec["course_code"]]],
                status_value=Invite.STATUS_ACCEPTED,
                accepted_by=students_by_key[student_spec["key"]]["user"],
            )
            counters["invites"].track(created)

        for invite_spec in PENDING_STUDENT_INVITES:
            _, created = _ensure_student_invite(
                email=invite_spec["email"],
                scope_course=courses_by_code[invite_spec["course_code"]],
                created_by=users_by_email[invite_spec["created_by_email"]],
                status_value=invite_spec["status"],
            )
            counters["invites"].track(created)

        for invite_spec in PENDING_DIRECTOR_INVITES:
            _, created = _ensure_director_invite(
                email=invite_spec["email"],
                course_codes=invite_spec["course_codes"],
                courses_by_code=courses_by_code,
                created_by=users_by_email[invite_spec["created_by_email"]],
                status_value=invite_spec["status"],
            )
            counters["invites"].track(created)

        for internship_spec in INTERNSHIP_SPECS:
            internship, created = _ensure_internship(
                spec=internship_spec,
                school_year=school_year,
                companies_by_key=companies_by_key,
                courses_by_code=courses_by_code,
                users_by_email=users_by_email,
            )
            internships_by_key[internship_spec["key"]] = internship
            counters["internships"].track(created)

        for application_spec in APPLICATION_SPECS:
            _, created = _ensure_application(
                student=students_by_key[application_spec["student_key"]]["user"],
                internship=internships_by_key[application_spec["internship_key"]],
                school_year=school_year,
                status_value=application_spec["status"],
            )
            counters["applications"].track(created)

        for assignment_spec in ASSIGNMENT_SPECS:
            _, created = _ensure_assignment(
                student_info=students_by_key[assignment_spec["student_key"]],
                internship=internships_by_key[assignment_spec["internship_key"]],
                status_value=assignment_spec["status"],
                proposed_by=users_by_email[assignment_spec["proposed_by_email"]],
                note=assignment_spec["note"],
            )
            counters["assignments"].track(created)

        for timesheet_spec in TIMESHEET_SPECS:
            _, created = _ensure_timesheet(
                student=students_by_key[timesheet_spec["student_key"]]["user"],
                internship=internships_by_key[timesheet_spec["internship_key"]],
                spec=timesheet_spec,
                approved_by_lookup=users_by_email,
            )
            counters["timesheets"].track(created)

        # Dev-only consent documents (never created by migrations). Lets us
        # exercise the adult blocking modal and the student documental section.
        for consent_spec in CONSENT_DOCUMENT_SPECS:
            _, created = _ensure_consent_document(spec=consent_spec)
            counters["consent_documents"].track(created)

    return {
        "default_password": DEV_PASSWORD,
        "school_year_code": ACTIVE_SCHOOL_YEAR_CODE,
        "users": {
            "super_director": {"email": SUPER_DIRECTOR_EMAIL, "password": DEV_PASSWORD},
            "dual_context_super_director": {"email": DUAL_CONTEXT_SUPER_DIRECTOR_EMAIL, "password": DEV_PASSWORD},
            "director_turismo": {"email": DIRECTOR_TURISMO_EMAIL, "password": DEV_PASSWORD},
            "director_informatica": {"email": DIRECTOR_INFORMATICA_EMAIL, "password": DEV_PASSWORD},
            "director_mecanica": {"email": DIRECTOR_MECANICA_EMAIL, "password": DEV_PASSWORD},
            "director_marketing": {"email": DIRECTOR_MARKETING_EMAIL, "password": DEV_PASSWORD},
            "students": [{"email": spec["email"], "password": DEV_PASSWORD} for spec in STUDENT_SPECS],
        },
        "counters": counters,
    }
