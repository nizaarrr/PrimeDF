; Pemasang PrimeDF untuk Windows (Inno Setup 6.5 atau lebih baru).
; Dibangun otomatis oleh .github/workflows/build.yml dari isi dist\PrimeDF.
#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif

[Setup]
AppId={{456BD0FA-A26F-4CE8-973A-62BD71830607}
AppName=PrimeDF
AppVersion={#AppVersion}
AppVerName=PrimeDF {#AppVersion}
AppPublisher=PrimeDF
VersionInfoVersion={#AppVersion}
DefaultDirName={autopf}\PrimeDF
DefaultGroupName=PrimeDF
DisableProgramGroupPage=yes
; Bawaan memasang untuk semua pengguna (butuh admin). Dialog di awal tetap memberi pilihan
; "hanya untuk saya" agar bisa dipasang di komputer tanpa hak admin.
PrivilegesRequired=admin
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=Output
OutputBaseFilename=PrimeDF-Setup-{#AppVersion}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
UninstallDisplayIcon={app}\PrimeDF.exe
UninstallDisplayName=PrimeDF {#AppVersion}
ChangesAssociations=yes
ShowLanguageDialog=no
LanguageDetectionMethod=none
#if FileExists(AddBackslash(SourcePath) + "..\icon.ico")
SetupIconFile=..\icon.ico
#endif

[Languages]
#if FileExists(AddBackslash(SourcePath) + "Indonesian.isl")
Name: "id"; MessagesFile: "Indonesian.isl"
#endif
Name: "en"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Buat ikon PrimeDF di Desktop"; GroupDescription: "Pintasan:"
Name: "pdfopenwith"; Description: "Tambahkan PrimeDF ke menu ""Buka dengan"" untuk berkas PDF"; GroupDescription: "Berkas PDF:"

[Files]
Source: "..\dist\PrimeDF\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\PrimeDF"; Filename: "{app}\PrimeDF.exe"
Name: "{autodesktop}\PrimeDF"; Filename: "{app}\PrimeDF.exe"; Tasks: desktopicon

[Registry]
; PrimeDF hanya ditambahkan sebagai pilihan. Aplikasi PDF bawaan tetap dipilih sendiri oleh pengguna.
Root: HKA; Subkey: "Software\Classes\PrimeDF.PDF"; ValueType: string; ValueData: "Dokumen PDF"; Flags: uninsdeletekey; Tasks: pdfopenwith
Root: HKA; Subkey: "Software\Classes\PrimeDF.PDF\DefaultIcon"; ValueType: string; ValueData: """{app}\PrimeDF.exe"",0"; Tasks: pdfopenwith
Root: HKA; Subkey: "Software\Classes\PrimeDF.PDF\shell\open\command"; ValueType: string; ValueData: """{app}\PrimeDF.exe"" ""%1"""; Tasks: pdfopenwith
Root: HKA; Subkey: "Software\Classes\.pdf\OpenWithProgids"; ValueType: string; ValueName: "PrimeDF.PDF"; ValueData: ""; Flags: uninsdeletevalue; Tasks: pdfopenwith
Root: HKA; Subkey: "Software\Classes\Applications\PrimeDF.exe"; ValueType: string; ValueName: "FriendlyAppName"; ValueData: "PrimeDF"; Flags: uninsdeletekey; Tasks: pdfopenwith
Root: HKA; Subkey: "Software\Classes\Applications\PrimeDF.exe\SupportedTypes"; ValueType: string; ValueName: ".pdf"; ValueData: ""; Tasks: pdfopenwith

[Run]
Filename: "{app}\PrimeDF.exe"; Description: "Jalankan PrimeDF sekarang"; Flags: nowait postinstall skipifsilent

; Data pengguna di %LOCALAPPDATA%\PrimeDF (ID digital, stempel, daftar berkas terbaru) sengaja tidak
; dihapus saat PrimeDF dicopot, agar ID digital tidak hilang tanpa sengaja.
