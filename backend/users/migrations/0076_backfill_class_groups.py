import django.utils.timezone
from django.db import migrations


def create_class_groups_from_enrollments(apps, schema_editor):
    ClassGroup = apps.get_model("users", "ClassGroup")
    StudentEnrollment = apps.get_model("users", "StudentEnrollment")

    enrollments = (
        StudentEnrollment.objects.filter(
            school_year_id__isnull=False,
            course_id__isnull=False,
            curricular_year__isnull=False,
        )
        .exclude(class_group="")
        .only(
            "id",
            "school_year_id",
            "course_id",
            "curricular_year",
            "class_group",
            "class_group_ref_id",
        )
    )
    cache = {}
    for enrollment in enrollments.iterator():
        code = (enrollment.class_group or "").strip()
        if not code:
            continue
        key = (enrollment.school_year_id, enrollment.course_id, int(enrollment.curricular_year), code)
        class_group = cache.get(key)
        if class_group is None:
            class_group, _ = ClassGroup.objects.get_or_create(
                school_year_id=enrollment.school_year_id,
                course_id=enrollment.course_id,
                curricular_year=int(enrollment.curricular_year),
                code=code,
                defaults={
                    "label": f"{int(enrollment.curricular_year)}.º {code}",
                    "is_active": True,
                },
            )
            cache[key] = class_group
        if enrollment.class_group_ref_id != class_group.id:
            StudentEnrollment.objects.filter(pk=enrollment.pk).update(class_group_ref_id=class_group.id)


def migrate_director_assignments_to_class_groups(apps, schema_editor):
    ClassGroup = apps.get_model("users", "ClassGroup")
    OperationalGroupCourseDirectorAssignment = apps.get_model(
        "users",
        "OperationalGroupCourseDirectorAssignment",
    )

    assignments = (
        OperationalGroupCourseDirectorAssignment.objects.filter(
            is_active=True,
            status="active",
            class_group_id__isnull=True,
        )
        .select_related("group_course", "group_course__group", "curricular_year")
        .order_by("group_course_id", "curricular_year_id", "director_id")
    )
    grouped = {}
    for assignment in assignments:
        key = (assignment.group_course_id, assignment.curricular_year_id)
        grouped.setdefault(key, []).append(assignment)

    rows = []
    now = django.utils.timezone.now()
    for (_group_course_id, _curricular_year_id), bucket in grouped.items():
        first = bucket[0]
        class_groups = list(
            ClassGroup.objects.filter(
                school_year_id=first.group_course.group.school_year_id,
                course_id=first.group_course.course_id,
                curricular_year=first.curricular_year.value,
                is_active=True,
            ).order_by("code")
        )
        if not class_groups:
            continue
        chosen = first
        for class_group in class_groups:
            rows.append(
                OperationalGroupCourseDirectorAssignment(
                    group_course_id=chosen.group_course_id,
                    curricular_year_id=chosen.curricular_year_id,
                    class_group_id=class_group.id,
                    director_id=chosen.director_id,
                    status="active",
                    is_active=True,
                    assigned_at=getattr(chosen, "assigned_at", None) or now,
                )
            )
        OperationalGroupCourseDirectorAssignment.objects.filter(
            pk__in=[item.pk for item in bucket]
        ).update(
            is_active=False,
            status="ended",
            ended_at=now,
            replacement_reason="migration_to_class_group_scope",
        )
    if rows:
        OperationalGroupCourseDirectorAssignment.objects.bulk_create(rows, ignore_conflicts=True)


def noop(apps, schema_editor):
    pass


class Migration(migrations.Migration):
    atomic = False

    dependencies = [
        ("users", "0075_classgroup_and_more"),
    ]

    operations = [
        migrations.RunPython(create_class_groups_from_enrollments, noop),
        migrations.RunPython(migrate_director_assignments_to_class_groups, noop),
    ]
