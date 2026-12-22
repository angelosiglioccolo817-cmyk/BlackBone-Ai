$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$py   = Join-Path $root "venv\Scripts\pythonw.exe"
if (-not (Test-Path $py)) { Write-Host "Run setup.bat first (the venv folder is missing)."; exit 1 }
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
  $s.Description = "BlackBone Live - real-time RVC voice changer"
  $s.Save()
}
Write-Host "Shortcut created on the Desktop and in the Start menu."
