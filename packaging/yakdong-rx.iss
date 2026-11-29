; Inno Setup 스크립트(UTF-8 BOM — 한글 문자열 때문에 지우지 않는다) — 사용자 단위 설치본(ADR-002 1-1·1-2·6-2·7-5). GitHub 윈도우 빌드에서만 돈다.
;
;   ISCC /DAppVersion=<판 번호> packaging\yakdong-rx.iss
;
; 적용 모드(자동 업데이트, ADR-006 3·12): 앱이 /YRXAPPLY=1 /YRXEXE=<앱 실행 파일> 과 /SILENT 등으로 띄운다.
; 앱 뮤텍스가 풀리기를 최대 30초 기다리고, 끝날 때 앱을 --from-setup 표지를 붙여 한 번 다시 띄운다. 그 밖의 설치는 이전과 같다.
;
; 입력: packaging\dist\yakdong-rx\(PyInstaller onedir 산출) · packaging\MicrosoftEdgeWebview2Setup.exe(빌드가 내려받음)
;
; ⚠ 이 설치기는 자료 폴더(%LOCALAPPDATA%\yakdong-rx)를 모른다. 제거해도 처방 자료가 남아야 한다.
;   지우는 절과 자료 폴더 계열 상수를 이 파일에 두지 않는다 — 빌드 워크플로가 주석 아닌 줄에서 찾으면 실패시킨다.

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif

[Setup]
; ⚠ AppId는 절대 바꾸지 않는다. 바꾸면 새 판이 옛 판을 덮어 깔지 못하고 둘이 나란히 설치된다.
AppId={{978E2E98-F4C4-4ADE-9529-726EE0AB9534}
AppName=약동
AppVersion={#AppVersion}
AppPublisher=yakdong-rx
DefaultDirName={autopf}\yakdong-rx
DisableDirPage=yes
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
; ⚠ 실행기의 단일 실행 뮤텍스와 같은 이름. 앱이 돌고 있으면 설치·제거를 멈춘다. 바꾸지 않는다.
AppMutex=yakdong-rx-single-instance
; ⚠ 자동 업데이트(ADR-006 3-6) — 설치기가 도는 동안 있는 뮤텍스. 앱이 이것을 보면 기동하지 않고 끝낸다. 바꾸지 않는다.
SetupMutex=yakdong-rx-setup-running
; 남의 프로세스를 닫거나 다시 띄우지 않는다(ADR-006 12-4). 앱이 떠 있으면 위 AppMutex가 먼저 막는다.
CloseApplications=no
RestartApplications=no
SetupIconFile=yakdong-rx.ico
UninstallDisplayIcon={app}\yakdong-rx.exe
OutputDir=Output
OutputBaseFilename=yakdong-rx-setup-{#AppVersion}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern

[Languages]
Name: "korean"; MessagesFile: "compiler:Languages\Korean.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
; 산출 폴더에는 빌드가 만든 제3자 라이선스 고지(THIRD_PARTY_NOTICES.txt)가 함께 있다 — 설치 폴더에 그대로 놓인다.
Source: "dist\yakdong-rx\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "MicrosoftEdgeWebview2Setup.exe"; Flags: dontcopy

[Icons]
Name: "{userprograms}\약동"; Filename: "{app}\yakdong-rx.exe"
Name: "{userdesktop}\약동"; Filename: "{app}\yakdong-rx.exe"; Tasks: desktopicon

[Run]
; --from-setup: 설치기가 끝에 띄운 실행의 표지(ADR-006 3-6·12-3). 설치기 뮤텍스가 남은 채 떠도 앱이 끝나지 않는다. 바꾸지 않는다.
Filename: "{app}\yakdong-rx.exe"; Parameters: "--from-setup"; Description: "{cm:LaunchProgram,약동}"; Flags: nowait postinstall skipifsilent

[Code]
const
  WebView2Client = 'Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}';
  { 앱 단일 실행 뮤텍스 — 위 AppMutex와 같은 이름. }
  AppMutexName = 'yakdong-rx-single-instance';
  { 다시 띄운 실행의 표지 — 앱(desktop.FROM_SETUP_ARG)과 같은 글자. 바꾸지 않는다(ADR-006 3-6). }
  FromSetupArg = '--from-setup';
  { 적용 모드에서 앱 뮤텍스를 기다리는 횟수(0.5초 간격 → 30초, ADR-006 12-2). }
  ApplyWaitTurns = 60;

var
  { 다시 띄우기는 한 번뿐이다. InitializeSetup이 앱이 떠 있어 그만둘 때는 띄우지 않는다. }
  RelaunchDone: Boolean;

function ApplyMode(): Boolean;
begin
  Result := ExpandConstant('{param:YRXAPPLY|0}') = '1';
end;

{ 적용 모드에서 앱이 넘긴 실행 파일을 기다리지 않고 한 번 띄운다(ADR-006 3-5·12-3).
  설치 폴더 상수(app)를 쓰지 않는다 — 설치 폴더가 정해지기 전에 끝난 갈래에서 펼치면 예외가 난다.
  표지 인자를 붙인다 — 이 실행이 볼 때 설치기 뮤텍스가 아직 있어, 표지가 없으면 앱이 조용히 끝난다(3-6).
  기록의 'YRX' 줄은 러너 여정(12-7 ⑨)이 어느 갈래에서 돌았는지 읽는 자리다. }
procedure RelaunchApp(Where: String);
var
  Exe: String;
  ResultCode: Integer;
begin
  if RelaunchDone or not ApplyMode() then
    exit;
  RelaunchDone := True;
  Exe := ExpandConstant('{param:YRXEXE|}');
  if Exe = '' then
  begin
    Log('YRX relaunch skipped: no YRXEXE (' + Where + ')');
    exit;
  end;
  if Exec(Exe, FromSetupArg, '', SW_SHOWNORMAL, ewNoWait, ResultCode) then
    Log('YRX relaunch (' + Where + ')')
  else
    Log('YRX relaunch failed (' + Where + ') code ' + IntToStr(ResultCode));
end;

{ 적용 모드: 앱 뮤텍스가 풀리기를 기다린다. AppMutex 검사는 /SUPPRESSMSGBOXES에서 기다리지 않고 실패한다.
  30초가 지나도 잡혀 있으면 앱이 떠 있는 것이므로 설치하지 않고, 다시 띄우지도 않는다(떠 있는 앱이 있다). }
function InitializeSetup(): Boolean;
var
  Turn: Integer;
begin
  Result := True;
  if not ApplyMode() then
    exit;
  Log('YRX apply mode: InitializeSetup');
  Turn := 0;
  while CheckForMutexes(AppMutexName) do
  begin
    if Turn >= ApplyWaitTurns then
    begin
      Log('YRX app mutex still held after 30 s: not installing');
      RelaunchDone := True;
      Result := False;
      exit;
    end;
    Sleep(500);
    Turn := Turn + 1;
  end;
  Log('YRX app mutex free after ' + IntToStr(Turn * 500) + ' ms');
end;

procedure DeinitializeSetup();
begin
  if ApplyMode() then
    Log('YRX DeinitializeSetup');
  RelaunchApp('DeinitializeSetup');
end;

function HasVersion(Root: Integer; SubKey: String): Boolean;
var
  Version: String;
begin
  Result := RegQueryStringValue(Root, SubKey, 'pv', Version)
    and (Trim(Version) <> '') and (Version <> '0.0.0.0');
end;

{ Microsoft 배포 문서의 감지 방법: pv 값이 0.0.0.0보다 커야 설치된 것. HKLM32는 64비트 윈도우에서 WOW6432Node를 본다. }
function WebView2Installed(): Boolean;
begin
  Result := HasVersion(HKLM32, 'SOFTWARE\' + WebView2Client)
    or HasVersion(HKCU, 'Software\' + WebView2Client);
end;

{ 0.24.x까지의 앱 이름 「약동 처방전」으로 만든 바로가기. 이름을 바꾼 판으로 덮어 깔 때 옛 바로가기가 남지 않게 지운다.
  없으면 조용히 넘어간다. 설치 단계의 파일 지우기 절은 이 파일에 두지 않는 규칙이라 여기서 지운다. }
procedure RemoveOldShortcuts();
begin
  DeleteFile(ExpandConstant('{userprograms}\약동 처방전.lnk'));
  DeleteFile(ExpandConstant('{userdesktop}\약동 처방전.lnk'));
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  ResultCode: Integer;
begin
  if CurStep <> ssPostInstall then
    exit;
  RemoveOldShortcuts();
  if WebView2Installed() then
    exit;
  { 동봉 부트스트래퍼(인터넷 필요). 관리자 아닌 프로세스라 사용자 단위로 깔린다. 실패해도 설치는 마친다. }
  ExtractTemporaryFile('MicrosoftEdgeWebview2Setup.exe');
  Exec(ExpandConstant('{tmp}\MicrosoftEdgeWebview2Setup.exe'), '/silent /install', '',
    SW_HIDE, ewWaitUntilTerminated, ResultCode);
  if not WebView2Installed() then
    SuppressibleMsgBox('화면 부품(WebView2)을 설치하지 못했습니다 — 인터넷 연결 후 다시 설치하세요.',
      mbError, MB_OK, IDOK);
end;
