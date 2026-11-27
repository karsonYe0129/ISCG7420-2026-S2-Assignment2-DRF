from datetime import datetime
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.utils import timezone
from rest_framework import serializers
from .models import Doctor, Appointment, Booking

User = get_user_model()


def is_future(slot):
    return (
        timezone.make_aware(datetime.combine(slot.date, slot.start_time))
        > timezone.now()
    )


class UserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = [
            "id",
            "username",
            "first_name",
            "last_name",
            "email",
            "is_staff",
            "is_active",
        ]
        read_only_fields = ["id", "username", "is_staff"]


# 检查注册资料和密码，用 create_user() 创建用户。
class RegistrationSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, trim_whitespace=False)

    class Meta:
        model = User
        fields = ["username", "password", "first_name", "last_name", "email"]

    def validate(self, attrs):
        try:
            validate_password(
                attrs["password"],
                User(**{k: v for k, v in attrs.items() if k != "password"}),
            )
        except DjangoValidationError as exc:
            raise serializers.ValidationError({"password": exc.messages})
        return attrs

    def create(self, validated_data):
        return User.objects.create_user(**validated_data)


class DoctorSerializer(serializers.ModelSerializer):
    class Meta:
        model = Doctor
        fields = ["id", "name", "speciality", "bio", "is_active"]


# 整理时段数据，同时带上医生姓名和是否可预约。
class SlotSerializer(serializers.ModelSerializer):
    doctor_name = serializers.CharField(source="doctor.name", read_only=True)
    speciality = serializers.CharField(source="doctor.speciality", read_only=True)
    available = serializers.SerializerMethodField()

    class Meta:
        model = Appointment
        fields = [
            "id",
            "doctor",
            "doctor_name",
            "speciality",
            "date",
            "start_time",
            "end_time",
            "is_active",
            "available",
        ]

    def get_available(self, obj):
        return (
            obj.is_active
            and obj.doctor.is_active
            and is_future(obj)
            and not obj.bookings.filter(status="confirmed").exists()
        )

    def validate(self, attrs):
        # 新建、编辑时检查时间、医生状态和时段重叠。
        instance = self.instance
        values = {
            k: attrs.get(k, getattr(instance, k, None))
            for k in ["doctor", "date", "start_time", "end_time"]
        }
        if values["end_time"] <= values["start_time"]:
            raise serializers.ValidationError(
                {"end_time": "End time must be after start time."}
            )
        if (
            timezone.make_aware(datetime.combine(values["date"], values["start_time"]))
            <= timezone.now()
        ):
            raise serializers.ValidationError(
                {"date": "Choose a future consultation time."}
            )
        if not values["doctor"].is_active:
            raise serializers.ValidationError({"doctor": "This doctor is inactive."})
        if instance and instance.bookings.exists():
            raise serializers.ValidationError(
                "Slots with booking history cannot be changed. Cancel or reschedule the booking instead."
            )
        overlaps = Appointment.objects.filter(
            doctor=values["doctor"],
            date=values["date"],
            start_time__lt=values["end_time"],
            end_time__gt=values["start_time"],
        )
        if instance:
            overlaps = overlaps.exclude(pk=instance.pk)
        if overlaps.exists():
            raise serializers.ValidationError(
                "This consultation overlaps an existing slot for this doctor."
            )
        return attrs


# 预约响应中包含时段详情，前端可以直接用来显示。
class BookingSerializer(serializers.ModelSerializer):
    slot = SlotSerializer(source="appointment", read_only=True)
    patient_name = serializers.SerializerMethodField()
    patient_email = serializers.EmailField(source="patient.email", read_only=True)
    can_change = serializers.BooleanField(source="can_cancel", read_only=True)

    class Meta:
        model = Booking
        fields = [
            "id",
            "patient",
            "patient_name",
            "patient_email",
            "appointment",
            "slot",
            "status",
            "created_at",
            "can_change",
        ]
        # 患者身份和状态由后端控制，不能通过请求随意修改。
        read_only_fields = ["id", "patient", "status", "created_at"]

    def get_patient_name(self, obj):
        return obj.patient.get_full_name() or obj.patient.username
