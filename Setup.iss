[Setup]
AppId=TftRoundReview.Desktop
AppName=헥스노트
AppVersion={#AppVersion}
VersionInfoVersion={#AppVersion}.0
VersionInfoTextVersion={#AppVersion}
VersionInfoProductName=HexNote
VersionInfoProductVersion={#AppVersion}.0
VersionInfoProductTextVersion={#AppVersion}
VersionInfoDescription=HexNote Windows Installer
AppPublisher=wakdgoTek
AppPublisherURL=https://app.hexnote.workers.dev/
AppUpdatesURL=https://github.com/wakdgoTek/tft-round-review/releases/latest
DefaultDirName={localappdata}\Programs\TFT Round Review
ShowLanguageDialog=no
DisableWelcomePage=yes
DisableDirPage=yes
DisableProgramGroupPage=yes
DisableFinishedPage=yes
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
Name: "{userdesktop}\헥스노트"; Filename: "{app}\TFT-Round-Review.exe"; WorkingDir: "{app}"; IconFilename: "{app}\TFT-Round-Review.exe"; AppUserModelID: TftRoundReview.Desktop
Name: "{userprograms}\헥스노트"; Filename: "{app}\TFT-Round-Review.exe"; WorkingDir: "{app}"; IconFilename: "{app}\TFT-Round-Review.exe"; AppUserModelID: TftRoundReview.Desktop

[Registry]
Root: HKCU; Subkey: "Software\TFT-Round-Review"; ValueType: string; ValueName: "InstallPath"; ValueData: "{app}"; Flags: uninsdeletevalue uninsdeletekeyifempty

Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueName: "HexNoteTFT"; Flags: dontcreatekey uninsdeletevalue

[UninstallDelete]
Type: files; Name: "{app}\HexNoteWatcher.exe"

[Run]
Filename: "{app}\TFT-Round-Review.exe"; WorkingDir: "{app}"; Flags: nowait skipifsilent

[Code]
const
  BM_CLICK = $00F5;

var
  StartedInstall: Boolean;

procedure CurPageChanged(CurPageID: Integer);
begin
  { Only advance our own summary page once. Keep progress, cancellation,
    files-in-use errors and any OS prompts interactive. }
  if (CurPageID = wpReady) and not WizardSilent and not StartedInstall then
  begin
    StartedInstall := True;
    { The page-change callback runs before the wizard accepts navigation.
      Queue the transition on this installer's own Ready button. }
    PostMessage(WizardForm.NextButton.Handle, BM_CLICK, 0, 0);
  end;
end;

procedure NotifyShell(EventId: Integer; Flags: Cardinal; Path: string; Unused: Integer);
  external 'SHChangeNotify@shell32.dll stdcall';

procedure RefreshDesktopShortcut;
var
  LinkPath: string;
begin
  LinkPath := ExpandConstant('{userdesktop}\헥스노트.lnk');
  if FileExists(LinkPath) then
  begin
    { SHCNE_UPDATEITEM and SHCNE_UPDATEDIR, Unicode paths, asynchronous flush. }
    NotifyShell($2000, $2005, LinkPath, 0);
    NotifyShell($1000, $2005, ExtractFileDir(LinkPath), 0);
    Log('HexNote desktop shortcut refresh requested');
  end;
end;

procedure RemoveOwnedLegacyShortcut(const LinkPath: string);
var
  Shell, Shortcut: Variant;
  TempLink: string;
begin
  TempLink := ExpandConstant('{tmp}\legacy-tft-review.lnk');
  if not FileCopy(LinkPath, TempLink, False) then
    Exit;
  try
    Shell := CreateOleObject('WScript.Shell');
    Shortcut := Shell.CreateShortcut(TempLink);
    if CompareText(Shortcut.TargetPath, ExpandConstant('{app}\TFT-Round-Review.exe')) = 0 then
      DeleteFile(LinkPath);
  except
    Log('Could not inspect the old application shortcut.');
  end;
  DeleteFile(TempLink);
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssPostInstall then
  begin
    RemoveOwnedLegacyShortcut(ExpandConstant('{userdesktop}\TFT 라운드 복기.lnk'));
    RemoveOwnedLegacyShortcut(ExpandConstant('{userprograms}\TFT 라운드 복기.lnk'));
    RefreshDesktopShortcut;
  end;
end;
