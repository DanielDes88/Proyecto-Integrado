# Dashboard de administración — GoClinical

Actualización del 8 de diciembre de 2026.

## Abrir el dashboard

Inicia sesión con tu cuenta de administrador o superadministrador. El dashboard aparece en **Inicio** y en **Informes y estadísticas**. Las dos entradas comparten la consulta y conservan los filtros al navegar entre ellas.

1. Selecciona uno o más filtros: **Desde**, **Hasta**, **Profesional**, **Servicio**, **Categoría**, **Estado de atención** y **Estado de pago**.
2. Usa **Buscar** para encontrar un folio, un paciente, un profesional o un servicio. Admite nombres y apellidos, usuario, código del servicio y folios como `GC-0001`.
3. Pulsa **Aplicar filtros**. Los indicadores, gráficos, comparativas y detalle se calculan sobre los mismos resultados.
4. Puedes usar **Hoy**, **Últimos 7 días**, **Este mes** o **Todo el historial** para ajustar las fechas manteniendo los demás filtros. **Limpiar filtros** restablece la consulta completa.
5. Seleccionar un estado en el gráfico o un nombre en las comparativas aplica ese filtro al panel. Para salir de esa selección, cambia el desplegable o limpia los filtros.

Las fechas corresponden al día de la atención, con ambos límites incluidos. Una consulta sin fechas incluye todo el historial y las atenciones futuras. Los servicios retirados y los profesionales con actividad histórica siguen disponibles para consultar sus registros. La opción **Sin asignar** permite localizar atenciones sin profesional.

## Información disponible

| Bloque | Información |
| --- | --- |
| Atenciones | Total de resultados y visitas en camino o en atención. |
| Pagos confirmados | Suma de precios históricos de reservas con pago confirmado, cantidad y promedio por pago. |
| Por cobrar | Precio histórico de las atenciones no canceladas que todavía no tienen pago confirmado. |
| Finalizadas | Cantidad y porcentaje de finalización respecto del total filtrado. |
| Datos complementarios | Pacientes y profesionales distintos, duración sin cancelaciones y promedio de evaluaciones aprobadas. |
| Evolución mensual | Atenciones o pagos confirmados agrupados por mes de atención. Muestra los meses con registros; permite desplazamiento horizontal. |
| Estados | Cantidades y porcentajes por estado, con selección para filtrar. |
| Seguimiento operativo | Atenciones activas de hoy, fechas anteriores sin cerrar, activas sin profesional y canceladas con pago confirmado. |
| Profesionales | Total de atenciones, finalizadas, canceladas, pagos confirmados y nota aprobada. |
| Servicios | Total de atenciones, finalizadas, canceladas y pagos confirmados. |
| Detalle | Folio, fecha, servicio, paciente, profesional, estado, pago y precio; cada fila permite abrir su detalle. |
| Operación general | Cuentas, pacientes, profesionales activos, postulaciones pendientes y comentarios por moderar del espacio. Este bloque se identifica como independiente de los filtros de atenciones. |

**Interpretación de pagos:** se cuenta una vez cada reserva pagada, aunque existan varios intentos de transacción. Los importes usan el precio guardado en la atención y no el precio actual del catálogo. Los pagos confirmados incluyen reservas canceladas que fueron pagadas: no representan ingresos netos ni descuentan devoluciones. La cancelación no ejecuta un reembolso. El aviso de canceladas pagadas sirve para que administración revise esos casos.

Las calificaciones consideran únicamente comentarios aprobados. El porcentaje de finalización usa todas las atenciones del filtro como denominador. Las alertas de fecha pasada consideran visitas Confirmada, En camino o En atención anteriores al día actual del servidor; requieren revisión administrativa.

## Consultar y exportar el detalle

La tabla admite 10, 25, 50 o 100 filas por página y orden por fecha o precio. Cambiar de página no cambia los totales de los indicadores.

Pulsa **Exportar CSV** después de aplicar los filtros. El archivo contiene **todos los resultados**, con el mismo filtro y orden, y se puede abrir en Excel. Usa UTF-8, separador `;` y precios enteros en CLP. Si Excel solicita el separador, selecciona punto y coma. No incluye contenido de documentos clínicos ni credenciales de pago.

También puedes usar **Exportar PDF** para descargar los indicadores, gráficos, comparativas y detalles del dashboard. **Exportar pagos a Excel** descarga un archivo `.xlsx` con resumen, pagos, intentos de transacción y estado de boletas ficticias. Ambos usan los filtros aplicados e incluyen todas las filas, aunque la pantalla esté paginada. Si modificas un filtro, pulsa **Aplicar filtros** antes de descargar. El bloque Operación general y las marcas de boletas representan todo el espacio y se identifican como independientes de los filtros.

En **Facturación y pagos**, el botón **Exportar pagos a Excel** incluye el registro completo del espacio, sin los filtros del dashboard. Detalles e instrucciones en [EXPORTACIONES_ADMIN.md](EXPORTACIONES_ADMIN.md).

El botón **Actualizar** consulta los datos nuevamente. Mientras el dashboard está visible, se revisa aproximadamente cada minuto, sin interrumpir filtros pendientes, un campo enfocado o un detalle abierto. Si falla una consulta se informa el error y se conserva la última respuesta correcta, identificada por su hora de actualización.

## Actualizar tu instalación

1. Detén el servidor con `Ctrl+C`.
2. Extrae el proyecto actualizado y abre la carpeta que contiene `manage.py`.
3. Conserva tu archivo `.env`: cópialo desde la instalación actual para mantener `DATABASE_URL` de Neon y las configuraciones de Maps, Flow y MongoDB. Si tu instalación guarda los datos en SQLite, conserva también su archivo `db.sqlite3`.
4. Usa el entorno Python de tu proyecto. Desde PowerShell:

```powershell
py -m pip install -r requirements.txt
py manage.py migrate
py manage.py runserver
```

Si utilizas el entorno virtual, sustituye `py` por `.\.venv\Scripts\python.exe`. No se agregaron modelos ni migraciones para el dashboard; `migrate` aplica únicamente las migraciones existentes que tu instalación tenga pendientes. No necesitas preparar nuevas cuentas de demostración para ver tus datos actuales.

Abre el portal del administrador y actualiza con `Ctrl+F5` para cargar los archivos estáticos nuevos. El dashboard utiliza la base configurada en Django, incluida tu conexión de Neon. No necesita claves adicionales ni nuevas dependencias del navegador.

## Verificación

Pruebas de datos, permisos y regresión:

```powershell
$env:LOAD_TEST_DATABASE = "$env:TEMP\goclinical-dashboard-tests.sqlite3"
py manage.py test clinical.tests clinical.test_services clinical.test_dashboard --settings=config.loadtest_settings
```

Estas pruebas usan una base de SQLite aislada, en lugar de la base de trabajo. Se verifican filtros combinados, límites inclusivos de fechas, permisos por rol, aislamiento entre espacios, importes históricos, reintentos de pago, datos vacíos, servicios retirados, profesionales históricos, paginación, búsqueda, orden y exportación segura para hojas de cálculo. La prueba previa de correo duplicado se ajustó para usar el correo de la cuenta de prueba generada en esa ejecución.

Pruebas de interacción con navegador:

```powershell
py -m pip install -r requirements-test.txt
py -m playwright install chromium
py manage.py test clinical.browser_dashboard_tests --settings=config.loadtest_settings
```

La revisión cubre filtros, detalle, descarga CSV, resultados vacíos, validación de fechas, paginación, navegación entre Inicio e Informes, recuperación de errores de red y pantallas de 1440, 768 y 390 píxeles de ancho. Las comprobaciones automáticas de esta entrega se realizaron con SQLite; no se accedió a una base de Neon del cliente.

Resultado de esta entrega: **73 pruebas de datos y regresión aprobadas y 3 pruebas de navegador aprobadas**. `manage.py check` no informó incidencias y `makemigrations --check --dry-run` no detectó cambios de modelos.

Archivos principales: `clinical/dashboard.py`, `clinical/static/clinical/admin-dashboard.js`, `clinical/static/clinical/admin-dashboard.css`, `clinical/templates/clinical/index.html` y `config/urls.py`.
