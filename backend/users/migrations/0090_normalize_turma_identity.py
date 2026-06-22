"""Normalize Turma identity and rebuild derived ClassGroup display fields.

Background:
    Earlier migrations (0076, 0083) backfilled ``Turma.code`` / ``Turma.label``
    from the existing ``ClassGroup`` rows, which already contained the
    curricular-year prefix (e.g. ``"2INFA"`` / ``"2.º 2INFA"``). The annual
    code/label on ``ClassGroup`` is therefore semantically a function of
    ``Turma`` + ``curricular_year`` — keeping both in sync as user-editable
    fields produces double-naming in the UI.

This migration:
    1. Cleans ``Turma.code`` and ``Turma.label`` by stripping a leading
       curricular-year prefix when it matches an actual occurrence on that
       turma.
    2. Recomputes every ``ClassGroup.code`` / ``ClassGroup.label`` from the
       normalized turma plus the row's ``curricular_year``.

Idempotent: running it again on already-normalized data is a no-op.
"""
from django.db import migrations


def _candidate_year_prefixes(year: int):
    """Year prefixes commonly used in PT class-group codes.

    SIGEE stores ``curricular_year`` as 1/2/3 internally, but Portuguese
    secondary schools usually name turmas with the external 10.º/11.º/12.º
    convention (1→10, 2→11, 3→12). Try the internal value first, then the
    +9 mapping when applicable.
    """
    prefixes = [str(year)]
    if 1 <= year <= 3:
        prefixes.append(str(year + 9))
    return prefixes


def _strip_year_prefix_code(code: str, year: int) -> str:
    code = (code or "").strip()
    for prefix in _candidate_year_prefixes(year):
        if (
            code.startswith(prefix)
            and len(code) > len(prefix)
            and not code[len(prefix)].isdigit()
        ):
            return code[len(prefix):].lstrip(".-_ ")
    return code


def _strip_year_prefix_label(label: str, year: int) -> str:
    """Strip any "N.º"/"N " year prefix from a label, and also any glued
    leading year digits (e.g. "12INF-A" -> "INF-A"). Recurse until no more
    prefixes match so labels like "3.º 12INF-A" end up clean.
    """
    label = (label or "").strip()
    changed = True
    while changed and label:
        changed = False
        for prefix_value in _candidate_year_prefixes(year):
            for prefix in (f"{prefix_value}.º", f"{prefix_value}º", f"{prefix_value} "):
                if label.startswith(prefix):
                    remainder = label[len(prefix):].lstrip()
                    if remainder:
                        label = remainder
                        changed = True
                        break
            if changed:
                break
            # Glued prefix: "12INF-A" -> "INF-A" when followed by non-digit.
            if (
                label.startswith(prefix_value)
                and len(label) > len(prefix_value)
                and not label[len(prefix_value)].isdigit()
            ):
                remainder = label[len(prefix_value):].lstrip(".-_ ")
                if remainder:
                    label = remainder
                    changed = True
                    break
    return label


def _normalize(apps, schema_editor):
    Turma = apps.get_model("users", "Turma")
    ClassGroup = apps.get_model("users", "ClassGroup")

    for turma in Turma.objects.all().iterator():
        years = list(
            ClassGroup.objects.filter(turma=turma)
            .values_list("curricular_year", flat=True)
            .distinct()
        )
        new_code = (turma.code or "").strip()
        new_label = (turma.label or "").strip()
        for year in years:
            candidate_code = _strip_year_prefix_code(new_code, year)
            if candidate_code != new_code:
                new_code = candidate_code
                break
        for year in years:
            candidate_label = _strip_year_prefix_label(new_label, year)
            if candidate_label != new_label:
                new_label = candidate_label
                break
        # If the label is now empty or still contains the bare code, fall back
        # to a friendly default.
        if not new_label:
            new_label = new_code
        changed = False
        if new_code != (turma.code or ""):
            turma.code = new_code
            changed = True
        if new_label != (turma.label or ""):
            turma.label = new_label
            changed = True
        if changed:
            turma.save(update_fields=["code", "label", "updated_at"])

    for cg in ClassGroup.objects.select_related("turma").iterator():
        if not cg.turma_id or not cg.curricular_year:
            continue
        base_code = (cg.turma.code or "").strip()
        base_label = (cg.turma.label or base_code).strip()
        display_year = cg.curricular_year + 9 if 1 <= cg.curricular_year <= 3 else cg.curricular_year
        new_code = f"{display_year}{base_code}" if base_code else ""
        new_label = f"{display_year}.º {base_label}" if base_label else ""
        update_fields = []
        if new_code and new_code != cg.code:
            cg.code = new_code
            update_fields.append("code")
        if new_label and new_label != cg.label:
            cg.label = new_label
            update_fields.append("label")
        if update_fields:
            update_fields.append("updated_at")
            cg.save(update_fields=update_fields)


def _noop_reverse(apps, schema_editor):
    """No-op reverse: this is a data normalization, the previous state was
    inconsistent by design and cannot be reconstructed precisely."""
    return


class Migration(migrations.Migration):

    dependencies = [
        ("users", "0089_expand_director_class_group_assignments"),
    ]

    operations = [
        migrations.RunPython(_normalize, _noop_reverse),
    ]
