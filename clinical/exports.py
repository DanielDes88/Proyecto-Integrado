"""Descargas privadas de informes; no consulta ni modifica pagos en Flow."""
import logging

from django.http import FileResponse, JsonResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from .demo import DemoError, profile
from .report_data import build_report

logger=logging.getLogger(__name__)


@never_cache
@require_GET
def report_export(request):
    try:
        if profile(request.user).role!="admin":
            raise DemoError("Solo administración puede exportar el dashboard y los pagos.",403)
        kind=request.GET.get("report","dashboard")
        file_format=request.GET.get("format","pdf" if kind=="dashboard" else "xlsx")
        if (kind,file_format) not in {("dashboard","pdf"),("payments","xlsx")}:
            raise DemoError("Selecciona PDF para el dashboard o Excel para los pagos.")
        data=build_report(request,kind)
        if file_format=="xlsx":
            from .report_excel import create_workbook
            file=create_workbook(data)
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        else:
            from .report_pdf import create_pdf
            file=create_pdf(data)
            content_type="application/pdf"
        prefix="dashboard" if kind=="dashboard" else "pagos"
        filename=f'goclinical_{prefix}_{data["generated_at"]:%Y%m%d_%H%M%S}.{file_format}'
        response=FileResponse(file,as_attachment=True,filename=filename,content_type=content_type)
        response["Cache-Control"]="private, no-store"
        response["X-Content-Type-Options"]="nosniff"
        return response
    except DemoError as error:
        return JsonResponse({"error":error.message},status=error.status)
    except Exception:
        logger.exception("No se pudo generar el informe solicitado")
        return JsonResponse({"error":"No se pudo generar el archivo. Intenta nuevamente o contacta a administración."},status=503)
