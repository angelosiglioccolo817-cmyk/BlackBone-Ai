$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$py   = Join-Path $root "venv\Scripts\pythonw.exe"
if (-not (Test-Path $py)) { Write-Host "Prima esegui setup.bat (manca la cartella venv)."; exit 1 }
$w = New-Object -ComObject WScript.Shell
$targets = @(
  (Join-Path ([Environment]::GetFolderPath("Desktop")) "BlackBone Live.lnk"),
  (Join-Path ([Environment]::GetFolderPath("Programs")) "BlackBone Live.lnk")
)
foreach ($t in $targets) {
  $s = $w.CreateShortcut($t)
  $s.TargetPath = $py
  $s.Arguments = "server.py"
  $s.WorkingDirectory = $root
  $s.IconLocation = (Join-Path $root "icon.ico")
  $s.Description = "BlackBone Live - voice changer RVC in tempo reale"
  $s.Save()
}
Write-Host "Collegamento creato sul Desktop e nel menu Start."
