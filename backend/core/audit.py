from __future__ import annotations

import logging


logger = logging.getLogger(__name__)


def _infer_scope_from_entity(entity):
    school_year = None
    course = None
    if not entity:
        return school_year, course

    model_name = entity.__class__.__name__

    try:
        if model_name == "InternshipAssignment":
            enrollment = getattr(entity, "enrollment", None)
            school_year = getattr(enrollment, "school_year", None)
            course = getattr(enrollment, "course", None)
        elif model_name == "TimesheetEntry":
            from internships.models import InternshipAssignment

            assignment = (
                InternshipAssignment.objects.select_related("enrollment__school_year", "enrollment__course")
                .filter(
                    internship=entity.internship,
                    enrollment__student_profile__user=entity.student,
                    status=InternshipAssignment.STATUS_ACCEPTED,
                )
                .order_by("-proposed_at")
                .first()
            )
            if assignment and assignment.enrollment_id:
                school_year = assignment.enrollment.school_year
                course = assignment.enrollment.course
        elif model_name == "SchoolYear":
            school_year = entity
        elif model_name == "Course":
            course = entity
    except Exception:
        logger.exception("domain_event_scope_inference_failed")
    return school_year, course


def log(event_type, actor=None, entity=None, school_year=None, course=None, metadata=None):
    from users.models import DomainEvent

    try:
        entity_type = ""
        entity_id = ""
        if entity is not None:
            entity_type = entity.__class__.__name__
            entity_id = str(getattr(entity, "pk", ""))

        inferred_year, inferred_course = _infer_scope_from_entity(entity)
        event_school_year = school_year or inferred_year
        event_course = course or inferred_course
        payload = metadata if isinstance(metadata, dict) else {}

        return DomainEvent.objects.create(
            event_type=(event_type or "").strip(),
            actor=actor if getattr(actor, "is_authenticated", False) else None,
            scope_school_year=event_school_year,
            scope_course=event_course,
            entity_type=entity_type,
            entity_id=entity_id,
            metadata=payload,
        )
    except Exception:
        logger.exception("domain_event_log_failed")
        return None
