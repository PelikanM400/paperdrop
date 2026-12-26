#ifndef StageDir
  #error StageDir must name the PyInstaller one-directory bundle
#endif
#ifndef BaseVersion
  #error BaseVersion must be the numeric PaperDrop package version
#endif

[Setup]
AppId={{5AD8237C-B81D-4476-AF83-48B3BA63874B}
AppName=PaperDrop Preview
AppVersion={#BaseVersion}
AppPublisher=PaperDrop
AppPublisherURL=https://github.com/PelikanM400/paperdrop
VersionInfoVersion={#BaseVersion}.0
VersionInfoDescription=PaperDrop Setup for Windows x64
SetupArchitecture=x64
ArchitecturesAllowed=x64os
ArchitecturesInstallIn64BitMode=x64os
MinVersion=10.0.22000
PrivilegesRequired=lowest
DefaultDirName={localappdata}\Programs\PaperDrop Preview
UsePreviousAppDir=yes
DisableDirPage=auto
DisableProgramGroupPage=yes
DefaultGroupName=PaperDrop Preview
CloseApplications=no
RestartApplications=no
UninstallDisplayName=PaperDrop Preview
UninstallDisplayIcon={app}\PaperDrop.exe
LicenseFile={#StageDir}\LICENSE.txt
OutputBaseFilename=PaperDrop-Setup-win-x64
Compression=lzma2/max
SolidCompression=yes

[Files]
Source: "{#StageDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{userprograms}\PaperDrop Preview"; Filename: "{app}\PaperDrop.exe"; WorkingDir: "{app}"

[Code]
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  PreviousDir: String;
begin
  Result := '';
  // UsePreviousAppDir restores a custom installation; /DIR must not move an
  // upgrade either, because the task action can already point at that EXE.
  if RegQueryStringValue(HKCU64,
    'Software\Microsoft\Windows\CurrentVersion\Uninstall\{5AD8237C-B81D-4476-AF83-48B3BA63874B}_is1',
    'Inno Setup: App Path', PreviousDir) and (PreviousDir <> '') then
    if CompareText(RemoveBackslashUnlessRoot(PreviousDir),
      RemoveBackslashUnlessRoot(ExpandConstant('{app}'))) <> 0 then begin
      Result := 'PaperDrop is already installed at ' + PreviousDir +
        '. Run this installer without /DIR to keep any existing scheduled task working.';
      Log(Result);
    end;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  ResultCode: Integer;
  Failure: String;
begin
  // usUninstall runs after confirmation and mutex checks, but before any
  // file deletion. InitializeUninstall runs even if the user clicks No.
  if CurUninstallStep <> usUninstall then
    Exit;

  Failure := '';
  Log('Removing the current user''s PaperDrop scheduled task.');
  if not Exec(ExpandConstant('{app}\PaperDrop.exe'), '--remove-schedule',
    ExpandConstant('{app}'), SW_HIDE, ewWaitUntilTerminated, ResultCode) then
    Failure := 'Could not start PaperDrop.exe: ' + SysErrorMessage(ResultCode)
  else if ResultCode <> 0 then
    Failure := 'PaperDrop task cleanup failed (exit code ' + IntToStr(ResultCode) + ').';

  if Failure <> '' then begin
    Failure := Failure + #13#10 +
      'Uninstall stopped before deleting any PaperDrop files. Make sure PaperDrop.exe is present and Task Scheduler is available, then try again.';
    Log(Failure);
    SuppressibleMsgBox(Failure, mbError, MB_OK, IDOK);
    Abort;
  end;

  Log('PaperDrop scheduled task cleanup completed.');
end;
