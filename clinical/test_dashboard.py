"""Totales, filtros combinados, aislamiento y exportación del dashboard."""
import csv
from datetime import timedelta
from io import StringIO

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from .models import Appointment, DemoWorkspace, Review, Service, Transaction, UserProfile


class AdminDashboardTests(TestCase):
    url = "/api/admin/dashboard/"

    @classmethod
    def setUpTestData(cls):
        cls.workspace = DemoWorkspace.objects.create()
        cls.other_workspace = DemoWorkspace.objects.create()
        cls.today = timezone.localdate()
        cls.users = {}
        for username, role, workspace in [
            ("dash-admin", "admin", cls.workspace),
            ("dash-super", "admin", cls.workspace),
            ("dash-pro-1", "profesional", cls.workspace),
            ("dash-pro-2", "profesional", cls.workspace),
            ("dash-patient-1", "paciente", cls.workspace),
            ("dash-patient-2", "paciente", cls.workspace),
            ("foreign-admin", "admin", cls.other_workspace),
            ("foreign-pro", "profesional", cls.other_workspace),
        ]:
            user = get_user_model().objects.create_user(username, first_name=username, last_name="Apellido")
            UserProfile.objects.create(user=user, role=role, workspace=workspace, admin_level="super_admin" if username=="dash-super" else "normal")
            cls.users[username] = user
        cls.service1 = Service.objects.create(name="Curación", category="Enfermería", price=99999, code="DASH-1", description="Servicio")
        cls.service2 = Service.objects.create(name="Vacuna", category="Vacunas", price=99999, code="DASH-2", description="Servicio")
        cls.retired = Service.objects.create(name="Servicio anterior", category="Histórico", price=99999, code="DASH-3", description="Servicio", is_active=False)
        rows = [
            (cls.service1, -10, "Finalizada", 10000, "paid", "dash-pro-1", "dash-patient-1"),
            (cls.service2, 2, "Confirmada", 20000, "pending", "dash-pro-1", "dash-patient-2"),
            (cls.service1, -3, "Cancelada", 5000, "paid", "dash-pro-2", "dash-patient-1"),
            (cls.service2, 0, "En camino", 30000, "paid", "dash-pro-2", "dash-patient-2"),
            (cls.service1, -2, "Confirmada", 7000, "rejected", None, "dash-patient-1"),
            (cls.retired, -30, "Finalizada", 8000, "paid", "dash-pro-1", None),
        ]
        cls.appointments = []
        for service, offset, status, price, payment, professional, patient in rows:
            cls.appointments.append(Appointment.objects.create(
                workspace=cls.workspace, service=service, date=cls.today+timedelta(days=offset), time="10:00",
                status=status, price=price, duration=30, paid=payment=="paid", payment_status=payment,
                professional=cls.users.get(professional), patient=cls.users.get(patient), address="Domicilio de prueba",
            ))
        cls.foreign = Appointment.objects.create(
            workspace=cls.other_workspace, professional=cls.users["foreign-pro"], service=cls.service1,
            date=cls.today, time="10:00", status="Finalizada", price=999000, duration=30, paid=True, payment_status="paid",
        )
        Review.objects.create(appointment=cls.appointments[0], professional=cls.users["dash-pro-1"], rating=4, comment="Bien", status="Aprobado")
        Review.objects.create(appointment=cls.appointments[5], professional=cls.users["dash-pro-1"], rating=5, comment="Pendiente", status="Pendiente")

    def setUp(self):
        self.client.force_login(self.users["dash-admin"])

    def test_summary_uses_historical_prices_and_does_not_double_count_payment_attempts(self):
        for status in ["pending", "rejected", "paid"]:
            Transaction.objects.create(appointment=self.appointments[0], amount=10000, status=status)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        s = response.json()["summary"]
        for key, expected in {"total":6,"finished":2,"collected":53000,"outstanding":27000,"paid_count":4,"patients":2,"professionals":2,"minutes":150,"rating":4,"review_count":1,"pending_reviews":1,"paid_cancelled":1,"paid_cancelled_amount":5000,"overdue":1,"today":1,"unassigned":1}.items():
            with self.subTest(key=key): self.assertEqual(s[key], expected)
        self.assertIn("no-store", response["Cache-Control"])

    def test_all_filters_combine_and_every_section_uses_the_same_scope(self):
        target = self.appointments[1]
        filters = {
            "date_from":str(target.date), "date_to":str(target.date),
            "professional":self.users["dash-pro-1"].pk, "service":self.service2.pk,
            "category":"Vacunas", "status":"Confirmada", "payment":"pending", "q":"dash-patient-2 Apellido",
        }
        payload = self.client.get(self.url, filters).json()
        self.assertEqual(payload["summary"]["total"], 1)
        self.assertEqual(payload["summary"]["outstanding"], 20000)
        self.assertEqual([row["id"] for row in payload["records"]], [target.pk])
        self.assertEqual(sum(row["total"] for row in payload["trend"]), 1)
        self.assertEqual(sum(row["total"] for row in payload["statuses"]), 1)
        self.assertEqual(sum(row["total"] for row in payload["professionals"]), 1)
        self.assertEqual(sum(row["total"] for row in payload["services"]), 1)

    def test_anonymous_patient_and_professional_cannot_read_or_export(self):
        for user in [None, self.users["dash-patient-1"], self.users["dash-pro-1"]]:
            self.client.logout()
            if user: self.client.force_login(user)
            for params in [{}, {"download":"csv"}]:
                response = self.client.get(self.url, params)
                self.assertEqual(response.status_code, 403 if user else 401)

    def test_superadministrator_can_read_but_other_workspaces_remain_isolated(self):
        self.client.force_login(self.users["dash-super"])
        payload = self.client.get(self.url).json()
        self.assertNotIn(self.foreign.pk, [r["id"] for r in payload["records"]])
        self.assertNotIn(self.users["foreign-pro"].pk, [r["id"] for r in payload["options"]["professionals"]])
        self.assertEqual(self.client.get(self.url, {"professional":self.users["foreign-pro"].pk}).status_code, 400)
        self.client.force_login(self.users["foreign-admin"])
        self.assertEqual(self.client.get(self.url).json()["summary"]["collected"], 999000)

    def test_empty_result_has_zero_totals_and_still_offers_filters(self):
        payload = self.client.get(self.url, {"q":"no-existe-esta-persona"}).json()
        self.assertEqual(payload["summary"]["total"], 0)
        self.assertEqual(payload["summary"]["completion_rate"], 0)
        self.assertEqual(payload["summary"]["average_ticket"], 0)
        self.assertIsNone(payload["summary"]["rating"])
        self.assertEqual(payload["records"], [])
        self.assertTrue(payload["options"]["professionals"])
        self.assertEqual(payload["pagination"]["pages"], 1)

    def test_unassigned_and_retired_service_preserve_history(self):
        payload = self.client.get(self.url, {"professional":"unassigned"}).json()
        self.assertEqual(payload["summary"]["total"], 1)
        self.assertEqual(payload["professionals"][0]["name"], "Sin asignar")
        payload = self.client.get(self.url, {"service":self.retired.pk}).json()
        self.assertEqual(payload["summary"]["collected"], 8000)
        self.assertFalse(payload["records"][0]["service_active"])
        UserProfile.objects.filter(user=self.users["dash-pro-1"]).update(role="paciente")
        payload = self.client.get(self.url, {"professional":self.users["dash-pro-1"].pk}).json()
        self.assertEqual(payload["summary"]["total"], 3)

    def test_invalid_filters_are_rejected_instead_of_returning_unfiltered_data(self):
        for params in [
            {"date_from":"2026-02-30"}, {"date_to":"no"}, {"date_from":"2026-12-02","date_to":"2026-12-01"},
            {"professional":"-1"}, {"service":"99999"}, {"status":"inexistente"},
            {"category":"inexistente"}, {"payment":"inexistente"}, {"page":"0"},
            {"page_size":"999"}, {"sort":"DROP TABLE"}, {"q":"x"*101},
        ]:
            with self.subTest(params=params): self.assertEqual(self.client.get(self.url,params).status_code,400)
        self.assertEqual(self.client.post(self.url).status_code, 405)

    def test_folio_search_and_sorting(self):
        target = self.appointments[0]
        self.assertEqual(self.client.get(self.url,{"q":target.code.lower()}).json()["records"][0]["id"],target.pk)
        payload = self.client.get(self.url,{"sort":"price_desc"}).json()
        self.assertEqual([r["price"] for r in payload["records"]], [30000,20000,10000,8000,7000,5000])

    def test_pagination_never_changes_aggregates_and_csv_exports_all_matches(self):
        for n in range(15):
            Appointment.objects.create(workspace=self.workspace, service=self.service1, date=self.today+timedelta(days=n+100), time="10:00", price=1000, duration=30)
        first = self.client.get(self.url,{"page_size":10}).json()
        second = self.client.get(self.url,{"page_size":10,"page":2}).json()
        self.assertEqual(first["summary"],second["summary"])
        self.assertEqual(first["pagination"]["total"],21)
        self.assertEqual(len(first["records"]),10)
        self.assertFalse({r["id"] for r in first["records"]}&{r["id"] for r in second["records"]})
        response = self.client.get(self.url,{"download":"csv","page":2,"page_size":10})
        text = b"".join(response.streaming_content).decode("utf-8-sig")
        self.assertEqual(len(list(csv.reader(StringIO(text),delimiter=";"))),22)
        self.assertNotIn(self.foreign.code,text)

    def test_csv_matches_filters_and_neutralizes_spreadsheet_formulas(self):
        self.service1.name = '=HYPERLINK("https://example.invalid")'
        self.service1.save()
        response = self.client.get(self.url,{"download":"csv","service":self.service1.pk,"payment":"paid"})
        content = b"".join(response.streaming_content)
        self.assertTrue(content.startswith(b"\xef\xbb\xbf"))
        rows = list(csv.reader(StringIO(content.decode("utf-8-sig")),delimiter=";"))
        self.assertEqual(len(rows),3)
        self.assertTrue(rows[1][3].startswith("'="))
        self.assertEqual(sum(int(row[9]) for row in rows[1:]),15000)
        self.assertIn("attachment",response["Content-Disposition"])

    def test_portal_includes_dashboard_only_for_administrators(self):
        self.assertContains(self.client.get("/portal/admin/"),"admin-dashboard.js")
        self.client.force_login(self.users["dash-patient-1"])
        self.assertNotContains(self.client.get("/portal/paciente/"),"admin-dashboard.js")
