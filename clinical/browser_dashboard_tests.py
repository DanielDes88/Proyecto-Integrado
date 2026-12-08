"""Pruebas de navegación y filtros con Chromium (requirements-test.txt)."""
import csv
import os
from datetime import timedelta
from io import BytesIO, StringIO
from pathlib import Path

from django.contrib.auth import get_user_model
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.utils import timezone
from playwright.sync_api import expect, sync_playwright
from openpyxl import load_workbook
from pypdf import PdfReader

from .models import Appointment, DemoWorkspace, Review, Service, UserProfile


class AdminDashboardBrowserTests(StaticLiveServerTestCase):
    def setUp(self):
        super().setUp()
        workspace = DemoWorkspace.objects.create()
        users = {}
        for username, first, last, role in [
            ("dashboard-admin", "Daniel", "Administrador", "admin"),
            ("dashboard-pro-1", "Catalina", "Hadad", "profesional"),
            ("dashboard-pro-2", "María", "González", "profesional"),
            ("dashboard-patient", "Teresa", "Cortés", "paciente"),
        ]:
            user = get_user_model().objects.create_user(username,password="DashboardTest123!",first_name=first,last_name=last)
            UserProfile.objects.create(user=user,workspace=workspace,role=role)
            users[username]=user
        self.professional = users["dashboard-pro-1"]
        self.services = [Service.objects.create(name=name, category=category, price=price, duration=30, code=f"DASH-BROWSER-{i}",description="Servicio de prueba") for i,(name,category,price) in enumerate([
            ("Curaciones", "Enfermería", 18000), ("Vacunación", "Vacunas", 24000), ("Control de signos vitales", "Enfermería", 12000),
        ])]
        self.target = None
        for n in range(13):
            status=["Finalizada","Confirmada","En camino","En atención","Cancelada"][n%5]
            paid=n%4!=1
            appointment=Appointment.objects.create(
                workspace=workspace,service=self.services[n%3],patient=users["dashboard-patient"],
                professional=self.professional if n%2==0 else users["dashboard-pro-2"],
                date=timezone.localdate()+timedelta(days=n*9-70),time="10:00",address="Domicilio de prueba",
                price=self.services[n%3].price,duration=30,status=status,paid=paid,payment_status="paid" if paid else "pending",
            )
            if n==0:
                self.target=appointment
                Review.objects.create(appointment=appointment,professional=self.professional,rating=5,comment="Buena atención",status="Aprobado")
        self.pw=sync_playwright().start()
        self.addCleanup(self.pw.stop)
        self.browser=self.pw.chromium.launch(executable_path=os.environ.get("PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH") or None)
        self.addCleanup(self.browser.close)
        self.context=self.browser.new_context(viewport={"width":1440,"height":1100},locale="es-CL")
        self.addCleanup(self.context.close)
        self.page=self.context.new_page()
        self.page.set_default_timeout(10000)
        self.errors=[]
        self.page.on("pageerror",lambda error:self.errors.append(str(error)))
        # Puede verificarse también con la misma copia de Bootstrap 5.3.3 del portal.
        bootstrap_css=os.environ.get("DASHBOARD_QA_BOOTSTRAP_CSS")
        self.page.route("https://cdn.jsdelivr.net/**",lambda route:route.fulfill(path=bootstrap_css,content_type="text/css") if bootstrap_css else route.abort())
        self.page.goto(self.live_server_url+"/login/")
        self.page.get_by_label("Nombre de usuario").fill("dashboard-admin")
        self.page.get_by_label("Contraseña",exact=True).fill("DashboardTest123!")
        self.page.get_by_role("button",name="Iniciar sesión →",exact=True).click()
        self.page.wait_for_url("**/portal/admin/")
        expect(self.page.get_by_role("heading",name="13 atenciones encontradas",exact=True)).to_be_visible()

    def apply(self):
        self.page.get_by_role("button",name="Aplicar filtros",exact=True).click()
        expect(self.page.locator("#dash-loading")).to_contain_text("Última actualización")

    def test_filters_details_csv_empty_result_and_date_validation(self):
        self.page.get_by_label("Profesional",exact=True).select_option(str(self.professional.pk))
        self.page.get_by_label("Servicio",exact=True).select_option(str(self.services[0].pk))
        self.page.get_by_label("Estado de atención",exact=True).select_option("Finalizada")
        self.apply()
        expect(self.page.get_by_role("heading",name="1 atención encontrada",exact=True)).to_be_visible()
        self.page.get_by_role("button",name=f"Ver detalle de {self.target.code}",exact=True).click()
        expect(self.page.get_by_role("dialog")).to_contain_text("Domicilio de prueba")
        self.page.get_by_role("button",name="Cerrar",exact=True).click()
        with self.page.expect_download() as info:
            self.page.get_by_role("link",name="Exportar CSV ↓",exact=True).click()
        rows=list(csv.reader(StringIO(Path(info.value.path()).read_text(encoding="utf-8-sig")),delimiter=";"))
        self.assertEqual(len(rows),2)
        self.assertEqual(rows[1][0],self.target.code)
        self.page.get_by_label("Buscar",exact=True).fill("no existe este paciente")
        self.apply()
        expect(self.page.get_by_role("heading",name="0 atenciones encontradas",exact=True)).to_be_visible()
        self.page.get_by_role("button",name="Limpiar filtros",exact=True).click()
        expect(self.page.get_by_role("heading",name="13 atenciones encontradas",exact=True)).to_be_visible()
        self.page.get_by_label("Desde",exact=True).fill("2026-12-31")
        self.page.get_by_label("Hasta",exact=True).fill("2026-01-01")
        self.apply()
        expect(self.page.get_by_role("alert")).to_contain_text("La fecha desde no puede ser posterior")
        expect(self.page.get_by_label("Desde",exact=True)).to_have_value("2026-12-31")
        self.assertEqual(self.errors,[])

    def test_pagination_navigation_preserves_filters_and_network_recovery(self):
        self.page.get_by_role("button",name="Siguiente →",exact=True).click()
        expect(self.page.locator(".dash-pagination")).to_contain_text("Página 2 de 2")
        self.page.get_by_label("Buscar",exact=True).fill("Teresa")
        self.apply()
        self.page.locator('#roleNav a[data-page="reportes"]').click()
        expect(self.page.get_by_label("Buscar",exact=True)).to_have_value("Teresa")
        expect(self.page.get_by_role("heading",name="13 atenciones encontradas",exact=True)).to_be_visible()
        self.page.route("**/api/admin/dashboard/**",lambda route:route.abort())
        self.page.get_by_role("button",name="Actualizar",exact=True).click()
        expect(self.page.get_by_role("alert")).to_contain_text("No se pudo actualizar")
        self.page.unroute("**/api/admin/dashboard/**")
        self.page.get_by_role("button",name="Reintentar",exact=True).click()
        expect(self.page.get_by_role("alert")).to_have_count(0)
        self.page.get_by_label("Buscar",exact=True).fill("Borrador sin aplicar")
        self.page.evaluate("window.dispatchEvent(new Event('focus'))")
        expect(self.page.get_by_label("Buscar",exact=True)).to_have_value("Borrador sin aplicar")
        self.assertEqual(self.errors,[])

    def test_desktop_and_mobile_layout_and_chart_interactions(self):
        self.page.get_by_role("button",name="Pagos",exact=True).click()
        expect(self.page.get_by_role("button",name="Pagos",exact=True)).to_have_attribute("aria-pressed","true")
        self.page.get_by_role("button",name="Todo el historial",exact=True).click()
        expect(self.page.locator("#dash-loading")).to_contain_text("Última actualización")
        screenshots=os.environ.get("DASHBOARD_QA_SCREENSHOTS")
        if screenshots:
            Path(screenshots).mkdir(parents=True,exist_ok=True)
            self.page.screenshot(path=str(Path(screenshots)/"dashboard-desktop.png"),full_page=True)
        for width,height in [(1440,1100),(768,1024),(390,844)]:
            self.page.set_viewport_size({"width":width,"height":height})
            if screenshots:
                self.page.screenshot(path=str(Path(screenshots)/f"dashboard-{width}.png"),full_page=True)
            bounds=self.page.evaluate("""() => ({inner:innerWidth,body:document.body.scrollWidth,root:document.documentElement.scrollWidth,overflow:getComputedStyle(document.body).overflowX,items:[...document.querySelectorAll('body *')].filter(e=>e.getBoundingClientRect().right>innerWidth+1).slice(0,15).map(e=>({selector:e.className||e.tagName,width:e.getBoundingClientRect().width,right:e.getBoundingClientRect().right,parent:e.parentElement.className,parentOverflow:getComputedStyle(e.parentElement).overflowX}))})""")
            self.assertLessEqual(self.page.evaluate("document.documentElement.scrollWidth"),width+2,str(bounds))
            expect(self.page.get_by_label("Profesional",exact=True)).to_be_visible()
        if screenshots:
            self.page.screenshot(path=str(Path(screenshots)/"dashboard-mobile.png"),full_page=True)
        self.page.locator('[data-dash-action="status"][data-value="Finalizada"]').click()
        expect(self.page.get_by_label("Estado de atención",exact=True)).to_have_value("Finalizada")
        expect(self.page.get_by_role("heading",name="3 atenciones encontradas",exact=True)).to_be_visible()
        self.assertEqual(self.errors,[])

    def test_pdf_and_excel_downloads_use_applied_filters_and_billing_exports_all(self):
        self.page.get_by_label("Buscar",exact=True).fill(self.target.code)
        for fmt in ["pdf","xlsx"]:
            expect(self.page.locator(f'[data-dash-export="{fmt}"]')).to_have_attribute("aria-disabled","true")
        self.apply()
        expect(self.page.get_by_role("heading",name="1 atención encontrada",exact=True)).to_be_visible()
        with self.page.expect_download() as info:
            self.page.get_by_role("link",name="Exportar PDF",exact=True).click()
        download=info.value
        self.assertTrue(download.suggested_filename.endswith(".pdf"))
        pdf=PdfReader(download.path())
        text="\n".join(page.extract_text() for page in pdf.pages)
        self.assertIn(self.target.code,text)
        self.assertIn("Filtros aplicados",text)
        with self.page.expect_download() as info:
            self.page.get_by_role("link",name="Exportar pagos a Excel",exact=True).click()
        self.assertTrue(info.value.suggested_filename.endswith(".xlsx"))
        wb=load_workbook(BytesIO(Path(info.value.path()).read_bytes()))
        self.assertEqual(wb["Pagos"].max_row,8)
        self.assertEqual(wb["Pagos"]["B8"].value,self.target.code)
        self.page.locator('#roleNav a[data-page="facturacion"]').click()
        expect(self.page.get_by_role("heading",name="Registro de pagos",exact=True)).to_be_visible()
        with self.page.expect_download() as info:
            self.page.get_by_role("link",name="Exportar pagos a Excel",exact=True).click()
        wb=load_workbook(BytesIO(Path(info.value.path()).read_bytes()))
        self.assertEqual(wb["Pagos"].max_row,20)
        self.page.locator('#roleNav a[data-page="inicio"]').click()
        expect(self.page.get_by_label("Buscar",exact=True)).to_have_value(self.target.code)
        expect(self.page.get_by_role("heading",name="1 atención encontrada",exact=True)).to_be_visible()
        self.assertEqual(self.errors,[])

    def test_report_download_error_can_be_retried_without_leaving_dashboard(self):
        self.page.route("**/api/admin/reports/export/**",lambda route:route.fulfill(status=503,content_type="application/json",body='{"error":"Informe temporalmente no disponible"}'))
        link=self.page.get_by_role("link",name="Exportar PDF",exact=True)
        link.click()
        expect(self.page.locator("#toast")).to_contain_text("Informe temporalmente no disponible")
        expect(link).to_have_attribute("aria-disabled","false")
        expect(link).not_to_have_attribute("aria-busy","true")
        self.page.unroute("**/api/admin/reports/export/**")
        with self.page.expect_download() as info:
            link.click()
        self.assertTrue(Path(info.value.path()).read_bytes().startswith(b"%PDF"))
        self.assertTrue(self.page.url.endswith("/portal/admin/"))
        self.assertEqual(self.errors,[])
