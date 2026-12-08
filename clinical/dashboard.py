"""Consultas de administración: el mismo filtro alimenta indicadores, tablas y CSV."""
import csv
import re
from datetime import date

from django.contrib.auth import get_user_model
from django.core.paginator import Paginator
from django.db.models import Avg, Count, Q, Sum
from django.db.models.functions import TruncMonth
from django.http import JsonResponse, StreamingHttpResponse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from .demo import DemoError, profile
from .models import Applicant, Appointment, Review, Service, Transaction, UserProfile


PAYMENTS = dict(Transaction.STATUS)
SORTS = {
    "date_desc": ("-date", "-time", "-pk"),
    "date_asc": ("date", "time", "pk"),
    "price_desc": ("-price", "-date", "-pk"),
    "price_asc": ("price", "-date", "-pk"),
}
ACTIVE = Q(status__in=["Confirmada", "En camino", "En atención"])
UNPAID = Q(paid=False) & ~Q(status="Cancelada")


def person_name(user):
    return (user.get_full_name().strip() or user.username) if user else "Sin asignar"


def payment_key(appointment):
    # La confirmación persistida de Flow es la fuente del cobro, no los intentos.
    if appointment.paid:
        return "paid"
    return appointment.payment_status if appointment.payment_status in {"rejected", "cancelled"} else "pending"


def _options(base, workspace_id):
    historical = base.exclude(professional=None).values("professional_id")
    professionals = get_user_model().objects.filter(
        Q(clinical_profile__workspace_id=workspace_id, clinical_profile__role="profesional")
        | Q(pk__in=historical)
    ).select_related("clinical_profile").order_by("first_name", "last_name", "username")
    people = []
    for user in professionals:
        suffix = " (inactivo)" if not user.is_active else ""
        if hasattr(user, "clinical_profile") and user.clinical_profile.role != "profesional":
            suffix += " (histórico)"
        people.append({"id": user.pk, "name": person_name(user) + suffix})
    services = list(Service.objects.order_by("name", "id").values("id", "name", "category", "is_active"))
    return {
        "professionals": people,
        "services": services,
        "categories": sorted({s["category"] for s in services}),
        "statuses": [label for _, label in Appointment.STATUS],
        "payments": [{"id": value, "name": label} for value, label in Transaction.STATUS],
    }


def _positive(value, label):
    if not re.fullmatch(r"[0-9]{1,10}", str(value)) or int(value) < 1:
        raise DemoError(f"{label} debe ser un número entero mayor que cero.")
    return int(value)


def _filtered(request, base, options):
    keys = ["date_from", "date_to", "professional", "service", "category", "status", "payment", "q"]
    filters = {key: request.GET.get(key, "").strip() for key in keys}
    if len(filters["q"]) > 100:
        raise DemoError("La búsqueda admite hasta 100 caracteres.")
    bounds = {}
    for key in ["date_from", "date_to"]:
        if filters[key]:
            try:
                if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", filters[key]):
                    raise ValueError
                bounds[key] = date.fromisoformat(filters[key])
            except ValueError:
                raise DemoError("Selecciona fechas válidas para el período.")
    if len(bounds) == 2 and bounds["date_from"] > bounds["date_to"]:
        raise DemoError("La fecha desde no puede ser posterior a la fecha hasta.")
    qs = base
    if "date_from" in bounds:
        qs = qs.filter(date__gte=bounds["date_from"])
    if "date_to" in bounds:
        qs = qs.filter(date__lte=bounds["date_to"])
    if filters["professional"] == "unassigned":
        qs = qs.filter(professional__isnull=True)
    elif filters["professional"]:
        value = _positive(filters["professional"], "El profesional")
        if value not in {p["id"] for p in options["professionals"]}:
            raise DemoError("El profesional no está disponible en este espacio.")
        qs = qs.filter(professional_id=value)
    if filters["service"]:
        value = _positive(filters["service"], "El servicio")
        if value not in {s["id"] for s in options["services"]}:
            raise DemoError("Selecciona un servicio válido.")
        qs = qs.filter(service_id=value)
    if filters["category"]:
        if filters["category"] not in options["categories"]:
            raise DemoError("Selecciona una categoría válida.")
        qs = qs.filter(service__category=filters["category"])
    if filters["status"]:
        if filters["status"] not in options["statuses"]:
            raise DemoError("Selecciona un estado de atención válido.")
        qs = qs.filter(status=filters["status"])
    payment = filters["payment"]
    if payment:
        if payment not in PAYMENTS:
            raise DemoError("Selecciona un estado de pago válido.")
        if payment == "paid":
            qs = qs.filter(paid=True)
        elif payment == "pending":
            qs = qs.filter(paid=False).exclude(payment_status__in=["rejected", "cancelled"])
        else:
            qs = qs.filter(paid=False, payment_status=payment)
    for word in filters["q"].split():
        match = Q(patient__first_name__icontains=word) | Q(patient__last_name__icontains=word)
        match |= Q(patient__username__icontains=word) | Q(professional__first_name__icontains=word)
        match |= Q(professional__last_name__icontains=word) | Q(professional__username__icontains=word)
        match |= Q(service__name__icontains=word) | Q(service__code__icontains=word)
        folio = re.fullmatch(r"(?:GC-)?(\d{1,18})", word, flags=re.I)
        if folio:
            match |= Q(pk=int(folio.group(1)))
        qs = qs.filter(match)
    sort = request.GET.get("sort", "date_desc")
    if sort not in SORTS:
        raise DemoError("Selecciona un orden válido.")
    return qs.order_by(*SORTS[sort]), filters, sort


def _aggregates():
    return {
        "total": Count("pk"),
        "finished": Count("pk", filter=Q(status="Finalizada")),
        "cancelled": Count("pk", filter=Q(status="Cancelada")),
        "paid_count": Count("pk", filter=Q(paid=True)),
        "collected": Sum("price", filter=Q(paid=True), default=0),
        "outstanding": Sum("price", filter=UNPAID, default=0),
    }


def _percent(value, total):
    return round(value * 100 / total, 1) if total else 0


def _summary(qs, today):
    values = qs.aggregate(
        **_aggregates(),
        in_progress=Count("pk", filter=Q(status__in=["En camino", "En atención"])),
        patients=Count("patient_id", distinct=True),
        professionals=Count("professional_id", distinct=True),
        minutes=Sum("duration", filter=~Q(status="Cancelada"), default=0),
        today=Count("pk", filter=ACTIVE & Q(date=today)),
        overdue=Count("pk", filter=ACTIVE & Q(date__lt=today)),
        unassigned=Count("pk", filter=ACTIVE & Q(professional__isnull=True)),
        paid_cancelled=Count("pk", filter=Q(status="Cancelada", paid=True)),
        paid_cancelled_amount=Sum("price", filter=Q(status="Cancelada", paid=True), default=0),
    )
    reviews = Review.objects.filter(appointment__in=qs.order_by())
    rated = reviews.filter(status="Aprobado").aggregate(average=Avg("rating"), count=Count("pk"))
    values.update(
        completion_rate=_percent(values["finished"], values["total"]),
        cancellation_rate=_percent(values["cancelled"], values["total"]),
        average_ticket=round(values["collected"] / values["paid_count"]) if values["paid_count"] else 0,
        rating=round(rated["average"], 1) if rated["count"] else None,
        review_count=rated["count"],
        pending_reviews=reviews.filter(status="Pendiente").count(),
    )
    return values


def _groups(qs, kind):
    if kind == "professional":
        fields = ["professional_id", "professional__first_name", "professional__last_name", "professional__username"]
    else:
        fields = ["service_id", "service__name", "service__is_active", "service__category"]
    groups = qs.order_by().values(*fields).annotate(
        **_aggregates(),
        rating=Avg("review__rating", filter=Q(review__status="Aprobado")),
    ).order_by("-total", fields[0])
    result = []
    for row in groups:
        if kind == "professional":
            name = " ".join(filter(None, [row["professional__first_name"], row["professional__last_name"]])).strip()
            name = name or row["professional__username"] or "Sin asignar"
        else:
            name = row["service__name"] + (" (retirado)" if not row["service__is_active"] else "")
        result.append({
            "id": row[f"{kind}_id"], "name": name,
            **{key: row[key] for key in _aggregates()},
            "rating": round(row["rating"], 1) if row["rating"] is not None else None,
        })
    return result


def _records(qs):
    for a in qs.select_related("service", "patient", "professional").defer("service__image_data").iterator(chunk_size=200):
        yield {
            "id": a.pk, "code": a.code, "date": a.date.isoformat(), "time": a.time.strftime("%H:%M"),
            "service": a.service.name, "category": a.service.category, "service_active": a.service.is_active,
            "patient": person_name(a.patient), "professional": person_name(a.professional),
            "status": a.status, "payment": payment_key(a), "payment_label": PAYMENTS[payment_key(a)],
            "price": a.price, "duration": a.duration,
            "address": a.address, "patient_notice": a.patient_notice,
        }


class _Echo:
    def write(self, value):
        return value


def _safe_csv(value):
    text = str(value)
    # Comillas CSV no neutralizan fórmulas al abrir el archivo en Excel.
    return "'" + text if text.lstrip().startswith(("=", "+", "-", "@")) or text.startswith(("\t", "\r", "\n")) else text


def _export(qs):
    writer = csv.writer(_Echo(), delimiter=";", lineterminator="\r\n")
    def lines():
        yield "\ufeff"
        yield writer.writerow(["Folio", "Fecha de atención", "Hora", "Servicio", "Categoría", "Paciente", "Profesional", "Estado", "Pago", "Precio histórico CLP", "Duración minutos"])
        for record in _records(qs):
            yield writer.writerow([_safe_csv(record[key]) for key in ["code", "date", "time", "service", "category", "patient", "professional", "status", "payment_label", "price", "duration"]])
    response = StreamingHttpResponse(lines(), content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="goclinical_atenciones_{timezone.localdate():%Y%m%d}.csv"'
    response["X-Content-Type-Options"] = "nosniff"
    return response


def analytics(qs, workspace_id, include_overview=True):
    """Indicadores compartidos por el portal y los documentos exportados."""
    today = timezone.localdate()
    status_counts = dict(qs.order_by().values_list("status").annotate(count=Count("pk")))
    trend = qs.order_by().annotate(month=TruncMonth("date")).values("month").annotate(
        total=Count("pk"), collected=Sum("price", filter=Q(paid=True), default=0),
    ).order_by("month")
    result = {
        "summary": _summary(qs, today),
        "statuses": [{"name": name, "total": status_counts.get(name, 0)} for _, name in Appointment.STATUS],
        "trend": [{"month": row["month"].isoformat()[:7], "total": row["total"], "collected": row["collected"]} for row in trend],
        "professionals": _groups(qs, "professional"), "services": _groups(qs, "service"),
        "today": today.isoformat(), "updated_at": timezone.now().isoformat(),
    }
    if include_overview:
        accounts = UserProfile.objects.filter(workspace_id=workspace_id)
        result["overview"] = {
            "accounts": accounts.count(),
            "patients": accounts.filter(role="paciente").count(),
            "professionals": accounts.filter(role="profesional", user__is_active=True).count(),
            "applications_pending": Applicant.objects.filter(workspace_id=workspace_id, user__isnull=False, status="Pendiente").count(),
            "reviews_pending": Review.objects.filter(appointment__workspace_id=workspace_id, status="Pendiente").count(),
            "bills_sent": accounts.filter(role="profesional", bill_sent=True).count(),
        }
    return result


@never_cache
@require_GET
def admin_dashboard(request):
    try:
        p = profile(request.user)
        if p.role != "admin":
            raise DemoError("Solo administración puede consultar este dashboard.", 403)
        base = Appointment.objects.filter(workspace_id=p.workspace_id)
        options = _options(base, p.workspace_id)
        qs, filters, sort = _filtered(request, base, options)
        if request.GET.get("download") == "csv":
            return _export(qs)
        page_size = _positive(request.GET.get("page_size", "10"), "El tamaño de página")
        if page_size not in {10, 25, 50, 100}:
            raise DemoError("Selecciona 10, 25, 50 o 100 registros por página.")
        page_number = _positive(request.GET.get("page", "1"), "La página")
        paginator = Paginator(qs, page_size)
        current = paginator.get_page(page_number)
        return JsonResponse({
            **analytics(qs, p.workspace_id),
            "filters": filters, "sort": sort, "options": options,
            "records": list(_records(current.object_list)),
            "pagination": {"page": current.number, "pages": paginator.num_pages, "page_size": page_size, "total": paginator.count},
        })
    except DemoError as error:
        return JsonResponse({"error": error.message}, status=error.status)
