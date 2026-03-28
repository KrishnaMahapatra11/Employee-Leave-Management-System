from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction


class Command(BaseCommand):
    help = "Seed simplified employee/admin users with hashed passwords."

    def add_arguments(self, parser):
        parser.add_argument(
            "--password",
            type=str,
            default="Password123!",
            help="Password to set for all seeded users (hashed by Django).",
        )
        parser.add_argument(
            "--count-employees",
            type=int,
            default=20,
            help="Number of employees to seed (empl1..emplN).",
        )
        parser.add_argument(
            "--count-admins",
            type=int,
            default=2,
            help="Number of admins to seed (admin1..adminN).",
        )

    def handle(self, *args, **options):
        password = options["password"]
        count_employees = options["count_employees"]
        count_admins = options["count_admins"]

        User = get_user_model()

        employees = [
            (f"empl{i}@company.com", "employee") for i in range(1, count_employees + 1)
        ]
        admins = [(f"admin{i}@company.com", "admin") for i in range(1, count_admins + 1)]

        all_targets = employees + admins

        created = 0
        updated = 0

        with transaction.atomic():
            for email, role in all_targets:
                user = User.objects.filter(email__iexact=email).first()

                # Backward compatibility: older seed used `emp{i}@company.com`.
                # If found, rename to the required `empl{i}@company.com`.
                if (
                    not user
                    and role == "employee"
                    and email.startswith("empl")
                    and email.endswith("@company.com")
                ):
                    try:
                        suffix = email.split("empl", 1)[1].split("@", 1)[0]
                        old_email = f"emp{suffix}@company.com"
                        user = User.objects.filter(email__iexact=old_email).first()
                        if user:
                            user.email = email
                            user.username = email
                    except Exception:
                        user = None

                if user:
                    user.role = role
                    # Keep username consistent with email for display consistency.
                    user.username = email
                    user.is_staff = role == "admin"
                    user.set_password(password)
                    user.save()
                    updated += 1
                    continue

                User.objects.create_user(
                    username=email,
                    email=email,
                    role=role,
                    is_staff=(role == "admin"),
                    password=password,
                )
                created += 1

        self.stdout.write(self.style.SUCCESS(f"Created: {created}, Updated: {updated}"))
        self.stdout.write(
            self.style.NOTICE(
                f"Seeded employees={count_employees}, admins={count_admins} with password hash."
            )
        )

