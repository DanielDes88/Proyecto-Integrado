# Exportaciones de administración — GoClinical

Actualización del 8 de diciembre de 2026, integrada sobre la versión de agendamiento y pruebas enviada en esta entrega.

## Instalar la actualización

1. Detén el servidor con `Ctrl+C` y extrae el ZIP completo en una carpeta nueva.
2. Conserva tu archivo `.env`: cópialo a la carpeta de `manage.py` para mantener `DATABASE_URL` de Neon y las configuraciones de Maps, Flow y MongoDB. Si utilizas SQLite, conserva también tu archivo `db.sqlite3`.
3. Desde esa carpeta y con el mismo Python del proyecto, ejecuta:

```powershell
py -m pip install -r requirements.txt
py manage.py migrate
py manage.py runserver
```

Si utilizas el entorno virtual, sustituye `py` por `.\.venv\Scripts\python.exe`. Las nuevas dependencias son `openpyxl` y `reportlab`; no necesitas instalar Excel ni otro programa en el servidor. Esta función no agrega migraciones. `migrate` aplica las migraciones existentes que tu instalación todavía tenga pendientes.

Inicia sesión como administrador y actualiza el navegador con `Ctrl+F5`. No es necesario preparar cuentas de demostración para consultar tus datos actuales.

## Descargar el dashboard en PDF

En **Inicio** o **Informes y estadísticas**:

1. Selecciona fechas, profesional, servicio, categoría, estado de atención o estado de pago. También puedes buscar un folio o un nombre.
2. Pulsa **Aplicar filtros**.
3. Pulsa **Exportar PDF**. El archivo se descarga automáticamente.

El PDF incluye los filtros y la fecha de generación, indicadores, gráficos, evolución mensual, comparativas por profesional y servicio, detalle completo de las atenciones, intentos de pago y evaluaciones. El gráfico mensual muestra hasta 12 meses con actividad; la tabla mensual conserva todo el período. Las tablas extensas continúan en páginas adicionales.

**Operación general** y el estado de **boletas ficticias** muestran el espacio completo, como en el portal, y se identifican como independientes de los filtros de atenciones.

## Descargar pagos en Excel

- En **Facturación y pagos**, pulsa **Exportar pagos a Excel** para descargar todos los registros del espacio.
- En el **dashboard**, aplica los filtros y pulsa **Exportar pagos a Excel** para descargar únicamente los pagos de las atenciones seleccionadas.

El archivo es un Excel real `.xlsx`, con cuatro hojas:

| Hoja | Contenido |
| --- | --- |
| Resumen | Importes confirmados, por cobrar, cantidades de pagos y estados, filtros y fecha de generación. |
| Pagos | Folio, fecha, servicio, paciente, profesional, estado de atención y pago, precio histórico, duración, dirección, orden Flow y fecha de reserva. Incluye pagos pendientes y rechazados. |
| Transacciones | Intentos de pago registrados, con fecha, orden, monto y estado. |
| Boletas de ejemplo | Marca general de envío por profesional; el prototipo no emite ni guarda boletas tributarias. Esta hoja es independiente de los filtros. |

Las hojas conservan las fechas como fechas y los montos como números en CLP. Incluyen encabezados inmovilizados y filtros de Excel. La descarga incluye todas las filas correspondientes, aunque la tabla del portal tenga varias páginas. Si cambias un filtro del dashboard, debes aplicarlo antes de descargar.

## Interpretar los importes

Los totales se calculan igual que en el dashboard: cada reserva pagada cuenta una vez. Los intentos de transacción pueden repetirse y no deben sumarse como ingresos. Se utiliza el precio histórico guardado en la reserva, aunque después cambie el precio del servicio.

El importe confirmado incluye canceladas que fueron pagadas; no equivale a ingresos netos ni descuenta devoluciones. Cancelar una atención no ejecuta un reembolso. Los filtros y la evolución mensual corresponden a la fecha de atención, no a la fecha del cobro en Flow.

La exportación es una copia de los registros al descargar: no consulta Flow, no modifica pagos y no incluye tokens ni claves. Solo administradores y superadministradores autenticados pueden utilizarla y solo acceden a su propio espacio.

## Archivos principales

`clinical/exports.py` controla permisos, formato y descarga; `report_data.py` comparte filtros y métricas con `dashboard.py`; `report_pdf.py` genera el PDF y `report_excel.py` el XLSX. La ruta es `/api/admin/reports/export/`. Los botones se integran en `admin-dashboard.js` y en Facturación de `app.js`; `report-downloads.js` gestiona la descarga y sus mensajes de error.

## Repetir la verificación

Instala las dependencias de prueba y usa una base local aislada:

```powershell
py -m pip install -r requirements-test.txt
$env:LOAD_TEST_DATABASE = "$PWD\qa_exportaciones.sqlite3"
py manage.py test clinical.test_admin_reports clinical.tests clinical.test_services clinical.test_dashboard clinical.test_booking --settings=config.loadtest_settings --noinput
py manage.py check --settings=config.loadtest_settings
py manage.py makemigrations --check --dry-run --settings=config.loadtest_settings
```

Para las cinco pruebas de navegador, instala Chromium y ejecuta:

```powershell
py -m playwright install chromium
py manage.py test clinical.browser_dashboard_tests --settings=config.loadtest_settings --noinput
```

Opcionalmente, `DASHBOARD_QA_BOOTSTRAP_CSS` puede apuntar a una copia local de Bootstrap 5.3.3 para comprobar el diseño con la misma hoja de estilos. Las pruebas no realizan cobros ni contactan Flow. El caso de concurrencia que requiere PostgreSQL se omite al ejecutar con SQLite; las instrucciones para ejecutarlo en una base PostgreSQL de pruebas se mantienen en el README original.
