from django.conf import settings
from django.db import transaction

from users.models import Course


DEFAULT_COURSES = [
    # TECH / IT
    "Técnico/a de Gestão e Programação de Sistemas Informáticos",
    "Programador/a de Informática",
    "Técnico/a de Informática – Instalação e Gestão de Redes",
    "Técnico/a de Multimédia",
    "Técnico/a de Design de Comunicação Gráfica",
    # BUSINESS
    "Técnico/a Comercial",
    "Técnico/a de Contabilidade",
    "Técnico/a de Apoio à Gestão",
    "Técnico/a de Logística",
    # TOURISM / HOSPITALITY
    "Técnico/a de Turismo",
    "Técnico/a de Informação e Animação Turística",
    "Técnico/a de Restaurante/Bar",
    "Técnico/a de Cozinha-Pastelaria",
    "Rececionista de Hotel",
    # HEALTH / SOCIAL
    "Técnico/a Auxiliar de Saúde",
    "Animador/a Sociocultural",
    "Técnico/a de Apoio Psicossocial",
    "Técnico/a de Ação Educativa",
    # INDUSTRY / CONSTRUCTION
    "Técnico/a de Manutenção Industrial",
    "Técnico/a de Eletrónica, Automação e Computadores",
    "Técnico/a de Instalações Elétricas",
    "Técnico/a de Desenho e Construção Civil",
    "Técnico/a de Mecatrónica Automóvel",
]


def seed_default_courses(force: bool = False) -> int:
    if not force and not getattr(settings, "SEED_DEFAULT_COURSES", True):
        return 0

    created = 0
    with transaction.atomic():
        for name in DEFAULT_COURSES:
            existing = Course.objects.filter(name__iexact=name).first()
            if existing:
                if not existing.active:
                    existing.active = True
                    existing.save(update_fields=["active"])
                continue
            Course.objects.create(name=name, active=True)
            created += 1
    return created
