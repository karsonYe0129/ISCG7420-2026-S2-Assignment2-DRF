from unittest import skipUnless
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from django.db import connection, close_old_connections
from rest_framework.test import APITransactionTestCase, APIClient
from datetime import timedelta, time
from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework.test import APITestCase
from rest_framework.authtoken.models import Token
from .models import Doctor, Appointment, Booking

User = get_user_model()


class ClinicAPITests(APITestCase):
    def setUp(self):
        self.patient = User.objects.create_user("patient", password="test-care-683")
        self.other = User.objects.create_user("other", password="test-care-684")
        self.staff = User.objects.create_user(
            "staff", password="test-care-685", is_staff=True
        )
        self.doctor = Doctor.objects.create(
            name="Dr Aroha Williams", speciality="General practice"
        )
        self.day = timezone.localdate() + timedelta(days=3)
        self.slot = Appointment.objects.create(
            doctor=self.doctor, date=self.day, start_time=time(9), end_time=time(9, 30)
        )
        self.second = Appointment.objects.create(
            doctor=self.doctor,
            date=self.day,
            start_time=time(10),
            end_time=time(10, 30),
        )

    def login(self, user=None):
        token, _ = Token.objects.get_or_create(user=user or self.patient)
        self.client.credentials(HTTP_AUTHORIZATION="Token " + token.key)

    def book(self, user=None, slot=None):
        self.login(user)
        return self.client.post(
            "/api/appointments/", {"appointment": (slot or self.slot).pk}
        )

    def test_public_doctors_and_slots(self):
        self.assertEqual(self.client.get("/api/doctors/").status_code, 200)
        self.assertEqual(len(self.client.get("/api/slots/").data), 2)

    def test_registration_creates_patient_only(self):
        r = self.client.post(
            "/api/auth/register/",
            {"username": "newpatient", "password": "Care-new-817!", "is_staff": True},
        )
        self.assertEqual(r.status_code, 201)
        self.assertFalse(r.data["user"]["is_staff"])
        self.assertTrue(
            User.objects.get(username="newpatient").check_password("Care-new-817!")
        )

    def test_weak_password_rejected(self):
        self.assertEqual(
            self.client.post(
                "/api/auth/register/", {"username": "p", "password": "123"}
            ).status_code,
            400,
        )

    def test_login_me_logout_token_revoked(self):
        r = self.client.post(
            "/api/auth/login/", {"username": "patient", "password": "test-care-683"}
        )
        self.assertEqual(r.status_code, 200)
        self.client.credentials(HTTP_AUTHORIZATION="Token " + r.data["token"])
        self.assertEqual(self.client.get("/api/auth/me/").data["username"], "patient")
        self.assertEqual(self.client.post("/api/auth/logout/").status_code, 204)
        self.assertEqual(self.client.get("/api/auth/me/").status_code, 401)

    def test_wrong_login_rejected(self):
        self.assertEqual(
            self.client.post(
                "/api/auth/login/", {"username": "patient", "password": "wrong"}
            ).status_code,
            400,
        )

    def test_booking_requires_auth(self):
        self.assertEqual(
            self.client.post(
                "/api/appointments/", {"appointment": self.slot.pk}
            ).status_code,
            401,
        )

    def test_booking_confirmation_and_patient_cannot_spoof_owner(self):
        self.login()
        r = self.client.post(
            "/api/appointments/",
            {
                "appointment": self.slot.pk,
                "patient": self.other.pk,
                "status": "cancelled",
            },
        )
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.data["booking"]["patient"], self.patient.pk)
        self.assertEqual(r.data["booking"]["status"], "confirmed")
        self.assertIn("confirmed", r.data["message"])

    def test_duplicate_booking_rejected(self):
        self.assertEqual(self.book().status_code, 201)
        self.assertEqual(self.book(self.other).status_code, 400)
        self.assertEqual(Booking.objects.filter(status="confirmed").count(), 1)

    def test_database_constraint_prevents_duplicate(self):
        Booking.objects.create(patient=self.patient, appointment=self.slot)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Booking.objects.create(patient=self.other, appointment=self.slot)

    def test_booked_slot_disappears(self):
        self.book()
        self.assertNotIn(
            self.slot.pk, [s["id"] for s in self.client.get("/api/slots/").data]
        )

    def test_patient_only_sees_own_bookings(self):
        self.book()
        self.login(self.other)
        self.assertEqual(self.client.get("/api/appointments/").data, [])

    def test_other_patient_cannot_edit_or_cancel(self):
        b = self.book().data["booking"]["id"]
        self.login(self.other)
        self.assertEqual(
            self.client.patch(
                f"/api/appointments/{b}/", {"appointment": self.second.pk}
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.post(f"/api/appointments/{b}/cancel/").status_code, 404
        )

    def test_cancel_releases_slot(self):
        b = self.book().data["booking"]["id"]
        self.assertEqual(
            self.client.post(f"/api/appointments/{b}/cancel/").status_code, 200
        )
        self.assertEqual(self.book(self.other).status_code, 201)

    def test_reschedule_moves_booking_and_releases_old_slot(self):
        b = self.book().data["booking"]["id"]
        self.assertEqual(
            self.client.patch(
                f"/api/appointments/{b}/", {"appointment": self.second.pk}
            ).status_code,
            200,
        )
        self.assertEqual(Booking.objects.get(pk=b).appointment_id, self.second.pk)
        self.assertEqual(self.book(self.other).status_code, 201)

    def test_failed_reschedule_preserves_original(self):
        b = self.book().data["booking"]["id"]
        self.book(self.other, self.second)
        self.login()
        self.assertEqual(
            self.client.patch(
                f"/api/appointments/{b}/", {"appointment": self.second.pk}
            ).status_code,
            400,
        )
        self.assertEqual(Booking.objects.get(pk=b).appointment_id, self.slot.pk)

    def test_past_and_inactive_slots_rejected(self):
        self.slot.date = timezone.localdate() - timedelta(days=1)
        self.slot.save()
        self.assertEqual(self.book().status_code, 400)
        self.second.is_active = False
        self.second.save()
        self.assertEqual(self.book(slot=self.second).status_code, 400)

    def test_inactive_doctor_cannot_be_booked(self):
        self.doctor.is_active = False
        self.doctor.save()
        self.assertEqual(self.book().status_code, 400)

    def test_past_booking_cannot_be_cancelled_or_changed(self):
        b = self.book().data["booking"]["id"]
        self.slot.date = timezone.localdate() - timedelta(days=1)
        self.slot.save()
        self.assertEqual(
            self.client.post(f"/api/appointments/{b}/cancel/").status_code, 400
        )
        self.assertEqual(
            self.client.patch(
                f"/api/appointments/{b}/", {"appointment": self.second.pk}
            ).status_code,
            400,
        )

    def test_patients_cannot_manage_clinic(self):
        self.login()
        self.assertEqual(
            self.client.post(
                "/api/doctors/", {"name": "No", "speciality": "No"}
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.patch(
                f"/api/slots/{self.slot.pk}/", {"is_active": False}
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.delete(f"/api/doctors/{self.doctor.pk}/").status_code, 403
        )
        self.assertEqual(self.client.get("/api/patients/").status_code, 403)

    def test_staff_manages_doctors(self):
        self.login(self.staff)
        r = self.client.post(
            "/api/doctors/", {"name": "Dr Test", "speciality": "Family care"}
        )
        self.assertEqual(r.status_code, 201)
        self.assertEqual(
            self.client.patch(
                f"/api/doctors/{r.data['id']}/", {"bio": "Updated"}
            ).status_code,
            200,
        )
        self.assertEqual(
            self.client.delete(f"/api/doctors/{r.data['id']}/").status_code, 204
        )

    def test_staff_manages_slots_and_rejects_overlap(self):
        self.login(self.staff)
        payload = {
            "doctor": self.doctor.pk,
            "date": str(self.day),
            "start_time": "11:00",
            "end_time": "11:30",
        }
        r = self.client.post("/api/slots/", payload)
        self.assertEqual(r.status_code, 201)
        payload.update(start_time="11:15", end_time="11:45")
        self.assertEqual(self.client.post("/api/slots/", payload).status_code, 400)
        self.assertEqual(
            self.client.patch(
                f"/api/slots/{r.data['id']}/", {"end_time": "11:40"}
            ).status_code,
            200,
        )
        self.assertEqual(
            self.client.delete(f"/api/slots/{r.data['id']}/").status_code, 204
        )

    def test_invalid_end_time_rejected(self):
        self.login(self.staff)
        self.assertEqual(
            self.client.post(
                "/api/slots/",
                {
                    "doctor": self.doctor.pk,
                    "date": str(self.day),
                    "start_time": "12:00",
                    "end_time": "11:00",
                },
            ).status_code,
            400,
        )

    def test_slot_with_history_protected(self):
        b = self.book().data["booking"]["id"]
        self.client.post(f"/api/appointments/{b}/cancel/")
        self.login(self.staff)
        self.assertEqual(
            self.client.patch(
                f"/api/slots/{self.slot.pk}/", {"end_time": "09:45"}
            ).status_code,
            400,
        )
        self.assertEqual(
            self.client.delete(f"/api/slots/{self.slot.pk}/").status_code, 400
        )
        self.assertEqual(
            self.client.delete(f"/api/doctors/{self.doctor.pk}/").status_code, 400
        )

    def test_delete_unbooked_doctor_and_slots(self):
        self.login(self.staff)
        self.assertEqual(
            self.client.delete(f"/api/doctors/{self.doctor.pk}/").status_code, 204
        )
        self.assertFalse(Appointment.objects.exists())

    def test_staff_sees_and_reschedules_other_patient_booking(self):
        b = self.book().data["booking"]["id"]
        self.login(self.staff)
        self.assertEqual(len(self.client.get("/api/appointments/").data), 1)
        self.assertEqual(
            self.client.patch(
                f"/api/appointments/{b}/", {"appointment": self.second.pk}
            ).status_code,
            200,
        )
        self.assertEqual(
            self.client.post(f"/api/appointments/{b}/cancel/").status_code, 200
        )

    def test_deactivation_revokes_patient_token(self):
        self.login()
        key = Token.objects.get(user=self.patient).key
        self.login(self.staff)
        self.assertEqual(
            self.client.patch(
                f"/api/patients/{self.patient.pk}/", {"is_active": False}
            ).status_code,
            200,
        )
        self.client.credentials(HTTP_AUTHORIZATION="Token " + key)
        self.assertEqual(self.client.get("/api/auth/me/").status_code, 401)
        self.assertEqual(
            self.client.post(
                "/api/auth/login/", {"username": "patient", "password": "test-care-683"}
            ).status_code,
            400,
        )

    def test_patient_management_cannot_promote_or_target_staff(self):
        self.login(self.staff)
        self.client.patch(
            f"/api/patients/{self.patient.pk}/",
            {"is_staff": True, "email": "changed@example.test"},
        )
        self.patient.refresh_from_db()
        self.assertFalse(self.patient.is_staff)
        self.assertEqual(self.patient.email, "changed@example.test")
        self.assertEqual(
            self.client.patch(
                f"/api/patients/{self.staff.pk}/", {"is_active": False}
            ).status_code,
            404,
        )

    def test_cancelled_booking_cannot_be_reactivated(self):
        b = self.book().data["booking"]["id"]
        self.client.post(f"/api/appointments/{b}/cancel/")
        self.assertEqual(
            self.client.patch(
                f"/api/appointments/{b}/", {"appointment": self.second.pk}
            ).status_code,
            400,
        )

    def test_invalid_filters_return_validation_error(self):
        self.assertEqual(self.client.get("/api/slots/?date=invalid").status_code, 400)
        self.assertEqual(self.client.get("/api/slots/?doctor=invalid").status_code, 400)

    def test_django_admin_not_exposed(self):
        self.assertEqual(self.client.get("/admin/").status_code, 404)


# SQLite cannot exercise PostgreSQL row locks. CI runs this real race test on PostgreSQL.


@skipUnless(connection.vendor == "postgresql", "Requires PostgreSQL row locking")
class ConcurrentBookingTests(APITransactionTestCase):
    def test_two_simultaneous_requests_confirm_exactly_one_booking(self):
        doctor = Doctor.objects.create(name="Dr Concurrent", speciality="General")
        slot = Appointment.objects.create(
            doctor=doctor,
            date=timezone.localdate() + timedelta(days=4),
            start_time=time(9),
            end_time=time(9, 30),
        )
        tokens = [
            Token.objects.create(
                user=User.objects.create_user(f"racer{i}", password="race-test-883")
            ).key
            for i in range(2)
        ]
        barrier = Barrier(2)

        def request_booking(key):
            close_old_connections()
            try:
                client = APIClient()
                client.credentials(HTTP_AUTHORIZATION="Token " + key)
                barrier.wait(timeout=10)
                return client.post(
                    "/api/appointments/", {"appointment": slot.pk}
                ).status_code
            finally:
                connection.close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            codes = list(pool.map(request_booking, tokens))
        self.assertEqual(sorted(codes), [201, 400])
        self.assertEqual(
            Booking.objects.filter(appointment=slot, status="confirmed").count(), 1
        )
