# Generated migration for employee fields

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('accounts', '0002_notification'),
    ]

    operations = [
        migrations.AddField(
            model_name='customuser',
            name='employee_id',
            field=models.CharField(
                blank=True,
                help_text='Unique Employee ID',
                max_length=50,
                null=True,
                unique=True
            ),
        ),
        migrations.AddField(
            model_name='customuser',
            name='date_of_birth',
            field=models.DateField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='customuser',
            name='designation',
            field=models.CharField(
                blank=True,
                help_text='Job title/position',
                max_length=100
            ),
        ),
        migrations.AddField(
            model_name='customuser',
            name='office_location',
            field=models.CharField(
                blank=True,
                help_text='Office location/department',
                max_length=100
            ),
        ),
        migrations.AddField(
            model_name='customuser',
            name='date_joined_company',
            field=models.DateField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='customuser',
            name='is_active_employee',
            field=models.BooleanField(
                default=True,
                help_text='Whether employee is currently active'
            ),
        ),
    ]
