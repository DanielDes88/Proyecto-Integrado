# Verificación de portales por usuario

## Actualización: seguimiento desde el detalle del paciente, 8 de diciembre de 2026

Se agregó **Ver tracking del profesional** al detalle de una atención En camino. La vista queda asociada al folio elegido; muestra el mapa y la estimación existentes, espera cuando falta ubicación reciente y oculta la posición si el seguimiento deja de estar activo. Cerrar u ocultar el panel detiene sus consultas. Se conserva el seguimiento en Mi perfil y las exportaciones administrativas.

Resultado de regresión: **91 pruebas del servidor aprobadas y 1 omitida**, de 92 ejecutadas; la prueba omitida requiere PostgreSQL. **9 pruebas de navegador aprobadas**: las 5 de dashboard/exportaciones y 4 de seguimiento. Estas últimas comprobaron selección entre varias visitas, marcadores y tiempo estimado, estado reciente al abrir el detalle, ubicación vencida, reanudación del envío, transición a En atención, ocultar/cerrar/Escape, errores de red, ausencia de clave de navegador, permisos de interfaz y diseño a 390 píxeles. Maps y Routes se simularon en estas pruebas, sin consumir servicios de Google. La comprobación real utiliza las claves ya configuradas en la instalación.

Sintaxis JavaScript correcta; `check` sin incidencias y `makemigrations --check --dry-run` sin cambios. No se modificaron modelos, migraciones, reservas, pagos ni endpoints de seguimiento. Para repetir las pruebas de navegador, instala `requirements-test.txt` y Chromium, configura `LOAD_TEST_DATABASE` con una base SQLite local aislada y ejecuta:

```powershell
py manage.py test clinical.browser_tracking_tests clinical.browser_dashboard_tests --settings=config.loadtest_settings --noinput
```

## Actualización: exportaciones de administración, 8 de diciembre de 2026

Integración sobre `Proyecto-Integrado-agendamiento-pruebas.zip`, conservando sus cambios de reservas y disponibilidad. Resultado: **91 pruebas del servidor aprobadas y 1 omitida**, de 92 ejecutadas; la omitida requiere PostgreSQL para verificar concurrencia con bloqueo de filas. Se ejecutaron también **5 pruebas de navegador aprobadas** sobre Chromium: filtros, CSV, paginación, navegación, PDF, Excel, recuperación de errores y diseño a 1440, 768 y 390 píxeles.

Las nuevas pruebas cubren permisos administrativos, aislamiento entre espacios, filtros compartidos con el dashboard, exportación completa sin paginación, importes históricos, intentos repetidos de pago, resultados vacíos, formatos inválidos, texto literal en Excel y exclusión de tokens de Flow. Se comprobó que generar informes no modifica pagos ni consulta Flow.

`check` sin incidencias; `makemigrations --check --dry-run` sin cambios. Sintaxis JavaScript correcta. PDF de prueba de 6 páginas inspeccionado visualmente; Excel validado con openpyxl y abierto mediante LibreOffice. Se usó SQLite aislado; no se accedió a la base Neon ni se ejecutó el BAT en Windows. Ver [EXPORTACIONES_ADMIN.md](EXPORTACIONES_ADMIN.md) para repetir las comprobaciones.

## Actualización: dashboard de administración, 3 de diciembre de 2026

73 pruebas de Django aprobadas (funciones existentes, catálogo y dashboard) y 3 pruebas de navegador aprobadas. Se comprobaron filtros combinados, importes históricos, permisos, aislamiento entre espacios, paginación, CSV, errores de red y pantallas de 1440, 768 y 390 píxeles. `check` sin incidencias y sin nuevas migraciones de modelos. La verificación utilizó SQLite aislado; conserva tu `.env` para seguir consultando Neon. Instrucciones y alcance en `DASHBOARD_ADMIN.md`.

## Registro de entregas anteriores

- Django 5.2.18, SQLite y Python 3.12 sobre Linux.
- Migraciones aplicadas correctamente, incluida la migración 0002 para perfiles y asignación de atenciones.
- `manage.py check`: sin incidencias.
- `manage.py makemigrations --check --dry-run`: sin cambios pendientes.
- `manage.py test clinical`: **16 pruebas aprobadas**.
- `node --check`: sintaxis JavaScript correcta.
- Comprobación de renderizado lógico de **21 vistas** (6 paciente, 7 profesional, 8 administración) con los datos JSON reales generados por Django. Ejecutada en un entorno DOM simulado; no equivale a una prueba visual del navegador.

Las pruebas incluyen login por rol, credenciales incorrectas, limitación de intentos, acceso anónimo, rutas de otro perfil, acciones prohibidas, acceso a registros ajenos, asignación profesional, persistencia y visibilidad compartida, precios del servidor, idempotencia, solapamientos, transiciones, evaluación y moderación, cancelación, disponibilidad, boletas ficticias, postulaciones, CSRF, logout y preservación de contraseñas al repetir la preparación.

Se inspeccionaron visualmente las páginas relevantes de los tres mockups antes de adaptar la interfaz. No se pudo ejecutar una revisión visual automatizada del sitio porque la descarga del navegador de pruebas falló. El script BAT no fue ejecutado en Windows. No se realizaron pruebas de carga ni una auditoría completa de seguridad.

Para la presentación conviene revisar en Chrome o Edge a 360, 768 y 1366 px, y recorrer las tres cuentas. Los datos del prototipo son ficticios y no se realizan cobros.

Actualización de página pública: 16 pruebas Django aprobadas. Se comprobó respuesta 200 anónima en `/`, catálogo público sin bootstrap privado, enlace al portal para usuarios autenticados, redirección al login para portales anónimos y API privada con respuesta 401.
