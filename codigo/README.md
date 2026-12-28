# MiProyecto ERP

ERP modular desarrollado desde cero con Python, Django y Bootstrap 5.

## Estado de esta entrega

Esta es la **base inicial del ERP**, no el producto completo ni el instalador.
Incluye estructura Django, configuración MySQL/MariaDB, autenticación, selección
de empresa, aislamiento multiempresa de base, modelos iniciales de gestión,
compras, ventas y contabilidad, y una interfaz Bootstrap básica.

Los flujos documentales, contabilización automática, PDFs avanzados, informes,
plantillas configurables y el instalador se desarrollarán y probarán en entregas
posteriores. No se deben utilizar todavía datos reales de producción.

## Requisitos

- Python 3.12 o superior
- MySQL 8.4 o MariaDB 10.11
- Windows 10/11 o Linux
- Dependencias en `requirements.txt`

## Preparación en Windows PowerShell

```powershell
cd MiProyectoERP
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
Copy-Item .env.example .env
```

Edita `.env` con los datos de una base de datos vacía previamente creada.

```powershell
python manage.py check
python manage.py makemigrations
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver 127.0.0.1:8000
```

Abre `http://127.0.0.1:8000/`.

## Base de datos

Crea una base de datos y un usuario exclusivos para la aplicación. No utilices
la cuenta root en una instalación definitiva. El servidor de base de datos no
debe exponerse a la LAN.

Ejemplo SQL (ajusta la contraseña):

```sql
CREATE DATABASE miproyecto_erp CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER 'miproyecto_app'@'localhost' IDENTIFIED BY 'CAMBIAR_PASSWORD';
GRANT ALL PRIVILEGES ON miproyecto_erp.* TO 'miproyecto_app'@'localhost';
FLUSH PRIVILEGES;
```

## Aplicaciones incluidas

- `core`: inicio, utilidades y contexto de empresa activa.
- `accounts`: usuarios, empresas y membresías.
- `contacts`: clientes y proveedores.
- `catalog`: catálogo de productos por empresa.
- `purchases`: estructura inicial de compras.
- `sales`: estructura inicial de ventas.
- `accounting`: cuentas y asientos contables.
- `reports`: espacio para informes.
- `documents`: documentos y plantillas PDF.

## Seguridad multiempresa

Los modelos de negocio llevan `company` como propietario. Las vistas deben
filtrar siempre por `request.current_company`. La selección de empresa no
concede permisos por sí misma: se comprueba la membresía activa del usuario.

Esta base es un punto de partida técnico y requiere completar las reglas de
negocio y pruebas antes de su uso real.
