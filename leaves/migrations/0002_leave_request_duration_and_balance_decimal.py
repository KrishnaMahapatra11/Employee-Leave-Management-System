# Generated manually to align DB schema with updated LeaveRequest/LeaveBalance models.
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("leaves", "0001_initial"),
    ]

    operations = [
        migrations.AlterField(
            model_name="leaverequest",
            name="requested_days",
            field=models.DecimalField(decimal_places=1, max_digits=6),
        ),
        migrations.AddField(
            model_name="leaverequest",
            name="duration_type",
            field=models.CharField(
                choices=[("full", "Full Day"), ("half", "Half Day"), ("long", "Long Duration")],
                default="long",
                max_length=20,
            ),
            preserve_default=False,
        ),
        migrations.AddField(
            model_name="leaverequest",
            name="notes",
            field=models.TextField(blank=True, default=""),
            preserve_default=False,
        ),
        migrations.AlterField(
            model_name="leavebalance",
            name="days_available",
            field=models.DecimalField(decimal_places=1, default=0.0, max_digits=8),
        ),
    ]

