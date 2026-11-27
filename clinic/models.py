from django.db import models
from django.conf import settings
from django.utils import timezone


# 医生资料，停用后不再提供预约。
class Doctor(models.Model):
    name = models.CharField(max_length=100)
    speciality = models.CharField(max_length=100)
    bio = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)

    def __str__(self):
        return self.name


# Appointment 表示医生的可预约时段。
class Appointment(models.Model):
    # 连接另一张表
    doctor = models.ForeignKey(Doctor, on_delete=models.PROTECT, related_name="slots")
    date = models.DateField()
    start_time = models.TimeField()
    end_time = models.TimeField()
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["date", "start_time"]
        constraints = [
            models.UniqueConstraint(
                fields=["doctor", "date", "start_time"],
                name="unique_doctor_slot_start",
            ),
            models.CheckConstraint(
                condition=models.Q(end_time__gt=models.F("start_time")),
                name="slot_end_after_start",
            ),
        ]

    def __str__(self):
        return (
            f"{self.doctor.name} - {self.date} | "
            f"{self.start_time} - {self.end_time}"
        )


# Booking 记录患者预约了哪个时段，以及预约状态。
class Booking(models.Model):
    patient = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="bookings"
    )
    appointment = models.ForeignKey(
        Appointment, on_delete=models.PROTECT, related_name="bookings"
    )
    status = models.CharField(
        max_length=10,
        choices=[
            ("confirmed", "Confirmed"),
            ("cancelled", "Cancelled"),
        ],
        default="confirmed",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            # 同一时段只能有一条已确认预约，取消记录可以保留。
            models.UniqueConstraint(
                fields=["appointment"],
                condition=models.Q(status="confirmed"),
                name="unique_confirmed_booking_per_slot",
            ),
        ]

    def __str__(self):
        return f"{self.patient.username} | " f"{self.appointment} - {self.status}"

    @property
    def can_cancel(self):
        # 已取消或已经开始的预约不能再取消、改期。
        now = timezone.localtime()
        appointment = self.appointment

        has_started = appointment.date < now.date() or (
            appointment.date == now.date() and appointment.start_time <= now.time()
        )

        return self.status == "confirmed" and not has_started
