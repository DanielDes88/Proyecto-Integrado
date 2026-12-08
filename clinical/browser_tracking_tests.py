"""Seguimiento desde el detalle del paciente, con Maps y Routes simulados."""
import os
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.test import override_settings
from django.utils import timezone
from playwright.sync_api import expect, sync_playwright

from .models import Appointment, DemoWorkspace, Service, TripLocation, UserProfile


MAPS_STUB = """
(() => {
    const state = window.__mapsMock = {markers: []};
    class Map {
        constructor(element, options) {
            state.map = this; state.options = options;
            element.dataset.mapInitialized = 'true';
        }
        setCenter(point) {state.center = point;}
        setZoom(zoom) {state.zoom = zoom;}
        getBounds() {return null;}
        fitBounds(bounds) {state.bounds = bounds.points;}
        panTo(point) {state.center = point;}
    }
    class AdvancedMarkerElement {
        constructor(options) {Object.assign(this, options); state.markers.push(this);}
    }
    class PinElement {constructor() {this.element = document.createElement('span');}}
    class LatLngBounds {
        constructor() {this.points = [];}
        extend(point) {this.points.push(point);}
    }
    window.google = {maps: {
        LatLngBounds,
        importLibrary: async name => name === 'maps' ? {Map} : {AdvancedMarkerElement, PinElement},
    }};
    window[new URL(document.currentScript.src).searchParams.get('callback')]();
})();
"""


@override_settings(GOOGLE_MAPS_BROWSER_KEY="browser-test-key", GOOGLE_MAPS_MAP_ID="map-test", GOOGLE_MAPS_ROUTES_KEY="routes-test-key")
class PatientDetailTrackingBrowserTests(StaticLiveServerTestCase):
    def setUp(self):
        super().setUp()
        self.workspace=DemoWorkspace.objects.create()
        self.users={}
        for username,name,role in [("tracking-patient","Paciente Prueba","paciente"),
                                   ("tracking-pro-1","Catalina Hadad","profesional"),
                                   ("tracking-pro-2","María González","profesional")]:
            user=get_user_model().objects.create_user(username,password="TrackingTest123!",first_name=name)
            UserProfile.objects.create(user=user,workspace=self.workspace,role=role)
            self.users[username]=user
        service=Service.objects.create(name="Control de signos vitales",category="Controles",price=15000,duration=30,
                                       code="TRACKING-DETAIL",description="Servicio de prueba")
        self.visits=[]
        for index,status in enumerate(["En camino","En camino","Confirmada","En atención","Finalizada","Cancelada"]):
            visit=Appointment.objects.create(workspace=self.workspace,service=service,patient=self.users["tracking-patient"],
                professional=self.users["tracking-pro-2"] if index==1 else self.users["tracking-pro-1"],
                date=timezone.localdate()+timedelta(days=index+1),time="10:00",address="Domicilio de demostración",
                status=status,price=15000,duration=30,paid=True,payment_status="paid")
            self.visits.append(visit)
            if status=="En camino":
                TripLocation.objects.create(appointment=visit,share_id=uuid.uuid4(),latitude=-33.45-index*.01,
                                            longitude=-70.66-index*.01,received_at=timezone.now())
        self.target=self.visits[1]
        self.routes_patch=patch("clinical.tracking.compute_eta",return_value=420)
        self.compute_eta=self.routes_patch.start()
        self.addCleanup(self.routes_patch.stop)
        self.pw=sync_playwright().start()
        self.addCleanup(self.pw.stop)
        self.browser=self.pw.chromium.launch(executable_path=os.environ.get("PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH") or None)
        self.addCleanup(self.browser.close)
        self.context=self.browser.new_context(viewport={"width":1440,"height":1000},locale="es-CL")
        self.addCleanup(self.context.close)
        self.page=self.context.new_page()
        self.page.clock.install()
        self.page.set_default_timeout(10000)
        self.errors=[];self.polls=[];self.maps_requests=[]
        self.page.on("pageerror",lambda error:self.errors.append(str(error)))
        self.page.on("request",lambda request:self.polls.append(request.url) if request.url.endswith("/api/tracking/") else None)
        css=os.environ.get("DASHBOARD_QA_BOOTSTRAP_CSS")
        self.page.route("https://cdn.jsdelivr.net/**",lambda route:route.fulfill(path=css,content_type="text/css") if css else route.abort())
        def maps(route):
            self.maps_requests.append(route.request.url)
            route.fulfill(content_type="application/javascript",body=MAPS_STUB)
        self.page.route("https://maps.googleapis.com/maps/api/js**",maps)
        self.login("tracking-patient","paciente")

    def login(self,username,role):
        self.page.goto(self.live_server_url+"/login/")
        self.page.get_by_label("Nombre de usuario").fill(username)
        self.page.get_by_label("Contraseña",exact=True).fill("TrackingTest123!")
        self.page.get_by_role("button",name="Iniciar sesión →",exact=True).click()
        self.page.wait_for_url(f"**/portal/{role}/")

    def detail(self,visit):
        self.page.goto(self.live_server_url+"/portal/paciente/#pagos")
        self.page.locator(f'button[data-action="detail"][data-id="{visit.code}"]').click()
        expect(self.page.get_by_role("dialog")).to_contain_text(visit.code)

    def open_tracking(self):
        self.page.get_by_role("button",name="Ver tracking del profesional",exact=True).click()

    def change_data(self,callback):
        # Django protege el ORM mientras Playwright utiliza el bucle async del hilo.
        with ThreadPoolExecutor(max_workers=1) as executor:
            executor.submit(callback).result()

    def test_selected_visit_map_eta_toggle_close_and_profile_keep_working(self):
        self.detail(self.target)
        self.open_tracking()
        expect(self.page.locator("#appointmentTracking .tracking-eta")).to_have_text("Llegada estimada en 7 min.")
        expect(self.page.locator("#appointmentTracking .tracking-trip")).to_have_text(self.target.code+" · María González")
        expect(self.page.locator("#appointmentTracking select")).to_be_hidden()
        markers=self.page.evaluate("window.__mapsMock.markers.map(m=>({position:m.position,attached:!!m.map}))")
        self.assertEqual(markers[0]["position"],{"lat":-33.46,"lng":-70.67})
        self.assertTrue(markers[0]["attached"])
        self.assertEqual(self.compute_eta.call_count,1)
        self.page.get_by_role("button",name="Ocultar seguimiento",exact=True).click()
        expect(self.page.locator("#appointmentTracking .tracking-panel")).to_have_count(0)
        self.open_tracking()
        expect(self.page.locator("#appointmentTracking .tracking-eta")).to_have_text("Llegada estimada en 7 min.")
        self.assertEqual(self.compute_eta.call_count,1)
        self.page.get_by_role("button",name="Entendido",exact=True).click()
        count=len(self.polls)
        self.page.clock.run_for(6000)
        self.assertEqual(len(self.polls),count)
        self.page.goto(self.live_server_url+"/portal/paciente/#perfil")
        expect(self.page.locator("#patientTracking select option")).to_have_count(2)
        expect(self.page.get_by_role("heading",name="Seguimiento de mi visita",exact=True)).to_be_visible()
        expect(self.page.locator("#patientTracking .tracking-map")).to_be_visible()
        self.assertEqual(self.errors,[])

    def test_waiting_location_then_live_and_finished_visit_never_switches_to_another(self):
        # El listado ya estaba cargado: abrir el detalle consulta el estado reciente.
        self.change_data(lambda:Appointment.objects.filter(pk=self.target.pk).update(status="Confirmada"))
        self.detail(self.target)
        expect(self.page.get_by_role("button",name="Ver tracking del profesional",exact=True)).to_have_count(0)
        self.page.get_by_role("button",name="Entendido",exact=True).click()
        self.change_data(lambda:Appointment.objects.filter(pk=self.target.pk).update(status="En camino"))
        self.change_data(lambda:TripLocation.objects.filter(appointment_id=self.target.pk).update(received_at=timezone.now()-timedelta(seconds=46)))
        self.detail(self.target)
        self.open_tracking()
        expect(self.page.locator("#appointmentTracking .tracking-eta")).to_contain_text("Esperando una ubicación reciente")
        expect(self.page.locator("#appointmentTracking .tracking-map")).to_be_hidden()
        self.change_data(lambda:TripLocation.objects.update_or_create(appointment_id=self.target.pk,defaults={
            "share_id":uuid.uuid4(),"latitude":-33.46,"longitude":-70.67,"received_at":timezone.now()}))
        self.page.clock.run_for(6000)
        expect(self.page.locator("#appointmentTracking .tracking-eta")).to_have_text("Llegada estimada en 7 min.")
        self.change_data(lambda:Appointment.objects.filter(pk=self.target.pk).update(status="En atención"))
        self.page.clock.run_for(6000)
        expect(self.page.locator("#appointmentTracking .tracking-eta")).to_contain_text("seguimiento de esta atención no está activo")
        expect(self.page.locator("#appointmentTracking .tracking-map")).to_be_hidden()
        expect(self.page.locator("#appointmentTracking .tracking-trip")).to_be_empty()
        self.assertTrue(self.page.evaluate("window.__mapsMock.markers.every(m=>m.map===null)"))
        self.assertEqual(self.errors,[])

    @override_settings(GOOGLE_MAPS_BROWSER_KEY="")
    def test_button_only_for_en_route_and_missing_key_message(self):
        self.page.reload()  # Carga el bootstrap con la configuración de este caso.
        for visit in self.visits[2:]:
            self.detail(visit)
            expect(self.page.get_by_role("button",name="Ver tracking del profesional",exact=True)).to_have_count(0)
            self.page.get_by_role("button",name="Entendido",exact=True).click()
        self.detail(self.target)
        self.open_tracking()
        expect(self.page.locator("#appointmentTracking .tracking-map-status")).to_contain_text("requiere una clave de navegador")
        self.assertEqual(self.maps_requests,[])
        self.page.get_by_role("button",name="Entendido",exact=True).click()
        self.page.get_by_role("button",name="Cerrar sesión ↗",exact=True).click()
        self.login("tracking-pro-1","profesional")
        self.page.goto(self.live_server_url+"/portal/profesional/#profesional")
        self.page.locator(f'button[data-action="detail"][data-id="{self.visits[0].code}"]').click()
        expect(self.page.get_by_role("button",name="Ver tracking del profesional",exact=True)).to_have_count(0)
        self.assertEqual(self.errors,[])

    def test_mobile_detail_and_network_recovery(self):
        self.page.set_viewport_size({"width":390,"height":844})
        self.detail(self.target)
        self.open_tracking()
        expect(self.page.locator("#appointmentTracking .tracking-eta")).to_have_text("Llegada estimada en 7 min.")
        self.assertLessEqual(self.page.evaluate("document.documentElement.scrollWidth"),392)
        self.assertTrue(self.page.locator("#modal").evaluate("el=>el.scrollWidth<=el.clientWidth+2"))
        folder=os.environ.get("TRACKING_QA_SCREENSHOTS")
        if folder:
            Path(folder).mkdir(parents=True,exist_ok=True)
            self.page.screenshot(path=str(Path(folder)/"tracking-detail-mobile.png"),full_page=True)
        self.page.route("**/api/tracking/",lambda route:route.fulfill(status=503,content_type="application/json",body='{"error":"Sin conexión"}'))
        self.page.clock.run_for(6000)
        expect(self.page.locator("#appointmentTracking .tracking-eta")).to_contain_text("No se pudo consultar la ubicación")
        expect(self.page.locator("#appointmentTracking .tracking-map")).to_be_hidden()
        self.page.unroute("**/api/tracking/")
        self.page.clock.run_for(6000)
        expect(self.page.locator("#appointmentTracking .tracking-map")).to_be_visible()
        self.page.keyboard.press("Escape")
        expect(self.page.get_by_role("dialog")).to_have_count(0)
        count=len(self.polls)
        self.page.clock.run_for(6000)
        self.assertEqual(len(self.polls),count)
        self.assertEqual(self.errors,[])
