"""Datos de informes: filtros y métricas compartidos con el dashboard."""
import re

from django.utils import timezone

from . import dashboard
from .demo import DemoError, profile
from .models import Appointment, Review, Transaction, UserProfile


TITLES = {"dashboard":"Dashboard de actividad", "payments":"Facturación y pagos"}
ALLOWED = {"admin":{"dashboard","payments"}}
METRICS = [
    ("total","Atenciones","cantidad"), ("finished","Finalizadas","cantidad"),
    ("in_progress","En camino o en atención","cantidad"), ("cancelled","Canceladas","cantidad"),
    ("completion_rate","Tasa de finalización","%"), ("cancellation_rate","Tasa de cancelación","%"),
    ("paid_count","Pagos confirmados","cantidad"), ("collected","Importe confirmado","CLP"),
    ("outstanding","Monto por cobrar","CLP"), ("average_ticket","Promedio por pago confirmado","CLP"),
    ("patients","Pacientes distintos","cantidad"), ("professionals","Profesionales con atenciones","cantidad"),
    ("minutes","Duración total sin canceladas","minutos"), ("rating","Evaluación media aprobada","de 5"),
    ("review_count","Evaluaciones aprobadas","cantidad"), ("pending_reviews","Evaluaciones pendientes","cantidad"),
    ("today","Atenciones activas de hoy","cantidad"), ("overdue","Fecha pasada sin cerrar","cantidad"),
    ("unassigned","Atenciones activas sin profesional","cantidad"),
    ("paid_cancelled","Canceladas con pago confirmado","cantidad"),
    ("paid_cancelled_amount","Importe de canceladas pagadas","CLP"),
]
OVERVIEW = {"accounts":"Cuentas registradas", "patients":"Cuentas de pacientes", "professionals":"Profesionales habilitados",
            "applications_pending":"Postulaciones pendientes", "reviews_pending":"Comentarios por moderar", "bills_sent":"Boletas ficticias marcadas como enviadas"}


def text(value):
    # XML 1.0 (Excel/PDF) no admite estos caracteres de control.
    return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", str(value or ""))


def table(key, title, columns, rows, note=""):
    return {"key":key,"title":title,"columns":columns,"rows":rows,"note":note}


def _filter_labels(filters, options):
    labels = []
    if filters["date_from"] or filters["date_to"]:
        labels.append("Fecha de atención: " + (filters["date_from"] or "sin inicio") + " a " + (filters["date_to"] or "sin límite final"))
    if filters["professional"]:
        name = "Sin asignar" if filters["professional"]=="unassigned" else next(p["name"] for p in options["professionals"] if str(p["id"])==filters["professional"])
        labels.append("Profesional: " + name)
    if filters["service"]:
        labels.append("Servicio: " + next(s["name"] for s in options["services"] if str(s["id"])==filters["service"]))
    for key,label in [("category","Categoría"),("status","Atención"),("q","Búsqueda")]:
        if filters[key]: labels.append(label + ": " + filters[key])
    if filters["payment"]: labels.append("Pago: " + dashboard.PAYMENTS[filters["payment"]])
    return labels or ["Sin filtros adicionales de atenciones."]


def build_report(request, kind):
    p = profile(request.user)
    if kind not in ALLOWED.get(p.role,set()):
        raise DemoError("Tu perfil no tiene permiso para descargar este informe.",403)
    base = Appointment.objects.filter(workspace_id=p.workspace_id)
    options = dashboard._options(base,p.workspace_id)
    qs,filters,sort = dashboard._filtered(request,base,options)
    data=dashboard.analytics(qs,p.workspace_id,include_overview=p.role=="admin")
    # La paginación del portal se excluye expresamente de esta consulta.
    appointments=list(qs.select_related("service","patient","professional").defer("service__image_data"))
    records=[]
    for a in appointments:
        records.append({"code":a.code,"date":a.date,"time":a.time,"service":a.service.name,"category":a.service.category,
                        "patient":dashboard.person_name(a.patient),"professional":dashboard.person_name(a.professional),
                        "status":a.status,"payment":dashboard.PAYMENTS[dashboard.payment_key(a)],"price":a.price,"duration":a.duration,
                        "address":a.address,"flow_order":a.flow_order if p.role!="profesional" else "",
                        "notice":a.patient_notice,"created_at":timezone.localtime(a.created_at),"pk":a.pk})
    transactions=[]
    if p.role!="profesional":
        for t in Transaction.objects.filter(appointment__in=qs.order_by()).select_related("appointment__service","appointment__patient","appointment__professional").defer("appointment__service__image_data").order_by("-created_at","-pk"):
            transactions.append({"id":t.pk,"code":t.appointment.code,"created_at":timezone.localtime(t.created_at),
                                 "flow_order":t.flow_order,"amount":t.amount,"status":dashboard.PAYMENTS.get(t.status,t.status),
                                 "service":t.appointment.service.name,"patient":dashboard.person_name(t.appointment.patient),
                                 "professional":dashboard.person_name(t.appointment.professional)})
    reviews_qs=Review.objects.filter(appointment__in=qs.order_by()).select_related("appointment","professional").order_by("created_at","pk")
    reviews=[{"code":r.appointment.code,"created_at":timezone.localtime(r.created_at),"professional":dashboard.person_name(r.professional),
              "rating":r.rating,"comment":r.comment,"status":r.status} for r in reviews_qs]
    metrics=[{"label":label,"value":data["summary"][key]/100 if unit=="%" else data["summary"][key],"unit":unit}
             for key,label,unit in METRICS if key in data["summary"]]
    if p.role!="profesional": metrics.append({"label":"Intentos de transacción registrados","value":len(transactions),"unit":"cantidad"})
    tables=[
        table("Atenciones","Detalle completo de atenciones",[
            ("code","Folio",16,"text"),("date","Fecha de atención",19,"date"),("time","Hora",12,"time"),
            ("service","Servicio",35,"text"),("category","Categoría",23,"text"),("patient","Paciente",29,"text"),
            ("professional","Profesional",29,"text"),("status","Estado de atención",20,"text"),("payment","Estado de pago",18,"text"),
            ("price","Precio histórico CLP",22,"money"),("duration","Duración minutos",19,"integer"),("address","Dirección",40,"text"),
            ("flow_order","Orden Flow",24,"text"),("created_at","Reserva creada",24,"datetime"),("notice","Aviso operativo",60,"text")],records,
            "Precios y duraciones históricos de cada reserva. Las fechas de los filtros corresponden a la atención."),
        table("Por estado","Atenciones por estado",[("name","Estado",24,"text"),("total","Atenciones",16,"integer"),("percentage","Porcentaje",18,"percent")],
              [{**row,"percentage":row["total"]/data["summary"]["total"] if data["summary"]["total"] else 0} for row in data["statuses"]]),
        table("Mensual","Evolución mensual completa",[("month","Mes de atención",22,"text"),("total","Atenciones",18,"integer"),("collected","Pagos confirmados CLP",27,"money")],data["trend"],
              "Agrupación por mes de atención; no corresponde a la fecha de cobro en Flow. Se incluyen todos los meses con registros."),
    ]
    group_columns=[("name","Nombre",38,"text"),("total","Atenciones",16,"integer"),("finished","Finalizadas",17,"integer"),
                   ("cancelled","Canceladas",17,"integer"),("paid_count","Pagos confirmados",23,"integer"),
                   ("collected","Confirmado CLP",22,"money"),("outstanding","Por cobrar CLP",22,"money"),("rating","Nota aprobada / 5",23,"decimal")]
    tables += [table("Profesionales","Comparativa por profesional",group_columns,data["professionals"]),
               table("Servicios","Comparativa por servicio",group_columns,data["services"]),
               table("Evaluaciones","Evaluaciones de las atenciones",[("code","Folio",16,"text"),("created_at","Fecha",24,"datetime"),
                     ("professional","Profesional",30,"text"),("rating","Nota / 5",14,"decimal"),("comment","Comentario",65,"text"),("status","Moderación",18,"text")],reviews,
                     "El promedio de notas considera únicamente evaluaciones aprobadas.")]
    if p.role!="profesional":
        tables.insert(1,table("Transacciones","Intentos de pago registrados",[("id","Transacción",17,"integer"),("code","Folio",16,"text"),
                     ("created_at","Fecha del intento",25,"datetime"),("flow_order","Orden Flow",24,"text"),("service","Servicio",35,"text"),
                     ("patient","Paciente",30,"text"),("professional","Profesional",30,"text"),("amount","Monto CLP",20,"money"),("status","Estado",20,"text")],transactions,
                     "Los intentos pueden repetirse para una misma reserva. No deben sumarse como ingresos. El importe confirmado del resumen cuenta una vez cada reserva pagada."))
    if p.role=="admin":
        tables.append(table("Operación","Operación general sin filtros de atenciones",[("label","Indicador",56,"text"),("value","Cantidad",18,"integer")],
                            [{"label":label,"value":data["overview"][key]} for key,label in OVERVIEW.items()],
                            "Estas cifras corresponden al espacio completo, igual que el bloque Operación general del dashboard."))
        bills=[{"name":dashboard.person_name(x.user),"username":x.user.username,"active":"Sí" if x.user.is_active else "No","sent":"Sí" if x.bill_sent else "No"}
               for x in UserProfile.objects.filter(workspace_id=p.workspace_id,role="profesional").select_related("user").order_by("user__first_name","pk")]
        tables.append(table("Boletas de ejemplo","Estado actual de boletas ficticias",[("name","Profesional",35,"text"),("username","Usuario",28,"text"),
                            ("active","Cuenta activa",19,"text"),("sent","Marcada como enviada",27,"text")],bills,
                            "Estado general sin filtros de atenciones. El prototipo solo guarda una marca de envío por profesional; no guarda una fecha ni una boleta real."))
    if kind=="payments":
        keys={"total","paid_count","collected","outstanding","average_ticket","paid_cancelled","paid_cancelled_amount"}
        labels={label for key,label,_ in METRICS if key in keys}
        metrics=[row for row in metrics if row["label"] in labels or row["label"]=="Intentos de transacción registrados"]
        for status,label in [("pending","Reservas con pago pendiente"),("rejected","Reservas con pago rechazado"),("cancelled","Reservas con pago cancelado")]:
            metrics.append({"label":label,"value":sum(dashboard.payment_key(a)==status for a in appointments),"unit":"cantidad"})
        tables=[({**section,"key":"Pagos","title":"Pagos de las atenciones"} if section["key"]=="Atenciones" else section)
                for section in tables if section["key"] in {"Atenciones","Transacciones","Boletas de ejemplo"}]
    notes=["Importes en CLP. La información es una copia de los registros al momento de descargar.",
           "Pagos confirmados incluye reservas canceladas pagadas; no equivale a ingresos netos ni descuenta devoluciones. Cancelar una atención no ejecuta un reembolso."]
    return {"kind":kind,"title":TITLES[kind],"role":p.role,"user":dashboard.person_name(request.user),"generated_at":timezone.localtime(),
            "filters":filters,"filter_labels":_filter_labels(filters,options),
            "sort":sort,"analytics":data,"metrics":metrics,"tables":tables,"notes":notes}
