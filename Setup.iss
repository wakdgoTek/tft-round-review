[Setup]
AppId=TftRoundReview.Desktop
AppName=TFT 라운드 복기
AppVersion={#AppVersion}
AppPublisher=wakdgoTek
AppPublisherURL=https://github.com/wakdgoTek/tft-round-review
AppUpdatesURL=https://github.com/wakdgoTek/tft-round-review/releases/latest
DefaultDirName={localappdata}\Programs\TFT Round Review
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
OutputBaseFilename=TFT-Round-Review-Setup
SetupIconFile=TFT-Round-Review.ico
UninstallDisplayIcon={app}\TFT-Round-Review.exe
CloseApplications=yes
RestartApplications=no
WizardStyle=modern
Compression=none

[Languages]
Name: "korean"; MessagesFile: "compiler:Languages\Korean.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Files]
Source: "{#BuildDir}\TFT-Round-Review.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#BuildDir}\RUNTIME-LICENSES.txt"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{userdesktop}\TFT 라운드 복기"; Filename: "{app}\TFT-Round-Review.exe"; WorkingDir: "{app}"; IconFilename: "{app}\TFT-Round-Review.exe"; AppUserModelID: TftRoundReview.Desktop
Name: "{userprograms}\TFT 라운드 복기"; Filename: "{app}\TFT-Round-Review.exe"; WorkingDir: "{app}"; IconFilename: "{app}\TFT-Round-Review.exe"; AppUserModelID: TftRoundReview.Desktop

[Registry]
Root: HKCU; Subkey: "Software\TFT-Round-Review"; ValueType: string; ValueName: "InstallPath"; ValueData: "{app}"; Flags: uninsdeletevalue uninsdeletekeyifempty

[Run]
Filename: "{app}\TFT-Round-Review.exe"; Description: "TFT 라운드 복기 실행"; Flags: nowait postinstall skipifsilent
