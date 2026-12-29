; Мастер установки. Собирается через setup\build.ps1, версия приходит из paths.py.
#define Name "Carrozzeria Hall Studio"
#define Site "https://github.com/a-bakhtiyarovich/ConverterHallStudio"
#ifndef Version
  #error Запустите setup\build.ps1
#endif

[Setup]
AppId={{AB1855CC-D0AC-414F-8004-0259FEA69C76}
AppName={#Name}
AppVersion={#Version}
AppVerName={#Name} {#Version}
AppPublisher=WolfCorp
AppPublisherURL=https://wolf-corp.uz
AppSupportURL={#Site}
AppUpdatesURL={#Site}/releases/latest
AppMutex=WolfCorp.CarrozzeriaHallStudio
VersionInfoVersion={#Version}
VersionInfoDescription=Установка {#Name}
; ставится для текущего человека, без прав администратора
PrivilegesRequired=lowest
DefaultDirName={autopf}\{#Name}
DisableWelcomePage=no
DisableProgramGroupPage=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
UninstallDisplayName={#Name}
UninstallDisplayIcon={app}\{#Name}.exe
OutputDir=..\build
OutputBaseFilename=CarrozzeriaHallStudio-Setup-{#Version}
Compression=lzma2/max
SolidCompression=yes
LZMAUseSeparateProcess=yes
LZMANumBlockThreads=4
SetupIconFile=..\ui\static\brand\wolfcorp.ico
WizardStyle=modern dark windows11 hidebevels
WizardBackColor=#17191d
WizardImageFile=art\wizard-100.png,art\wizard-150.png,art\wizard-200.png
WizardSmallImageFile=art\corner-100.png,art\corner-150.png,art\corner-200.png

[Languages]
Name: ru; MessagesFile: compiler:Languages\Russian.isl

[Messages]
WelcomeLabel2=Программа добавляет песням глубокий бас и эхо концертного зала.
FinishedLabel=[name] на вашем компьютере.%n%nГотовые песни будут попадать в «Музыку», папка {#Name}.

[Tasks]
Name: desktop; Description: Ярлык на рабочем столе

[InstallDelete]
; при обновлении старые компоненты не должны смешаться с новыми
Type: filesandordirs; Name: {app}\hall-studio-components

[Files]
Source: ..\build\{#Version}\{#Name}\*; DestDir: {app}; Flags: recursesubdirs ignoreversion
Source: ..\LICENSE; DestDir: {app}; DestName: Лицензия.txt; Flags: ignoreversion
Source: ..\build\licenses.txt; DestDir: {app}; DestName: Лицензии компонентов.txt; Flags: ignoreversion

[Icons]
Name: {autoprograms}\{#Name}; Filename: {app}\{#Name}.exe; AppUserModelID: WolfCorp.CarrozzeriaHallStudio
Name: {autodesktop}\{#Name}; Filename: {app}\{#Name}.exe; AppUserModelID: WolfCorp.CarrozzeriaHallStudio; Tasks: desktop

[Run]
Filename: {app}\{#Name}.exe; Description: Запустить {#Name}; Flags: postinstall nowait skipifsilent

[UninstallDelete]
; своё служебное убираем, песни и сохранённые настройки оставляем
Type: files; Name: {localappdata}\{#Name}\log.txt
Type: files; Name: {localappdata}\{#Name}\assets\ir\arena.wav
Type: files; Name: {localappdata}\{#Name}\assets\ir\concert_hall.wav
Type: dirifempty; Name: {localappdata}\{#Name}\assets\ir
Type: dirifempty; Name: {localappdata}\{#Name}\assets
Type: dirifempty; Name: {localappdata}\{#Name}

[Code]
function CanWrite(Folder: String): Boolean;
var
  Existing, Probe: String;
begin
  Existing := Folder;
  while (Existing <> '') and not DirExists(Existing) and (ExtractFileDir(Existing) <> Existing) do
    Existing := ExtractFileDir(Existing);
  Probe := AddBackslash(Existing) + 'hall-studio-probe-' + IntToStr(Random(1000000));
  Result := CreateDir(Probe);
  if Result then
    RemoveDir(Probe);
end;

function NextButtonClick(CurPageID: Integer): Boolean;
begin
  Result := True;
  if (CurPageID = wpSelectDir) and not CanWrite(WizardDirValue) then
  begin
    MsgBox('В эту папку Windows не разрешает устанавливать программы без прав администратора.' + #13#10#13#10 +
      'Выберите другую, например на диске D или в своих документах.', mbError, MB_OK);
    Result := False;
  end;
end;
