#define MyAppName "MiProyecto ERP"
#define MyAppVersion "0.1.0"
#define MyAppPublisher "MiProyecto"

#include "codigo_instalador.issinc"


[Setup]
AppId={{B1A8E3C7-5D24-4A91-9C36-7F2E8D0A614B}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}

DefaultDirName={autopf}\MiProyectoERP
DefaultGroupName=MiProyecto ERP

OutputDir=salida
OutputBaseFilename=MiProyectoERP-Setup

PrivilegesRequired=admin

ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible

DisableProgramGroupPage=yes
WizardStyle=modern

Compression=lzma2
SolidCompression=yes

Uninstallable=yes
SetupLogging=yes

CloseApplications=yes
RestartApplications=no


[Languages]
Name: "spanish"; MessagesFile: "compiler:Languages\Spanish.isl"


[Tasks]

; ============================================================
; MOTORES DE BASE DE DATOS
; Solo se selecciona uno para monopuesto o servidor.
; Para cliente no se selecciona ninguno.
; ============================================================

Name: "mariadb"; \
    Description: "MariaDB 11.4"; \
    GroupDescription: "Motor de base de datos:"; \
    Flags: exclusive unchecked

Name: "mysql"; \
    Description: "MySQL 8.4"; \
    GroupDescription: "Motor de base de datos:"; \
    Flags: exclusive unchecked


; ============================================================
; MODALIDADES
; Se selecciona exactamente una.
; ============================================================

Name: "monopuesto"; \
    Description: "Monopuesto: ERP y base de datos en este ordenador"; \
    GroupDescription: "Modo de funcionamiento:"; \
    Flags: exclusive unchecked

Name: "servidor"; \
    Description: "Servidor: permite el acceso desde otros ordenadores"; \
    GroupDescription: "Modo de funcionamiento:"; \
    Flags: exclusive unchecked

Name: "cliente"; \
    Description: "Cliente: conecta con un servidor MiProyecto ERP existente"; \
    GroupDescription: "Modo de funcionamiento:"; \
    Flags: exclusive unchecked


[Dirs]

Name: "{commonappdata}\MiProyectoERP"
Name: "{commonappdata}\MiProyectoERP\logs"
Name: "{commonappdata}\MiProyectoERP\database"
Name: "{commonappdata}\MiProyectoERP\media"
Name: "{commonappdata}\MiProyectoERP\staticfiles"
Name: "{commonappdata}\MiProyectoERP\backups"
Name: "{commonappdata}\MiProyectoERP\secrets"


[Files]

; ============================================================
; APLICACION DJANGO
; MONOPUESTO
; ============================================================

Source: "payload\aplicacion\*"; \
    DestDir: "{app}\aplicacion"; \
    Flags: ignoreversion recursesubdirs createallsubdirs; \
    Tasks: monopuesto


; ============================================================
; APLICACION DJANGO
; SERVIDOR
; ============================================================

Source: "payload\aplicacion\*"; \
    DestDir: "{app}\aplicacion"; \
    Flags: ignoreversion recursesubdirs createallsubdirs; \
    Tasks: servidor


; ============================================================
; PYTHON
; MONOPUESTO
; ============================================================

Source: "payload\python\*"; \
    DestDir: "{app}\python"; \
    Flags: ignoreversion recursesubdirs createallsubdirs; \
    Tasks: monopuesto


; ============================================================
; PYTHON
; SERVIDOR
; ============================================================

Source: "payload\python\*"; \
    DestDir: "{app}\python"; \
    Flags: ignoreversion recursesubdirs createallsubdirs; \
    Tasks: servidor


; ============================================================
; WINSW
; MONOPUESTO
; ============================================================

Source: "payload\servicio\*"; \
    DestDir: "{app}\servicio"; \
    Flags: ignoreversion recursesubdirs createallsubdirs onlyifdoesntexist; \
    Tasks: monopuesto


; ============================================================
; WINSW
; SERVIDOR
; ============================================================

Source: "payload\servicio\*"; \
    DestDir: "{app}\servicio"; \
    Flags: ignoreversion recursesubdirs createallsubdirs onlyifdoesntexist; \
    Tasks: servidor


; ============================================================
; SCRIPTS POWERSHELL
; Se instalan en las tres modalidades.
; ============================================================

Source: "scripts\\*"; \\
    DestDir: "{app}\\scripts"; \\
    Excludes: "servidor\\preparar_reinstalacion.ps1"; \\
    Flags: ignoreversion recursesubdirs createallsubdirs

Source: "scripts\\servidor\\preparar_reinstalacion.ps1"; \\
    Flags: dontcopy


; ============================================================
; CONFIGURACION
; MONOPUESTO
; ============================================================

Source: "configuracion\*"; \
    DestDir: "{app}\configuracion"; \
    Flags: ignoreversion recursesubdirs createallsubdirs; \
    Tasks: monopuesto


; ============================================================
; CONFIGURACION
; SERVIDOR
; ============================================================

Source: "configuracion\*"; \
    DestDir: "{app}\configuracion"; \
    Flags: ignoreversion recursesubdirs createallsubdirs; \
    Tasks: servidor


; ============================================================
; MARIADB
; Solo cuando se selecciona MariaDB.
; ============================================================

Source: "payload\mariadb\*"; \
    DestDir: "{app}\mariadb"; \
    Flags: ignoreversion recursesubdirs createallsubdirs onlyifdoesntexist; \
    Tasks: mariadb


; ============================================================
; MYSQL
; Solo cuando se selecciona MySQL.
; ============================================================

Source: "payload\mysql-reducido\*"; \
    DestDir: "{app}\mysql"; \
    Flags: ignoreversion recursesubdirs createallsubdirs onlyifdoesntexist; \
    Tasks: mysql


[Icons]

; ============================================================
; ACCESO DIRECTO EN MENU INICIO
; MONOPUESTO
; ============================================================

Name: "{group}\MiProyecto ERP"; \
    Filename: "{sys}\WindowsPowerShell\v1.0\powershell.exe"; \
    Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\scripts\servidor\iniciar_erp.ps1"" -DataRoot ""{commonappdata}\MiProyectoERP"""; \
    WorkingDir: "{app}"; \
    IconFilename: "{sys}\shell32.dll"; \
    IconIndex: 21; \
    Tasks: monopuesto


; ============================================================
; ACCESO DIRECTO EN MENU INICIO
; SERVIDOR
; ============================================================

Name: "{group}\MiProyecto ERP"; \
    Filename: "{sys}\WindowsPowerShell\v1.0\powershell.exe"; \
    Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\scripts\servidor\iniciar_erp.ps1"" -DataRoot ""{commonappdata}\MiProyectoERP"""; \
    WorkingDir: "{app}"; \
    IconFilename: "{sys}\shell32.dll"; \
    IconIndex: 21; \
    Tasks: servidor


; ============================================================
; ACCESO DIRECTO EN MENU INICIO
; CLIENTE
; ============================================================

Name: "{group}\MiProyecto ERP"; \
    Filename: "{sys}\WindowsPowerShell\v1.0\powershell.exe"; \
    Parameters: "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File ""{app}\scripts\cliente\abrir_erp_cliente.ps1"" -DataRoot ""{commonappdata}\MiProyectoERP"""; \
    WorkingDir: "{app}\scripts\cliente"; \
    IconFilename: "{sys}\shell32.dll"; \
    IconIndex: 220; \
    Tasks: cliente


; ============================================================
; ACCESO DIRECTO EN ESCRITORIO
; MONOPUESTO
; ============================================================

Name: "{autodesktop}\MiProyecto ERP"; \
    Filename: "{sys}\WindowsPowerShell\v1.0\powershell.exe"; \
    Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\scripts\servidor\iniciar_erp.ps1"" -DataRoot ""{commonappdata}\MiProyectoERP"""; \
    WorkingDir: "{app}"; \
    IconFilename: "{sys}\shell32.dll"; \
    IconIndex: 21; \
    Tasks: monopuesto


; ============================================================
; ACCESO DIRECTO EN ESCRITORIO
; SERVIDOR
; ============================================================

Name: "{autodesktop}\MiProyecto ERP"; \
    Filename: "{sys}\WindowsPowerShell\v1.0\powershell.exe"; \
    Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\scripts\servidor\iniciar_erp.ps1"" -DataRoot ""{commonappdata}\MiProyectoERP"""; \
    WorkingDir: "{app}"; \
    IconFilename: "{sys}\shell32.dll"; \
    IconIndex: 21; \
    Tasks: servidor


; ============================================================
; ACCESO DIRECTO EN ESCRITORIO
; CLIENTE
; ============================================================

Name: "{autodesktop}\MiProyecto ERP"; \
    Filename: "{sys}\WindowsPowerShell\v1.0\powershell.exe"; \
    Parameters: "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File ""{app}\scripts\cliente\abrir_erp_cliente.ps1"" -DataRoot ""{commonappdata}\MiProyectoERP"""; \
    WorkingDir: "{app}\scripts\cliente"; \
    IconFilename: "{sys}\shell32.dll"; \
    IconIndex: 220; \
    Tasks: cliente


; ============================================================
; DESINSTALADOR
; ============================================================

Name: "{group}\Desinstalar MiProyecto ERP"; \
    Filename: "{uninstallexe}"