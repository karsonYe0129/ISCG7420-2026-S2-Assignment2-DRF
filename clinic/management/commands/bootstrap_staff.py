import os
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "Create a staff account once using CLINIC_STAFF_USERNAME and CLINIC_STAFF_PASSWORD."

    def handle(self, *args, **options):
        username = os.getenv("CLINIC_STAFF_USERNAME")
        password = os.getenv("CLINIC_STAFF_PASSWORD")
        if not username or not password:
            raise CommandError(
                "Set CLINIC_STAFF_USERNAME and CLINIC_STAFF_PASSWORD first."
            )
        User = get_user_model()
        if User.objects.filter(username=username).exists():
            self.stdout.write("Account exists; no password or permissions changed.")
            return
        user = User(
            username=username, is_staff=True, first_name="Clinic", last_name="Staff"
        )
        validate_password(password, user)
        user.set_password(password)
        user.save()
        self.stdout.write(
            self.style.SUCCESS(
                "Staff account created. Remove bootstrap password from the service environment."
            )
        )
