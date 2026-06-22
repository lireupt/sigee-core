from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("internships", "0013_backfill_assignment_enrollment"),
    ]

    operations = [
        migrations.AlterField(
            model_name="internshipassignment",
            name="enrollment",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.PROTECT,
                related_name="assignments",
                to="users.studentenrollment",
            ),
        ),
        migrations.AddConstraint(
            model_name="internshipassignment",
            constraint=models.UniqueConstraint(
                condition=models.Q(status__in=("accepted",)),
                fields=("enrollment",),
                name="uniq_active_assignment_per_enrollment",
            ),
        ),
    ]
