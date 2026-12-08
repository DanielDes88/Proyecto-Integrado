import json
import uuid
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.utils import timezone

from .demo import DemoError, create_reservation
from .models import Appointment, Availability, DemoWorkspace, ProfessionalService, Service, UserProfile


class BookingAvailabilityTests(TestCase):
    def setUp(self):
        self.workspace = DemoWorkspace.objects.create()
        user_model = get_user_model()
        self.patient = user_model.objects.create_user("booking-patient")
        self.professional = user_model.objects.create_user("booking-professional", first_name="Ada", last_name="Lovelace")
        self.other_professional = user_model.objects.create_user("booking-professional-2", first_name="Grace", last_name="Hopper")
        UserProfile.objects.create(user=self.patient, role="paciente", workspace=self.workspace)
        UserProfile.objects.create(user=self.professional, role="profesional", workspace=self.workspace)
        UserProfile.objects.create(user=self.other_professional, role="profesional", workspace=self.workspace)
        self.service = Service.objects.create(
            name="Atención extendida",
            code="BOOK-01",
            category="Enfermería",
            price=20000,
            duration=60,
            description="Atención de prueba.",
        )
        self.first_offer = ProfessionalService.objects.create(
            professional=self.professional, service=self.service,
        )
        self.second_offer = ProfessionalService.objects.create(
            professional=self.other_professional, service=self.service,
        )
        self.day = timezone.localdate() + timedelta(days=2)
        self.weekday = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"][self.day.weekday()]
        for professional in (self.professional, self.other_professional):
            Availability.objects.create(
                workspace=self.workspace,
                professional=professional,
                weekday=self.weekday,
                start="09:00",
                end="11:00",
            )
        self.client = Client()
        self.client.force_login(self.patient)

    def reservation(self, professional, hour="09:00"):
        return create_reservation(self.workspace, {
            "service": self.service.pk,
            "professional": professional.pk,
            "date": self.day.isoformat(),
            "time": hour,
            "address": "Domicilio de demostración",
            "accepted": True,
            "payment_key": str(uuid.uuid4()),
        }, self.patient)

    def test_availability_filters_services_and_existing_professional_bookings(self):
        first = self.reservation(self.professional)
        self.second_offer.active = False
        self.second_offer.save(update_fields=["active"])

        response = self.client.get(
            "/api/booking/availability/",
            {"service": self.service.pk, "date": self.day.isoformat()},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["professionals"], [{
            "id": self.professional.pk,
            "name": "Ada Lovelace",
            "slots": ["10:00"],
        }])
        self.assertTrue(Appointment.objects.filter(pk=first.pk).exists())

    def test_distinct_professionals_can_book_same_time_and_duration_must_fit(self):
        first = self.reservation(self.professional)
        parallel = self.reservation(self.other_professional)

        self.assertEqual(first.time, parallel.time)
        with self.assertRaisesRegex(DemoError, "horario ya no está disponible"):
            self.reservation(self.professional, "09:30")

    def test_removing_availability_does_not_remove_existing_reservation(self):
        appointment = self.reservation(self.professional)
        Availability.objects.filter(
            workspace=self.workspace, professional=self.professional,
        ).delete()

        appointment.refresh_from_db()

        self.assertEqual(appointment.status, "Confirmada")
        self.assertEqual(appointment.professional_id, self.professional.pk)

    def test_professional_can_toggle_own_service_offer(self):
        professional_client = Client()
        professional_client.force_login(self.professional)

        response = professional_client.post(
            "/api/action/",
            json.dumps({
                "action": "service_offer_set",
                "service_id": self.service.pk,
                "active": False,
            }),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["state"]["offered_services"], [])
        self.first_offer.refresh_from_db()
        self.assertFalse(self.first_offer.active)
