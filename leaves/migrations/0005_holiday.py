from datetime import date

from django.db import migrations, models


HOLIDAYS_2026 = [
    {
        "name": "Republic Day",
        "date": date(2026, 1, 26),
        "type": "national",
        "description": "National holiday commemorating the Constitution of India.",
        "is_optional": False,
    },
    {
        "name": "Maha Shivaratri",
        "date": date(2026, 2, 15),
        "type": "optional",
        "description": "Festival dedicated to Lord Shiva.",
        "is_optional": True,
    },
    {
        "name": "Holi",
        "date": date(2026, 3, 6),
        "type": "optional",
        "description": "Festival of colors celebrated across India.",
        "is_optional": True,
    },
    {
        "name": "Good Friday",
        "date": date(2026, 4, 3),
        "type": "optional",
        "description": "Christian observance of the crucifixion of Jesus.",
        "is_optional": True,
    },
    {
        "name": "Ram Navami",
        "date": date(2026, 4, 7),
        "type": "optional",
        "description": "Birth anniversary of Lord Rama.",
        "is_optional": True,
    },
    {
        "name": "Mahavir Jayanti",
        "date": date(2026, 4, 23),
        "type": "optional",
        "description": "Birth anniversary of Lord Mahavira.",
        "is_optional": True,
    },
    {
        "name": "Buddha Purnima",
        "date": date(2026, 5, 1),
        "type": "optional",
        "description": "Buddhist festival marking Buddha's birth.",
        "is_optional": True,
    },
    {
        "name": "Bakrid / Eid ul-Adha",
        "date": date(2026, 5, 28),
        "type": "optional",
        "description": "Islamic festival of sacrifice.",
        "is_optional": True,
    },
    {
        "name": "Muharram",
        "date": date(2026, 6, 17),
        "type": "optional",
        "description": "Islamic new year observance.",
        "is_optional": True,
    },
    {
        "name": "Independence Day",
        "date": date(2026, 8, 15),
        "type": "national",
        "description": "National holiday marking Indian independence.",
        "is_optional": False,
    },
    {
        "name": "Janmashtami",
        "date": date(2026, 8, 31),
        "type": "optional",
        "description": "Birth anniversary of Lord Krishna.",
        "is_optional": True,
    },
    {
        "name": "Milad-un-Nabi",
        "date": date(2026, 9, 25),
        "type": "optional",
        "description": "Birth anniversary of Prophet Muhammad.",
        "is_optional": True,
    },
    {
        "name": "Gandhi Jayanti",
        "date": date(2026, 10, 2),
        "type": "national",
        "description": "Birth anniversary of Mahatma Gandhi.",
        "is_optional": False,
    },
    {
        "name": "Dussehra",
        "date": date(2026, 10, 20),
        "type": "optional",
        "description": "Festival celebrating victory of good over evil.",
        "is_optional": True,
    },
    {
        "name": "Diwali",
        "date": date(2026, 10, 24),
        "type": "optional",
        "description": "Festival of lights.",
        "is_optional": True,
    },
    {
        "name": "Guru Nanak Jayanti",
        "date": date(2026, 11, 23),
        "type": "optional",
        "description": "Birth anniversary of Guru Nanak.",
        "is_optional": True,
    },
    {
        "name": "Christmas",
        "date": date(2026, 12, 25),
        "type": "optional",
        "description": "Christmas Day.",
        "is_optional": True,
    },
]


def seed_holidays_2026(apps, schema_editor):
    Holiday = apps.get_model("leaves", "Holiday")

    for item in HOLIDAYS_2026:
        Holiday.objects.update_or_create(
            name=item["name"],
            date=item["date"],
            defaults={
                "type": item["type"],
                "description": item["description"],
                "is_optional": item["is_optional"],
            },
        )


def remove_holidays_2026(apps, schema_editor):
    Holiday = apps.get_model("leaves", "Holiday")
    Holiday.objects.filter(date__year=2026, name__in=[h["name"] for h in HOLIDAYS_2026]).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("leaves", "0004_leaverequest_approved_by_leaverequest_decision_date_and_more"),
    ]

    operations = [
        migrations.CreateModel(
            name="Holiday",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("name", models.CharField(max_length=120)),
                ("date", models.DateField(db_index=True)),
                (
                    "type",
                    models.CharField(
                        choices=[("national", "National"), ("optional", "Optional"), ("company", "Company")],
                        default="optional",
                        max_length=20,
                    ),
                ),
                ("description", models.TextField(blank=True, default="")),
                ("is_optional", models.BooleanField(default=False)),
            ],
            options={
                "ordering": ["date", "name"],
            },
        ),
        migrations.AddConstraint(
            model_name="holiday",
            constraint=models.UniqueConstraint(fields=("name", "date"), name="unique_holiday_name_date"),
        ),
        migrations.RunPython(seed_holidays_2026, remove_holidays_2026),
    ]
