from django.db import transaction
from django.utils import timezone

from internships.models import AssignmentDocument


@transaction.atomic
def update_assignment_document(*, document, data, actor):
    if document.status != AssignmentDocument.Status.UPLOADED:
        raise ValueError("Reviewed documents cannot be edited in the current state.")

    new_status = data.get("status", document.status)
    if new_status not in {document.status, AssignmentDocument.Status.VALIDATED, AssignmentDocument.Status.REJECTED}:
        raise ValueError("Invalid status transition.")

    for field in ("name", "template", "review_comment"):
        if field in data:
            setattr(document, field, data[field])

    if "status" in data:
        document.status = new_status
        if new_status in {AssignmentDocument.Status.VALIDATED, AssignmentDocument.Status.REJECTED}:
            document.reviewed_by = actor
            document.reviewed_at = timezone.now()

    document.save()
    return document
