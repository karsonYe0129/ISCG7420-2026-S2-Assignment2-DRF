from datetime import timedelta, time
from django.core.management.base import BaseCommand
from django.utils import timezone
from clinic.models import Doctor, Appointment


class Command(BaseCommand):
    help = "Create fictional doctors and future consultation slots; never creates passwords."

    def handle(self, *args, **options):
        profiles = [
            (
                "Dr Aroha Williams",
                "General practice",
                "Thoughtful care for everyday health, prevention and long-term wellbeing.",
            ),
            (
                "Dr James Chen",
                "Family medicine",
                "Supporting patients and families through every stage of life.",
            ),
            (
                "Dr Sofia Patel",
                "Women's health",
                "A welcoming space to talk about your health and plan your next steps.",
            ),
        ]
        count = 0
        for name, speciality, bio in profiles:
            doctor, _ = Doctor.objects.get_or_create(
                name=name, defaults={"speciality": speciality, "bio": bio}
            )
            for offset in range(1, 8):
                day = timezone.localdate() + timedelta(days=offset)
                if day.weekday() >= 5:
                    continue
                for hour in [9, 10, 11, 14]:
                    _, created = Appointment.objects.get_or_create(
                        doctor=doctor,
                        date=day,
                        start_time=time(hour),
                        defaults={"end_time": time(hour, 30)},
                    )
                    count += created
        self.stdout.write(
            self.style.SUCCESS(f"Fictional demo profiles ready; {count} slots added.")
        )
