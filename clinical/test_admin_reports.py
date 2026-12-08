"""Exportaciones administrativas sobre la versión de agendamiento actual."""
import os
from datetime import timedelta
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from openpyxl import load_workbook
from pypdf import PdfReader

from .models import Appointment, DemoWorkspace, Review, Service, Transaction, UserProfile


class AdminReportTests(TestCase):
    url="/api/admin/reports/export/"

    @classmethod
    def setUpTestData(cls):
        cls.workspace=DemoWorkspace.objects.create()
        cls.foreign_workspace=DemoWorkspace.objects.create()
        cls.users={}
        for username,first,role,workspace in [
            ("export-admin","Daniel","admin",cls.workspace),
            ("export-patient-1","Paciente Uno","paciente",cls.workspace),
            ("export-patient-2","Paciente Dos","paciente",cls.workspace),
            ("export-pro-1","Catalina Hadad","profesional",cls.workspace),
            ("export-pro-2","María González","profesional",cls.workspace),
            ("foreign-export-admin","Usuario de otro espacio","admin",cls.foreign_workspace),
        ]:
            user=get_user_model().objects.create_user(username,first_name=first)
            UserProfile.objects.create(user=user,role=role,workspace=workspace,bill_sent=username=="export-pro-1")
            cls.users[username]=user
        cls.service=Service.objects.create(name="Control de signos vitales",category="Controles",price=15000,duration=30,code="EXPORT-1",description="Servicio de prueba")
        cls.other_service=Service.objects.create(name="Curación avanzada",category="Enfermería",price=25000,duration=60,code="EXPORT-2",description="Otro servicio")
        cls.appointments=[]
        rows=[("Finalizada",10000,True,cls.service,"export-pro-1","export-patient-1",-65),
              ("Confirmada",20000,False,cls.other_service,"export-pro-1","export-patient-2",2),
              ("Cancelada",5000,True,cls.service,"export-pro-2","export-patient-1",-30),
              ("En camino",30000,True,cls.other_service,"export-pro-2","export-patient-2",0),
              ("Finalizada",10001,True,cls.service,"export-pro-1","export-patient-1",-1)]
        for n,(status,price,paid,service,pro,patient,delta) in enumerate(rows):
            a=Appointment.objects.create(workspace=cls.workspace,service=service,professional=cls.users[pro],patient=cls.users[patient],
                date=timezone.localdate()+timedelta(days=delta),time="10:00",status=status,price=price,duration=30,
                paid=paid,payment_status="paid" if paid else "pending",address="Domicilio de prueba "+str(n),
                flow_order="FLOW-ORDER-"+str(n),flow_token="CONFIDENTIAL_FLOW_TOKEN_"+str(n))
            cls.appointments.append(a)
        for status in ["pending","rejected","paid"]:
            Transaction.objects.create(appointment=cls.appointments[0],amount=10000,status=status,flow_order="INTENTO-"+status,
                                       flow_token="SECRET_TRANSACTION_TOKEN_"+status)
        Review.objects.create(appointment=cls.appointments[0],professional=cls.users["export-pro-1"],rating=5,comment="Atención cálida y profesional.",status="Aprobado")
        Review.objects.create(appointment=cls.appointments[4],professional=cls.users["export-pro-1"],rating=4,comment="COMENTARIO_PENDIENTE_PRIVADO",status="Pendiente")
        cls.foreign=Appointment.objects.create(workspace=cls.foreign_workspace,service=cls.service,date=timezone.localdate(),time="10:00",status="Finalizada",price=999999,duration=30,address="DIRECCION_OTRO_ESPACIO")

    def setUp(self):
        self.client.force_login(self.users["export-admin"])

    def export(self,report="dashboard",**params):
        file_format="pdf" if report=="dashboard" else "xlsx"
        response=self.client.get(self.url,{"report":report,"format":file_format,**params})
        self.assertEqual(response.status_code,200,response.content.decode() if not response.streaming else "")
        return response,b"".join(response.streaming_content)

    def workbook(self,**params):
        _,content=self.export("payments",**params)
        return load_workbook(BytesIO(content))

    def metrics(self,wb):
        return {wb["Resumen"].cell(row,2).value:wb["Resumen"].cell(row,3).value for row in range(8,wb["Resumen"].max_row+1) if wb["Resumen"].cell(row,2).value}

    def pdf_text(self,content):
        return "\n".join(page.extract_text() for page in PdfReader(BytesIO(content)).pages)

    def test_dashboard_pdf_contains_indicators_charts_and_all_sections(self):
        response,content=self.export()
        self.assertTrue(content.startswith(b"%PDF"))
        self.assertEqual(response["Content-Type"],"application/pdf")
        text=self.pdf_text(content)
        for phrase in ["Indicadores detallados","Evolución mensual","Comparativa por profesional","Comparativa por servicio","Detalle de todas las atenciones","Operación general"]:
            self.assertIn(phrase,text)
        for a in self.appointments:self.assertIn(a.code,text)
        self.assertNotIn("DIRECCION_OTRO_ESPACIO",text)
        self.assertIn("attachment",response["Content-Disposition"])
        self.assertIn("no-store",response["Cache-Control"])
        if os.environ.get("ADMIN_REPORT_QA_OUTPUT"):
            folder=Path(os.environ["ADMIN_REPORT_QA_OUTPUT"]);folder.mkdir(parents=True,exist_ok=True)
            (folder/"dashboard-admin.pdf").write_bytes(content)

    def test_payments_excel_has_real_workbook_numeric_values_and_complete_rows(self):
        response,content=self.export("payments")
        self.assertTrue(content.startswith(b"PK"))
        self.assertIn("spreadsheetml",response["Content-Type"])
        wb=load_workbook(BytesIO(content))
        self.assertEqual(wb.sheetnames,["Resumen","Pagos","Transacciones","Boletas de ejemplo"])
        self.assertEqual(wb["Pagos"].max_row,12)
        self.assertEqual(wb["Transacciones"].max_row,10)
        self.assertEqual(wb["Pagos"].freeze_panes,"C8")
        self.assertEqual(self.metrics(wb)["Importe confirmado"],55001)
        self.assertEqual(self.metrics(wb)["Monto por cobrar"],20000)
        self.assertEqual(self.metrics(wb)["Reservas con pago pendiente"],1)
        self.assertIn("private",response["Cache-Control"])
        if os.environ.get("ADMIN_REPORT_QA_OUTPUT"):
            folder=Path(os.environ["ADMIN_REPORT_QA_OUTPUT"]);folder.mkdir(parents=True,exist_ok=True)
            (folder/"pagos-admin.xlsx").write_bytes(content)

    def test_dashboard_filters_are_applied_to_both_downloads(self):
        target=self.appointments[0]
        params={"professional":self.users["export-pro-1"].pk,"service":self.service.pk,"category":"Controles","status":"Finalizada",
                "payment":"paid","date_from":str(target.date),"date_to":str(target.date),"q":"Paciente Uno","sort":"price_asc"}
        expected=self.client.get("/api/admin/dashboard/",params).json()["summary"]
        wb=self.workbook(**params)
        self.assertEqual(self.metrics(wb)["Atenciones"],expected["total"])
        self.assertEqual(self.metrics(wb)["Importe confirmado"],expected["collected"])
        self.assertEqual(wb["Pagos"].max_row,8)
        self.assertEqual(wb["Pagos"]["B8"].value,target.code)
        _,pdf=self.export(**params)
        text=self.pdf_text(pdf)
        self.assertIn(target.code,text)
        self.assertNotIn(self.appointments[1].code,text)

    def test_export_is_not_limited_to_visible_page(self):
        for n in range(15):
            Appointment.objects.create(workspace=self.workspace,service=self.service,date=timezone.localdate()+timedelta(days=100+n),time="10:00",price=1000,duration=30)
        wb=self.workbook(page=2,page_size=10)
        self.assertEqual(wb["Pagos"].max_row,27)
        self.assertEqual(self.metrics(wb)["Atenciones"],20)
        _,pdf=self.export(page=2,page_size=10)
        text=self.pdf_text(pdf)
        for a in Appointment.objects.filter(workspace=self.workspace):self.assertIn(a.code,text)

    def test_anonymous_patients_and_professionals_cannot_export(self):
        for user in [None,self.users["export-patient-1"],self.users["export-pro-1"]]:
            self.client.logout()
            if user:self.client.force_login(user)
            for report,fmt in [("dashboard","pdf"),("payments","xlsx")]:
                response=self.client.get(self.url,{"report":report,"format":fmt})
                self.assertEqual(response.status_code,403 if user else 401)

    def test_superadministrator_can_export_and_workspace_cannot_be_overridden(self):
        UserProfile.objects.filter(user=self.users["export-admin"]).update(admin_level="super_admin")
        wb=self.workbook(workspace=str(self.foreign_workspace.pk),user_id=self.users["foreign-export-admin"].pk)
        self.assertEqual(self.metrics(wb)["Atenciones"],5)
        values=" ".join(str(cell.value) for ws in wb for row in ws for cell in row)
        self.assertNotIn("DIRECCION_OTRO_ESPACIO",values)
        self.client.force_login(self.users["foreign-export-admin"])
        self.assertEqual(self.metrics(self.workbook())["Atenciones"],1)

    def test_payment_retries_do_not_inflate_totals_and_export_is_read_only(self):
        before=list(Appointment.objects.filter(workspace=self.workspace).order_by("pk").values("pk","status","paid","price","duration"))
        with patch("clinical.flow.get_payment_status") as flow:
            wb=self.workbook()
            self.export()
            flow.assert_not_called()
        self.assertEqual(self.metrics(wb)["Importe confirmado"],55001)
        self.assertEqual(self.metrics(wb)["Pagos confirmados"],4)
        self.assertEqual(self.metrics(wb)["Intentos de transacción registrados"],3)
        after=list(Appointment.objects.filter(workspace=self.workspace).order_by("pk").values("pk","status","paid","price","duration"))
        self.assertEqual(before,after)

    def test_spreadsheet_text_is_literal_and_payment_tokens_are_not_exported(self):
        self.service.name='=HYPERLINK("https://example.invalid")';self.service.save()
        wb=self.workbook()
        for ws in wb:
            for row in ws:
                for cell in row:
                    self.assertNotEqual(cell.data_type,"f")
                    self.assertNotIn("CONFIDENTIAL_FLOW_TOKEN",str(cell.value))
                    self.assertNotIn("SECRET_TRANSACTION_TOKEN",str(cell.value))
        _,pdf=self.export()
        text=self.pdf_text(pdf)
        self.assertIn("HYPERLINK",text)
        self.assertNotIn("CONFIDENTIAL_FLOW_TOKEN",text)
        self.assertNotIn("SECRET_TRANSACTION_TOKEN",text)

    def test_empty_results_and_invalid_inputs(self):
        wb=self.workbook(q="no existe este nombre")
        self.assertEqual(self.metrics(wb)["Atenciones"],0)
        self.assertEqual(wb["Pagos"]["B8"].value,"Sin registros para los filtros aplicados.")
        _,pdf=self.export(q="no existe este nombre")
        self.assertIn("Sin registros",self.pdf_text(pdf))
        for params in [{"format":"exe"},{"report":"dashboard","format":"xlsx"},{"report":"payments","format":"pdf"},
                       {"status":"inventado"},{"date_from":"2026-02-30"},{"date_from":"2026-12-31","date_to":"2026-01-01"}]:
            self.assertEqual(self.client.get(self.url,params).status_code,400)
        self.assertEqual(self.client.post(self.url).status_code,405)

    def test_current_service_edits_do_not_change_historical_payment_exports(self):
        self.service.price=80000;self.service.duration=180;self.service.save()
        wb=self.workbook(q=self.appointments[0].code)
        self.assertEqual(wb["Pagos"]["K8"].value,10000)
        self.assertEqual(wb["Pagos"]["L8"].value,30)
        self.assertIsNotNone(wb["Pagos"]["C8"].value.year)
