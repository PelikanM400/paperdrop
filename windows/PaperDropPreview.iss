#ifndef StageDir
  #error StageDir must name the PyInstaller one-directory bundle
#endif
#ifndef BaseVersion
  #error BaseVersion must be the numeric PaperDrop package version
#endif

[Setup]
AppId={{5AD8237C-B81D-4476-AF83-48B3BA63874B}
AppName=PaperDrop Preview
AppVersion={#BaseVersion}-windows-preview
AppPublisher=PaperDrop
AppPublisherURL=https://github.com/PelikanM400/paperdrop
VersionInfoVersion={#BaseVersion}.0
VersionInfoDescription=PaperDrop Preview Setup for Windows x64
SetupArchitecture=x64
ArchitecturesAllowed=x64os
ArchitecturesInstallIn64BitMode=x64os
MinVersion=10.0.22000
PrivilegesRequired=lowest
DefaultDirName={localappdata}\Programs\PaperDrop Preview
DisableProgramGroupPage=yes
DefaultGroupName=PaperDrop Preview
CloseApplications=no
RestartApplications=no
UninstallDisplayName=PaperDrop Preview
UninstallDisplayIcon={app}\PaperDrop.exe
LicenseFile={#StageDir}\LICENSE.txt
OutputBaseFilename=PaperDrop-Setup-Preview-win-x64
Compression=lzma2/max
SolidCompression=yes

[Files]
Source: "{#StageDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{userprograms}\PaperDrop Preview"; Filename: "{app}\PaperDrop.exe"; WorkingDir: "{app}"
