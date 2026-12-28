
# Arquitectura y criterios

## Multiempresa

Cada entidad comercial contiene una FK a Company. Las vistas y servicios deben
obtener la empresa con `require_company(request)` y filtrar por ella. Nunca se
debe confiar en un `company_id` enviado desde el navegador sin validar una
membresía activa.

## Auditoría e históricos

Las relaciones documentales utilizan `PROTECT` en referencias importantes.
Los productos se desactivan mediante `active=False`; no se borran físicamente.

## Contabilidad

Los asientos deben contabilizarse en una transacción atómica y comprobar que
Debe = Haber antes de marcar `posted=True`. No contabilizar documentos desde
una simple petición GET.

## PDF e impresión

ReportLab genera los documentos PDF de ventas y compras directamente desde
Python, sin depender de motores HTML externos ni bibliotecas nativas de
Windows.

El motor se encuentra en `apps/documents/pdf_engine.py` y proporciona:

- Formato A4.
- Cabecera con los datos de la empresa y su logotipo.
- Datos del cliente o proveedor.
- Líneas de artículos, cantidades, precios e impuestos.
- Base imponible, descuentos, impuestos y total.
- Paginación automática.
- SUMA Y SIGUE y SUMA ANTERIOR en documentos multipágina.
- Número de página y pie de página.

Las vistas de `apps/documents/views.py` utilizan el mismo generador para
visualizar e imprimir documentos y para descargarlos en PDF.

Las plantillas configurables por empresa se integrarán en este motor para
permitir personalizar el diseño de los documentos.

## Seguridad de producción

- `DEBUG=False`
- `SECRET_KEY` aleatoria y privada
- HTTPS si se accede desde redes no confiables
- Cookies seguras cuando haya HTTPS
- Usuario SQL dedicado y limitado a la base del ERP
- Copias de seguridad verificadas
- No exponer MySQL/MariaDB a clientes LAN
