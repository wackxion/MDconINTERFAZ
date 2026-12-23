; Receta de Inno Setup. Nombre, Titulo y Version llegan desde crear.py.
[Setup]
AppId={{6E0B2C53-7A41-4C0E-9B7D-2F1C8D5A9E31}
AppName={#Titulo}
AppVersion={#Version}
AppVerName={#Titulo} {#Version}
; Se instala solo para el usuario actual, sin pedir permisos de administrador.
PrivilegesRequired=lowest
DefaultDirName={autopf}\{#Titulo}
DisableProgramGroupPage=yes
DisableDirPage=auto
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
; Si está abierta (por ejemplo, al actualizar), se cierra antes de copiar.
CloseApplications=force
RestartApplications=no
SetupIconFile=..\static\icono.ico
UninstallDisplayIcon={app}\{#Nombre}.exe
WizardStyle=modern
Compression=lzma2/max
SolidCompression=yes
OutputDir=salida
OutputBaseFilename={#Archivo}

[Languages]
Name: "es"; MessagesFile: "compiler:Languages\Spanish.isl"

[Tasks]
Name: "escritorio"; Description: "{cm:CreateDesktopIcon}"

[InstallDelete]
; Saca los archivos de la versión anterior para que no se mezclen.
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "build\dist\{#Nombre}\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{autoprograms}\{#Titulo}"; Filename: "{app}\{#Nombre}.exe"
Name: "{autodesktop}\{#Titulo}"; Filename: "{app}\{#Nombre}.exe"; Tasks: escritorio

[Run]
Filename: "{app}\{#Nombre}.exe"; Description: "{cm:LaunchProgram,{#Titulo}}"; Flags: nowait postinstall

[UninstallRun]
Filename: "{sys}\taskkill.exe"; Parameters: "/F /T /IM {#Nombre}.exe"; Flags: runhidden; RunOnceId: "Cerrar"

[UninstallDelete]
Type: filesandordirs; Name: "{localappdata}\{#Nombre}"
