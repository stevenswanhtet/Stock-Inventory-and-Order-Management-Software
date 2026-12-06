; Inno Setup script - builds EucalyptusInventory-Setup-<version>.exe
; Build the PyInstaller folder first, then:  iscc packaging\installer.iss
#define AppName "Eucalyptus Inventory"
#define AppVersion "1.0.0"
#define AppPublisher "Eucalyptus Co.Ltd"
#define AppExe "EucalyptusInventory.exe"

[Setup]
AppId={{B1DA9594-D2FF-4B8C-84CF-D2AC7442C2AB}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher={#AppPublisher}
DefaultDirName={autopf}\Eucalyptus Inventory
DefaultGroupName=Eucalyptus Inventory
OutputDir=Output
OutputBaseFilename=EucalyptusInventory-Setup-{#AppVersion}
SetupIconFile=..\ecl_inventory\assets\icon.ico
UninstallDisplayIcon={app}\{#AppExe}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequiredOverridesAllowed=dialog

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Shortcuts:"

[Files]
Source: "..\dist\EucalyptusInventory\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{group}\EOS Dashboard"; Filename: "{app}\EOSDashboard.exe"
Name: "{group}\Uninstall {#AppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon
Name: "{autodesktop}\EOS Dashboard"; Filename: "{app}\EOSDashboard.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExe}"; Description: "Launch {#AppName}"; Flags: nowait postinstall skipifsilent
