#define MyAppName "BlackBone Video AI"
#define MyAppVersion "4.00"
#define MyAppPublisher "BlackBone"
#define MyAppExeName "BlackBone Video AI.exe"

[Setup]
AppId={{B2F40A0B-0F6A-4D2C-9A2D-3DDB1D0BCA91}
AppName={#MyAppName}
AppVerName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={code:GetInstallDir}
DefaultGroupName={#MyAppName}
DisableWelcomePage=yes
DisableDirPage=yes
DisableProgramGroupPage=yes
DisableReadyPage=yes
OutputDir=..\release
OutputBaseFilename=BlackBoneVideoAI-Installer
Compression=lzma2
SolidCompression=yes
WizardStyle=modern dynamic
WizardSizePercent=120
WizardBackColor=#F3F3F3
WizardBackColorDynamicDark=#111218
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequired=lowest
UninstallDisplayIcon={app}\{#MyAppExeName}
SetupIconFile=..\static\blackbone.ico

[Files]
Source: "..\dist\BlackBone Video AI.exe"; DestDir: "{app}"; Flags: ignoreversion; BeforeInstall: LogApplicationInstallStart; AfterInstall: LogApplicationInstallDone

[Languages]
Name: "italian"; MessagesFile: "compiler:Languages\Italian.isl"

[Icons]
Name: "{group}\BlackBone Video AI"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\BlackBone Video AI"; Filename: "{app}\{#MyAppExeName}"; Check: IsDesktopIconSelected

[Code]
var
  OptionsPage: TWizardPage;
  InstallDirEdit: TNewEdit;
  DesktopIconCheck: TNewCheckBox;
  InstallLogMemo: TNewMemo;
  LastLoggedInstallPercent: Integer;
  InstallDirectory: String;

procedure ExitProcess(exitCode: Cardinal); external 'ExitProcess@kernel32.dll stdcall';

function GetInstallDir(Param: String): String;
begin
  if InstallDirectory = '' then
    InstallDirectory := ExpandConstant('{localappdata}\BlackBone Video AI');
  Result := InstallDirectory;
end;

function IsDesktopIconSelected: Boolean;
begin
  Result := Assigned(DesktopIconCheck) and DesktopIconCheck.Checked;
end;

function PowerShellQuote(Value: String): String;
var
  I: Integer;
begin
  Result := '''';
  for I := 1 to Length(Value) do
  begin
    if Value[I] = '''' then
      Result := Result + ''''''
    else
      Result := Result + Value[I];
  end;
  Result := Result + '''';
end;

procedure AddInstallLog(const MessageText: String);
begin
  if Assigned(InstallLogMemo) then
    InstallLogMemo.Lines.Add(MessageText);
end;

procedure LogApplicationInstallStart;
begin
  AddInstallLog('Copia di BlackBone Video AI in corso...');
end;

procedure LogApplicationInstallDone;
begin
  AddInstallLog('File dell''applicazione copiati.');
end;

procedure BrowseInstallDirectory(Sender: TObject);
var
  SelectedDirectory: String;
begin
  SelectedDirectory := InstallDirEdit.Text;
  if BrowseForFolder(
    'Scegli dove installare BlackBone Video AI',
    SelectedDirectory,
    True) then
    InstallDirEdit.Text := SelectedDirectory;
end;

procedure InitializeWizard;
var
  TitleLabel, DirectoryLabel, NoteLabel: TNewStaticText;
  BrowseButton: TNewButton;
  InstallPanel: TPanel;
begin
  WizardForm.Caption := 'Installazione di BlackBone Video AI';
  OptionsPage := CreateCustomPage(
    wpWelcome,
    'BlackBone Video AI',
    'Generazione video con intelligenza artificiale.');
  OptionsPage.Surface.Color := $00131210;

  InstallPanel := TPanel.Create(OptionsPage);
  InstallPanel.Parent := OptionsPage.Surface;
  InstallPanel.Left := ScaleX(10);
  InstallPanel.Top := ScaleY(12);
  InstallPanel.Width := OptionsPage.SurfaceWidth - ScaleX(20);
  InstallPanel.Height := ScaleY(172);
  InstallPanel.Color := $001B1A20;
  InstallPanel.ParentBackground := False;
  InstallPanel.BevelKind := bkFlat;
  InstallPanel.BevelOuter := bvNone;

  TitleLabel := TNewStaticText.Create(OptionsPage);
  TitleLabel.Parent := InstallPanel;
  TitleLabel.Left := ScaleX(14);
  TitleLabel.Top := ScaleY(14);
  TitleLabel.Width := InstallPanel.Width - ScaleX(28);
  TitleLabel.Height := ScaleY(20);
  TitleLabel.Caption := 'Dove installare';
  TitleLabel.Font.Size := 11;
  TitleLabel.Font.Style := [fsBold];
  TitleLabel.Font.Color := clWhite;

  DirectoryLabel := TNewStaticText.Create(OptionsPage);
  DirectoryLabel.Parent := InstallPanel;
  DirectoryLabel.Left := ScaleX(14);
  DirectoryLabel.Top := TitleLabel.Top + TitleLabel.Height + ScaleY(14);
  DirectoryLabel.Width := InstallPanel.Width - ScaleX(28);
  DirectoryLabel.Height := ScaleY(18);
  DirectoryLabel.Caption := 'Cartella di installazione';
  DirectoryLabel.Font.Color := clWhite;

  BrowseButton := TNewButton.Create(OptionsPage);
  BrowseButton.Parent := InstallPanel;
  BrowseButton.Caption := 'Sfoglia...';
  BrowseButton.Width := ScaleX(90);
  BrowseButton.Height := ScaleY(27);
  BrowseButton.Left := InstallPanel.Width - BrowseButton.Width - ScaleX(14);
  BrowseButton.Top := DirectoryLabel.Top + DirectoryLabel.Height + ScaleY(6);
  BrowseButton.OnClick := @BrowseInstallDirectory;

  InstallDirEdit := TNewEdit.Create(OptionsPage);
  InstallDirEdit.Parent := InstallPanel;
  InstallDirEdit.Left := ScaleX(14);
  InstallDirEdit.Top := BrowseButton.Top;
  InstallDirEdit.Width := BrowseButton.Left - InstallDirEdit.Left - ScaleX(8);
  InstallDirEdit.Height := BrowseButton.Height;

  DesktopIconCheck := TNewCheckBox.Create(OptionsPage);
  DesktopIconCheck.Parent := InstallPanel;
  DesktopIconCheck.Left := ScaleX(14);
  DesktopIconCheck.Top := BrowseButton.Top + BrowseButton.Height + ScaleY(22);
  DesktopIconCheck.Width := InstallPanel.Width - ScaleX(28);
  DesktopIconCheck.Height := ScaleY(20);
  DesktopIconCheck.Caption := 'Crea un collegamento sul Desktop';
  DesktopIconCheck.Checked := True;
  DesktopIconCheck.Font.Color := clWhite;

  InstallDirectory := WizardForm.DirEdit.Text;
  if InstallDirectory = '' then
    InstallDirectory := GetInstallDir('');
  InstallDirEdit.Text := InstallDirectory;

  NoteLabel := TNewStaticText.Create(OptionsPage);
  NoteLabel.Parent := OptionsPage.Surface;
  NoteLabel.Left := InstallPanel.Left + ScaleX(2);
  NoteLabel.Top := InstallPanel.Top + InstallPanel.Height + ScaleY(10);
  NoteLabel.Width := InstallPanel.Width;
  NoteLabel.Height := ScaleY(38);
  NoteLabel.WordWrap := True;
  NoteLabel.Caption := 'Non servono permessi di amministratore.';
  NoteLabel.Font.Color := clSilver;

  InstallLogMemo := TNewMemo.Create(WizardForm);
  InstallLogMemo.Parent := WizardForm.ProgressGauge.Parent;
  InstallLogMemo.Left := WizardForm.ProgressGauge.Left;
  InstallLogMemo.Top := WizardForm.ProgressGauge.Top +
    WizardForm.ProgressGauge.Height + ScaleY(8);
  InstallLogMemo.Width := WizardForm.ProgressGauge.Width;
  InstallLogMemo.Height := InstallLogMemo.Parent.ClientHeight -
    InstallLogMemo.Top - ScaleY(8);
  InstallLogMemo.ScrollBars := ssVertical;
  InstallLogMemo.ReadOnly := True;
  InstallLogMemo.Visible := False;
  InstallLogMemo.Font.Name := 'Consolas';
  LastLoggedInstallPercent := -10;
end;

procedure ExitInstaller(Sender: TObject);
begin
  ExitProcess(0);
end;

procedure CancelButtonClick(CurPageID: Integer; var Cancel, Confirm: Boolean);
begin
  if CurPageID = wpFinished then
  begin
    Cancel := True;
    Confirm := False;
  end;
end;

procedure CurPageChanged(CurPageID: Integer);
begin
  InstallLogMemo.Visible := CurPageID = wpInstalling;
  if CurPageID = OptionsPage.ID then
  begin
    WizardForm.BackButton.Visible := False;
    WizardForm.NextButton.Caption := 'Installa';
    WizardForm.CancelButton.Caption := 'Esci';
  end
  else if CurPageID = wpInstalling then
    WizardForm.CancelButton.Caption := 'Annulla'
  else if CurPageID = wpFinished then
  begin
    WizardForm.NextButton.Caption := 'Avvia';
    WizardForm.CancelButton.Caption := 'Fine';
    WizardForm.CancelButton.Visible := True;
    WizardForm.CancelButton.Enabled := True;
    WizardForm.CancelButton.OnClick := @ExitInstaller;
    WizardForm.BackButton.Visible := False;
  end;
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  case CurStep of
    ssInstall:
      begin
        LastLoggedInstallPercent := -10;
        AddInstallLog('Avvio dell''installazione...');
      end;
    ssPostInstall:
      AddInstallLog('Finalizzazione dell''installazione...');
    ssDone:
      AddInstallLog('Installazione completata.');
  end;
end;

procedure CurInstallProgressChanged(CurProgress, MaxProgress: Integer);
var
  InstallPercent: Integer;
begin
  if (MaxProgress <= 0) or (InstallLogMemo = nil) then
    Exit;
  InstallPercent := (CurProgress * 100) div MaxProgress;
  if InstallPercent >= LastLoggedInstallPercent + 10 then
  begin
    LastLoggedInstallPercent := (InstallPercent div 10) * 10;
    AddInstallLog('Installazione: ' + IntToStr(InstallPercent) + '%');
  end;
end;

function NextButtonClick(CurPageID: Integer): Boolean;
var
  ResultCode: Integer;
begin
  Result := True;
  if CurPageID = OptionsPage.ID then
  begin
    InstallDirectory := Trim(InstallDirEdit.Text);
    if InstallDirectory = '' then
    begin
      MsgBox(
        'Scegli una cartella in cui installare BlackBone Video AI.',
        mbError,
        MB_OK);
      Result := False;
      Exit;
    end;
    WizardForm.DirEdit.Text := InstallDirectory;
  end
  else if CurPageID = wpFinished then
  begin
    if not Exec(
      ExpandConstant('{app}\{#MyAppExeName}'),
      '',
      ExpandConstant('{app}'),
      SW_SHOWNORMAL,
      ewNoWait,
      ResultCode) then
    begin
      MsgBox(
        'Impossibile avviare BlackBone Video AI.' #13#10#13#10 +
        SysErrorMessage(ResultCode),
        mbError,
        MB_OK);
      Result := False;
    end;
  end;
end;

function InitializeSetup(): Boolean;
var
  PowerShellPath, SetupPath, Script, Params: String;
  ResultCode: Integer;
begin
  Result := True;
  if WizardSilent then
  begin
    PowerShellPath := ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe');
    SetupPath := ExpandConstant('{srcexe}');
    Script :=
      'Start-Sleep -Seconds 2; ' +
      '$setupPath = ' + PowerShellQuote(SetupPath) + '; ' +
      '$processes = Get-Process -Name ''BlackBone Video AI'' -ErrorAction SilentlyContinue; ' +
      'foreach ($process in $processes) { $null = $process.CloseMainWindow() }; ' +
      '$deadline = (Get-Date).AddSeconds(30); ' +
      'do { Start-Sleep -Milliseconds 250; ' +
      '$processes = Get-Process -Name ''BlackBone Video AI'' -ErrorAction SilentlyContinue } ' +
      'while ($processes -and (Get-Date) -lt $deadline); ' +
      'if ($processes) { $processes | ForEach-Object { Stop-Process -Id $_.Id -Force } }; ' +
      'Start-Process -FilePath $setupPath';
    Params := '-NoProfile -NonInteractive -WindowStyle Hidden -Command "' + Script + '"';
    if Exec(PowerShellPath, Params, '', SW_HIDE, ewNoWait, ResultCode) then
      Result := False;
  end;
end;
