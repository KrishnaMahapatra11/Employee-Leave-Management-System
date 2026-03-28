from __future__ import annotations

import random

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction


class Command(BaseCommand):
    help = (
        "Normalize company users: Employee 1..20, Admin 1..N, "
        "and assign unique KM### employee IDs for admins and employees."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--employee-count",
            type=int,
            default=20,
            help="Number of employees to normalize (default: 20).",
        )
        parser.add_argument(
            "--default-password",
            type=str,
            default="Password123!",
            help="Password for newly created users only.",
        )

    @staticmethod
    def _generate_unique_km_id(used_ids: set[str], rng: random.Random) -> str:
        while True:
            candidate = f"KM{rng.randint(100, 999)}"
            if candidate not in used_ids:
                used_ids.add(candidate)
                return candidate

    def handle(self, *args, **options):
        employee_count = int(options["employee_count"])
        default_password = options["default_password"]

        User = get_user_model()
        rng = random.SystemRandom()

        with transaction.atomic():
            admins = list(User.objects.filter(role="admin").order_by("id"))
            employees = list(User.objects.filter(role="employee").order_by("id"))

            created_employees = 0
            while len(employees) < employee_count:
                idx = len(employees) + 1
                email = f"employee{idx}@company.com"
                user = User.objects.create_user(
                    username=email,
                    email=email,
                    role="employee",
                    password=default_password,
                    first_name="Employee",
                    last_name=str(idx),
                    is_staff=False,
                )
                employees.append(user)
                created_employees += 1

            target_employees = employees[:employee_count]

            targets = admins + target_employees

            # First pass: temporary usernames/emails to prevent unique collisions.
            for user in targets:
                user.username = f"tmp_{user.id}_username"
                user.email = f"tmp_{user.id}@local.invalid"
                user.save(update_fields=["username", "email"])

            used_ids = set(
                User.objects.exclude(employee_id__isnull=True)
                .exclude(employee_id__exact="")
                .values_list("employee_id", flat=True)
            )

            # Second pass: assign final data.
            for i, user in enumerate(admins, start=1):
                user.first_name = "Admin"
                user.last_name = str(i)
                user.username = f"admin{i}@company.com"
                user.email = f"admin{i}@company.com"
                user.is_staff = True
                user.employee_id = self._generate_unique_km_id(used_ids, rng)
                user.save(
                    update_fields=[
                        "first_name",
                        "last_name",
                        "username",
                        "email",
                        "is_staff",
                        "employee_id",
                    ]
                )

            for i, user in enumerate(target_employees, start=1):
                user.first_name = "Employee"
                user.last_name = str(i)
                user.username = f"employee{i}@company.com"
                user.email = f"employee{i}@company.com"
                user.is_staff = False
                user.employee_id = self._generate_unique_km_id(used_ids, rng)
                user.save(
                    update_fields=[
                        "first_name",
                        "last_name",
                        "username",
                        "email",
                        "is_staff",
                        "employee_id",
                    ]
                )

            # Remaining employees (if any): only enforce KM### ID uniqueness.
            for user in employees[employee_count:]:
                user.employee_id = self._generate_unique_km_id(used_ids, rng)
                user.save(update_fields=["employee_id"])

        self.stdout.write(
            self.style.SUCCESS(
                f"Normalized admins={len(admins)}, employees_targeted={len(target_employees)}, "
                f"employees_created={created_employees}."
            )
        )
