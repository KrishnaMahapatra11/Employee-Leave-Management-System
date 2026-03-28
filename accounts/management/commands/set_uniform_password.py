from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction


class Command(BaseCommand):
    help = "Set a single password for all CustomUser accounts (DANGEROUS)."

    def add_arguments(self, parser):
        parser.add_argument(
            "--password",
            type=str,
            required=False,
            help="New password to set for all users.",
        )
        parser.add_argument(
            "--confirm",
            action="store_true",
            help="Required. Use only if you really want to reset every user's password.",
        )

    def handle(self, *args, **options):
        if not options.get("confirm"):
            raise CommandError("Refusing to reset passwords. Add --confirm to proceed.")

        new_password = options.get("password") or "Manage@789"

        User = get_user_model()

        users = list(User.objects.all())
        if not users:
            self.stdout.write(self.style.WARNING("No users found to update."))
            return

        with transaction.atomic():
            for user in users:
                user.set_password(new_password)
                user.save(update_fields=["password"])

        self.stdout.write(self.style.SUCCESS(f"Updated password for {len(users)} users."))

