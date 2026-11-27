"""REST endpoints. Authorisation and booking rules are enforced on the server."""

from django.contrib.auth import authenticate, get_user_model
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.db.models.deletion import ProtectedError
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status, viewsets
from rest_framework.authtoken.models import Token
from rest_framework.decorators import (
    action,
    api_view,
    permission_classes,
    throttle_classes,
    authentication_classes,
)
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import AllowAny, IsAdminUser, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView
from .models import Doctor, Appointment, Booking
from .permissions import StaffOrReadOnly
from .serializers import (
    DoctorSerializer,
    SlotSerializer,
    BookingSerializer,
    RegistrationSerializer,
    UserSerializer,
    is_future,
)

User = get_user_model()


class LoginView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login"

    def post(self, request):
        # 验证用户名和密码，成功后返回 token 和用户资料。
        user = authenticate(
            username=request.data.get("username"), password=request.data.get("password")
        )
        if not user:
            return Response(
                {"detail": "Incorrect username or password, or account is inactive."},
                status=400,
            )
        token, _ = Token.objects.get_or_create(user=user)
        return Response({"token": token.key, "user": UserSerializer(user).data})


@api_view(["POST"])
@permission_classes([AllowAny])
@authentication_classes([])
def register(request):
    serializer = RegistrationSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    user = serializer.save()
    token = Token.objects.create(user=user)
    return Response({"token": token.key, "user": UserSerializer(user).data}, status=201)


@api_view(["GET"])
def me(request):
    return Response(UserSerializer(request.user).data)


@api_view(["POST"])
def logout(request):
    request.auth.delete()
    return Response(status=204)


@api_view(["GET"])
@permission_classes([AllowAny])
@throttle_classes([])
def health(request):
    return Response({"status": "ok", "service": "Piki Ora API"})


class DoctorViewSet(viewsets.ModelViewSet):
    serializer_class = DoctorSerializer
    permission_classes = [StaffOrReadOnly]

    def get_queryset(self):
        qs = Doctor.objects.order_by("name")
        return qs if self.request.user.is_staff else qs.filter(is_active=True)

    def destroy(self, request, *args, **kwargs):
        # The doctor lock also serialises slot creation with doctor deletion.
        with transaction.atomic():
            doctor = get_object_or_404(
                Doctor.objects.select_for_update(), pk=kwargs["pk"]
            )
            slots = list(doctor.slots.select_for_update().values_list("pk", flat=True))
            if Booking.objects.filter(appointment_id__in=slots).exists():
                raise ValidationError(
                    "Doctor has booking history. Deactivate the profile instead."
                )
            doctor.slots.all().delete()
            doctor.delete()
        return Response(status=204)


class SlotViewSet(viewsets.ModelViewSet):
    serializer_class = SlotSerializer
    permission_classes = [StaffOrReadOnly]

    def get_queryset(self):
        qs = (
            Appointment.objects.select_related("doctor")
            .prefetch_related("bookings")
            .order_by("date", "start_time")
        )
        if (
            not self.request.user.is_staff
            or self.request.query_params.get("available") == "true"
        ):
            now = timezone.localtime()
            qs = (
                qs.filter(is_active=True, doctor__is_active=True)
                .filter(
                    Q(date__gt=now.date())
                    | Q(date=now.date(), start_time__gt=now.time())
                )
                .exclude(bookings__status="confirmed")
            )
        doctor = self.request.query_params.get("doctor")
        date = self.request.query_params.get("date")
        if doctor:
            if not doctor.isdigit():
                raise ValidationError({"doctor": "Expected a doctor ID."})
            qs = qs.filter(doctor_id=doctor)
        if date:
            from datetime import date as date_type

            try:
                date_type.fromisoformat(date)
            except ValueError:
                raise ValidationError({"date": "Expected YYYY-MM-DD."})
            qs = qs.filter(date=date)
        return qs

    def perform_create(self, serializer):
        with transaction.atomic():
            # Serialise overlapping-slot checks for the same doctor on PostgreSQL.
            Doctor.objects.select_for_update().get(
                pk=serializer.validated_data["doctor"].pk
            )
            serializer.validate(serializer.validated_data)
            serializer.save()

    def update(self, request, *args, **kwargs):
        with transaction.atomic():
            # Lock doctor before slot, consistent with doctor deletion.
            slot = self.get_object()
            ids = [slot.doctor_id]
            new_doctor = request.data.get("doctor")
            if new_doctor is not None:
                try:
                    ids.append(int(new_doctor))
                except (ValueError, TypeError):
                    raise ValidationError({"doctor": "Expected a doctor ID."})
            list(Doctor.objects.select_for_update().filter(pk__in=ids).order_by("pk"))
            Appointment.objects.select_for_update().get(pk=slot.pk)
            return super().update(request, *args, **kwargs)

    def destroy(self, request, *args, **kwargs):
        try:
            with transaction.atomic():
                slot = get_object_or_404(
                    Appointment.objects.select_for_update(), pk=kwargs["pk"]
                )
                if slot.bookings.exists():
                    raise ValidationError(
                        "Slot has booking history and cannot be deleted."
                    )
                slot.delete()
        except ProtectedError:
            raise ValidationError("Slot has booking history and cannot be deleted.")
        return Response(status=204)


class BookingViewSet(viewsets.ModelViewSet):
    serializer_class = BookingSerializer
    permission_classes = [IsAuthenticated]
    http_method_names = ["get", "post", "patch", "head", "options"]

    def get_queryset(self):
        qs = Booking.objects.select_related("patient", "appointment__doctor").order_by(
            "appointment__date", "appointment__start_time"
        )
        # 员工可查看全部预约，患者只能查看自己的预约。
        return (
            qs if self.request.user.is_staff else qs.filter(patient=self.request.user)
        )

    @staticmethod
    def validate_available(slot, booking=None):
        if not slot.is_active or not slot.doctor.is_active or not is_future(slot):
            raise ValidationError({"appointment": "This slot is no longer available."})
        occupied = slot.bookings.filter(status="confirmed")
        if booking:
            occupied = occupied.exclude(pk=booking.pk)
        if occupied.exists():
            raise ValidationError({"appointment": "This slot has already been booked."})

    def create(self, request, *args, **kwargs):
        # 检查输入和时段是否可用，再为当前登录用户创建预约。
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            with transaction.atomic():
                slot = get_object_or_404(
                    Appointment.objects.select_for_update(),
                    pk=serializer.validated_data["appointment"].pk,
                )
                self.validate_available(slot)
                booking = serializer.save(patient=request.user)
        except IntegrityError:
            raise ValidationError(
                {"appointment": "This slot has just been booked. Choose another time."}
            )
        return Response(
            {
                "booking": self.get_serializer(booking).data,
                "message": "Your appointment is confirmed.",
            },
            status=201,
        )

    def partial_update(self, request, *args, **kwargs):
        # 改期在同一个事务中完成，失败时保留原预约。
        try:
            with transaction.atomic():
                owned = self.get_object()
                booking = Booking.objects.select_for_update().get(pk=owned.pk)
                if not booking.can_cancel:
                    raise ValidationError(
                        "Only confirmed, future bookings can be changed."
                    )
                serializer = self.get_serializer(
                    booking, data=request.data, partial=True
                )
                serializer.is_valid(raise_exception=True)
                if "appointment" not in serializer.validated_data:
                    raise ValidationError({"appointment": "Choose a new slot."})
                slot = get_object_or_404(
                    Appointment.objects.select_for_update(),
                    pk=serializer.validated_data["appointment"].pk,
                )
                self.validate_available(slot, booking)
                serializer.save()
        except IntegrityError:
            raise ValidationError(
                {
                    "appointment": "This slot has just been booked. Your original booking is unchanged."
                }
            )
        return Response(serializer.data)

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        # 取消只修改状态，保留预约历史。
        with transaction.atomic():
            owned = self.get_object()
            booking = Booking.objects.select_for_update().get(pk=owned.pk)
            if not booking.can_cancel:
                raise ValidationError(
                    "Only confirmed, future bookings can be cancelled."
                )
            booking.status = "cancelled"
            booking.save(update_fields=["status"])
        return Response(self.get_serializer(booking).data)


class PatientViewSet(viewsets.ModelViewSet):
    serializer_class = UserSerializer
    permission_classes = [IsAdminUser]
    http_method_names = ["get", "patch", "head", "options"]
    queryset = User.objects.filter(is_staff=False, is_superuser=False).order_by(
        "username"
    )

    def perform_update(self, serializer):
        user = serializer.save()
        # 停用患者账号时，同时撤销其登录 token。
        if not user.is_active:
            Token.objects.filter(user=user).delete()
