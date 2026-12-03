; SPDX-License-Identifier: AGPL-3.0-or-later
; Copyright (C) 2026 David HARPUTOGLU
; Tutarlı (édition libre) et édition privée — installeur Windows (Inno Setup 6)
;   python packaging\windows\messages.py        (textes de l'installeur, depuis backend\vdf\locales)
;   iscc /DAppVersion=0.1.0 /DEdition=public packaging\windows\installer.iss     (Tutarlı)
;   iscc /DAppVersion=0.1.0 /DEdition=prive packaging\windows\installer.iss      (édition privée)
; Le programme doit être construit avant dans dist\<WinName> (voir vdf.spec, même édition).
;
; Installation personnalisée :
;   - pour tous les utilisateurs (administrateur Windows) ou pour moi seulement ;
;   - dossier du programme, langue de l'application, dossier des données ;
;   - administrateur de l'application : créé maintenant, ou par la personne qui l'ouvrira la première fois
;     (l'informaticien qui installe ne devient pas administrateur s'il ne le veut pas) ;
;   - langues de lecture des factures (OCR), dossier surveillé, port, accès depuis le réseau.

#ifndef AppVersion
  #define AppVersion "0.1.0"
#endif
#ifndef Edition
  #define Edition "public"
#endif
; nom, programme, identifiant Windows, adresse et langues de l'édition : editions.iss, écrit par messages.py
; (WinName : sans accent ni caractère spécial, pour le programme, les dossiers et la règle du pare-feu)
#include "editions.iss"
#define AppIcon "logo-" + Edition + ".ico"
#define AppExe WinName + ".exe"
#define DataName WinName

#include "messages.iss"

[Setup]
AppId={{{#AppGuid}}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher=David HARPUTOGLU
#if AppURL != ""
AppPublisherURL={#AppURL}
#endif
AppContact=kasparof57@gmail.com
DefaultDirName={autopf}\{#WinName}
DefaultGroupName={#AppName}
DisableDirPage=no
DisableProgramGroupPage=auto
AllowNoIcons=yes
UsePreviousAppDir=yes
UsePreviousTasks=yes
OutputDir=..\..\dist
OutputBaseFilename={#LowerCase(WinName)}-{#AppVersion}-windows-x64-setup
SetupIconFile=..\..\assets\{#AppIcon}
UninstallDisplayIcon={app}\{#AppExe}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
; « Pour tous les utilisateurs » (droits d'administrateur Windows) ou « pour moi seulement » : choix proposé au début
PrivilegesRequired=admin
PrivilegesRequiredOverridesAllowed=dialog
ShowLanguageDialog=yes
#if Edition == "public"
; Édition publique : logiciel libre sous GNU AGPL v3 ou ultérieure, affichée pendant l'installation.
LicenseFile=..\..\LICENSE
#endif
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "fr"; MessagesFile: "compiler:Languages\French.isl"
Name: "en"; MessagesFile: "compiler:Default.isl"
Name: "tr"; MessagesFile: "compiler:Languages\Turkish.isl"
#if Edition == "public"
Name: "es"; MessagesFile: "compiler:Languages\Spanish.isl"
Name: "pt"; MessagesFile: "compiler:Languages\Portuguese.isl"
Name: "it"; MessagesFile: "compiler:Languages\Italian.isl"
#endif

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"
Name: "ocr"; Description: "{cm:inst_task_ocr}"; GroupDescription: "{cm:inst_task_options}"; Check: WingetAvailable
Name: "startup"; Description: "{cm:inst_task_startup}"; GroupDescription: "{cm:inst_task_options}"; Flags: unchecked
Name: "network"; Description: "{cm:inst_task_network}"; GroupDescription: "{cm:inst_task_options}"; Flags: unchecked

[Dirs]
; dossier des données : gardé à la désinstallation ; en installation « pour tous », chaque compte Windows peut y écrire
Name: "{code:GetDataDir}"; Permissions: users-modify; Flags: uninsneveruninstall; Check: IsAdminInstallMode
Name: "{code:GetDataDir}"; Flags: uninsneveruninstall; Check: not IsAdminInstallMode

[Files]
Source: "..\..\dist\{#WinName}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\..\README.md"; DestDir: "{app}"; Flags: ignoreversion
#if Edition == "public"
Source: "..\..\LICENSE"; DestDir: "{app}"; DestName: "LICENSE.txt"; Flags: ignoreversion
#endif

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{group}\{cm:UninstallProgram,{#AppName}}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon
Name: "{autostartup}\{#AppName}"; Filename: "{app}\{#AppExe}"; Parameters: "--no-browser"; Tasks: startup

[Run]
Filename: "{cmd}"; Parameters: "/c winget install -e --id UB-Mannheim.TesseractOCR --accept-package-agreements --accept-source-agreements --silent"; StatusMsg: "{cm:inst_installing_ocr}"; Flags: runhidden waituntilterminated; Tasks: ocr
Filename: "{app}\{#AppExe}"; Parameters: "--data ""{code:GetDataDir}"" --installer-langues {code:GetOcrLangs}"; StatusMsg: "{cm:inst_ocr_downloading}"; Flags: runhidden waituntilterminated
Filename: "{app}\{#AppExe}"; Description: "{cm:LaunchProgram,{#AppName}}"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "{cmd}"; Parameters: "/c taskkill /f /im {#AppExe}"; Flags: runhidden; RunOnceId: "StopApp"
Filename: "{sys}\netsh.exe"; Parameters: "advfirewall firewall delete rule name=""{#WinName}"""; Flags: runhidden; RunOnceId: "Firewall"

[UninstallDelete]
Type: files; Name: "{app}\config.env"

[Code]
var
  LangPage: TInputOptionWizardPage;
  DataPage: TInputDirWizardPage;
  AdminChoicePage: TInputOptionWizardPage;
  AdminPage: TInputQueryWizardPage;
  TempBox: TNewCheckBox;
  OcrPage: TInputOptionWizardPage;
  WatchPage: TInputDirWizardPage;
  PortPage: TInputQueryWizardPage;
  LangCodes, OcrCodes: TArrayOfString;

function WingetAvailable: Boolean;
var
  Code: Integer;
begin
  Result := Exec(ExpandConstant('{cmd}'), '/c where winget', '', SW_HIDE, ewWaitUntilTerminated, Code) and (Code = 0);
end;

{ "fr=Français|en=English" -> codes dans Codes, libellés ajoutés à la page }
procedure FillOptions(Page: TInputOptionWizardPage; List: String; var Codes: TArrayOfString);
var
  Item: String;
  P, N: Integer;
begin
  N := 0;
  List := List + '|';
  while Length(List) > 1 do
  begin
    P := Pos('|', List);
    Item := Copy(List, 1, P - 1);
    Delete(List, 1, P);
    if Item <> '' then
    begin
      SetArrayLength(Codes, N + 1);
      Codes[N] := Copy(Item, 1, Pos('=', Item) - 1);
      Page.Add(Copy(Item, Pos('=', Item) + 1, Length(Item)) + '  (' + Codes[N] + ')');
      N := N + 1;
    end;
  end;
end;

function IndexOfCode(const Codes: TArrayOfString; Code: String): Integer;
var
  I: Integer;
begin
  Result := -1;
  for I := 0 to GetArrayLength(Codes) - 1 do
    if Codes[I] = Code then
    begin
      Result := I;
      Exit;
    end;
end;

function DefaultDataDir: String;
var
  Base: String;
begin
  if IsAdminInstallMode then
    Base := ExpandConstant('{commonappdata}')
  else
    Base := ExpandConstant('{localappdata}');
  Result := Base + '\{#DataName}';
#if Edition == "public"
  { données d'une version d'essai, d'avant le nom Tutarlı : reprises telles quelles }
  if (not DirExists(Result)) and DirExists(Base + '\VerificateurDevisFacture') then
    Result := Base + '\VerificateurDevisFacture';
#endif
end;

function GetDataDir(Param: String): String;
begin
  Result := RemoveBackslashUnlessRoot(Trim(DataPage.Values[0]));
end;

function AppLang: String;
begin
  if LangPage.SelectedValueIndex >= 0 then
    Result := LangCodes[LangPage.SelectedValueIndex]
  else
    Result := 'fr';
end;

function GetOcrLangs(Param: String): String;
var
  I: Integer;
begin
  Result := '';
  for I := 0 to GetArrayLength(OcrCodes) - 1 do
    if OcrPage.Values[I] then
    begin
      if Result <> '' then Result := Result + ',';
      Result := Result + OcrCodes[I];
    end;
  if Result = '' then Result := 'fra,eng';
end;

function AdminAlreadyThere: Boolean;
begin
  { mise à jour ou réinstallation : la base existe, l'administrateur aussi (on n'y touche pas) }
  Result := FileExists(GetDataDir('') + '\vdf.sqlite3');
end;

function UiToOcr(L: String): String;
var
  Map: String;
  P: Integer;
begin
  { langue de l'application -> langue de lecture OCR (codes de 3 lettres) }
  Map := '|fr=fra|en=eng|tr=tur|ar=ara|es=spa|pt=por|it=ita|az=aze|kk=kaz|ky=kir|uz=uzb|tt=tat|ug=uig|tk=tuk|';
  P := Pos('|' + L + '=', Map);
  if P > 0 then
    Result := Copy(Map, P + Length(L) + 2, 3)
  else
    Result := '';
end;

procedure InitializeWizard;
var
  I: Integer;
  Prev, PrevOcr: String;
begin
  { langue de l'application }
  LangPage := CreateInputOptionPage(wpSelectDir, CustomMessage('inst_lang_title'), CustomMessage('inst_lang_desc'), '', True, True);
  FillOptions(LangPage, '{#AppLangs}', LangCodes);
  Prev := GetPreviousData('AppLang', ActiveLanguage);
  I := IndexOfCode(LangCodes, Prev);
  if I < 0 then I := IndexOfCode(LangCodes, 'fr');
  if I < 0 then I := 0;
  LangPage.SelectedValueIndex := I;

  { dossier des données }
  DataPage := CreateInputDirPage(LangPage.ID, CustomMessage('inst_data_title'), CustomMessage('inst_data_desc'), '', False, '');
  DataPage.Add('');
  DataPage.Values[0] := GetPreviousData('DataDir', DefaultDataDir);
  if IsAdminInstallMode then
    DataPage.SubCaptionLabel.Caption := CustomMessage('inst_data_shared');

  { administrateur : maintenant, ou à la première ouverture }
  AdminChoicePage := CreateInputOptionPage(DataPage.ID, CustomMessage('inst_admin_title'), CustomMessage('inst_admin_desc'), '', True, False);
  AdminChoicePage.Add(CustomMessage('inst_admin_later'));
  AdminChoicePage.Add(CustomMessage('inst_admin_now'));
  AdminChoicePage.SelectedValueIndex := 0;

  AdminPage := CreateInputQueryPage(AdminChoicePage.ID, CustomMessage('inst_admin_form_title'), CustomMessage('inst_admin_form_desc'), '');
  AdminPage.Add(CustomMessage('inst_admin_user'), False);
  AdminPage.Add(CustomMessage('inst_admin_name'), False);
  AdminPage.Add(CustomMessage('inst_admin_pw'), True);
  AdminPage.Add(CustomMessage('inst_admin_pw2'), True);
  TempBox := TNewCheckBox.Create(AdminPage);
  TempBox.Parent := AdminPage.Surface;
  TempBox.Top := AdminPage.Edits[3].Top + AdminPage.Edits[3].Height + ScaleY(14);
  TempBox.Width := AdminPage.SurfaceWidth;
  TempBox.Height := ScaleY(18);
  TempBox.Caption := CustomMessage('inst_admin_temp');
  TempBox.Checked := True;

  { langues de lecture OCR }
  OcrPage := CreateInputOptionPage(AdminPage.ID, CustomMessage('inst_ocr_title'), CustomMessage('inst_ocr_desc'), '', False, True);
  FillOptions(OcrPage, '{#OcrLangs}', OcrCodes);
  PrevOcr := ',' + GetPreviousData('OcrLangs', 'fra,tur,eng,' + UiToOcr(AppLang)) + ',';
  for I := 0 to GetArrayLength(OcrCodes) - 1 do
    OcrPage.Values[I] := Pos(',' + OcrCodes[I] + ',', PrevOcr) > 0;

  { dossier surveillé (facultatif) }
  WatchPage := CreateInputDirPage(OcrPage.ID, CustomMessage('inst_watch_title'), CustomMessage('inst_watch_desc'), '', False, '');
  WatchPage.Add('');
  WatchPage.Values[0] := GetPreviousData('WatchDir', '');

  { port }
  PortPage := CreateInputQueryPage(wpSelectTasks, CustomMessage('inst_port_title'), '', CustomMessage('inst_port_desc'));
  PortPage.Add(CustomMessage('inst_port_label'), False);
  PortPage.Values[0] := GetPreviousData('Port', '8470');
end;

procedure RegisterPreviousData(PreviousDataKey: Integer);
begin
  SetPreviousData(PreviousDataKey, 'AppLang', AppLang);
  SetPreviousData(PreviousDataKey, 'DataDir', GetDataDir(''));
  SetPreviousData(PreviousDataKey, 'OcrLangs', GetOcrLangs(''));
  SetPreviousData(PreviousDataKey, 'WatchDir', Trim(WatchPage.Values[0]));
  SetPreviousData(PreviousDataKey, 'Port', Trim(PortPage.Values[0]));
end;

function ShouldSkipPage(PageID: Integer): Boolean;
begin
  Result := False;
  if PageID = AdminChoicePage.ID then
    Result := AdminAlreadyThere
  else if PageID = AdminPage.ID then
    Result := AdminAlreadyThere or (AdminChoicePage.SelectedValueIndex <> 1);
end;

procedure CurPageChanged(CurPageID: Integer);
begin
  { la langue choisie pour l'application pré-coche sa langue de lecture }
  if (CurPageID = OcrPage.ID) and (IndexOfCode(OcrCodes, UiToOcr(AppLang)) >= 0) then
    OcrPage.Values[IndexOfCode(OcrCodes, UiToOcr(AppLang))] := True;
end;

function NextButtonClick(CurPageID: Integer): Boolean;
var
  P: Integer;
begin
  Result := True;
  if CurPageID = AdminPage.ID then
  begin
    if Trim(AdminPage.Values[0]) = '' then
    begin
      MsgBox(CustomMessage('inst_admin_err_user'), mbError, MB_OK);
      Result := False;
    end
    else if Length(AdminPage.Values[2]) < 8 then
    begin
      MsgBox(CustomMessage('inst_admin_err_pw'), mbError, MB_OK);
      Result := False;
    end
    else if AdminPage.Values[2] <> AdminPage.Values[3] then
    begin
      MsgBox(CustomMessage('inst_admin_err_pw2'), mbError, MB_OK);
      Result := False;
    end;
  end
  else if CurPageID = PortPage.ID then
  begin
    P := StrToIntDef(Trim(PortPage.Values[0]), 0);
    if (P < 1024) or (P > 65535) then
    begin
      MsgBox(CustomMessage('inst_port_error'), mbError, MB_OK);
      Result := False;
    end;
  end;
end;

function NoQuotes(S: String): String;
var
  T: String;
begin
  T := Trim(S);
  StringChangeEx(T, '"', '', True);
  Result := T;
end;

procedure CreateAdmin;
var
  F, Params: String;
  Lines: TArrayOfString;
  Code: Integer;
begin
  { le mot de passe passe par un fichier temporaire, effacé par le programme aussitôt lu (jamais sur la ligne de commande) }
  F := ExpandConstant('{tmp}\vdf-admin.txt');
  SetArrayLength(Lines, 1);
  Lines[0] := AdminPage.Values[2];
  SaveStringsToUTF8File(F, Lines, False);
  Params := '--data "' + GetDataDir('') + '" --creer-admin "' + NoQuotes(AdminPage.Values[0]) + '" --mot-de-passe-fichier "' + F + '"';
  if NoQuotes(AdminPage.Values[1]) <> '' then
    Params := Params + ' --nom "' + NoQuotes(AdminPage.Values[1]) + '"';
  if TempBox.Checked then
    Params := Params + ' --provisoire';
  WizardForm.StatusLabel.Caption := CustomMessage('inst_admin_creating');
  if not Exec(ExpandConstant('{app}\{#AppExe}'), Params, '', SW_HIDE, ewWaitUntilTerminated, Code) or (Code <> 0) then
    MsgBox(CustomMessage('inst_admin_failed'), mbInformation, MB_OK);
  DeleteFile(F);
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  Lines: TArrayOfString;
  Host, Port, Watch: String;
  Code: Integer;
begin
  if CurStep = ssPostInstall then
  begin
    Port := Trim(PortPage.Values[0]);
    Watch := RemoveBackslashUnlessRoot(Trim(WatchPage.Values[0]));
    if WizardIsTaskSelected('network') then Host := '0.0.0.0' else Host := '127.0.0.1';
    SetArrayLength(Lines, 9);
    Lines[0] := '# {#AppName} — réglages écrits par l''installeur (modifiables, puis redémarrer l''application)';
    Lines[1] := 'VDF_HOST=' + Host;
    Lines[2] := 'VDF_PORT=' + Port;
    Lines[3] := 'VDF_EDITION={#Edition}';
    Lines[4] := 'VDF_LANG=' + AppLang;
    Lines[5] := 'VDF_DATA_DIR=' + GetDataDir('');
    Lines[6] := 'VDF_OCR_LANGS=' + GetOcrLangs('');
    if Watch <> '' then
      Lines[7] := 'VDF_WATCH_DIR=' + Watch
    else
      Lines[7] := '# VDF_WATCH_DIR=   (dossier surveillé)';
    Lines[8] := '# Comptes : à la première ouverture, l''application demande de créer l''administrateur.';
    SaveStringsToUTF8File(ExpandConstant('{app}\config.env'), Lines, False);
    if Watch <> '' then
      ForceDirectories(Watch);
    if WizardIsTaskSelected('network') and IsAdminInstallMode then
      Exec(ExpandConstant('{sys}\netsh.exe'),
        'advfirewall firewall add rule name="{#WinName}" dir=in action=allow protocol=TCP localport=' + Port,
        '', SW_HIDE, ewWaitUntilTerminated, Code);
    if (not AdminAlreadyThere) and (AdminChoicePage.SelectedValueIndex = 1) then
      CreateAdmin;
  end;
end;
