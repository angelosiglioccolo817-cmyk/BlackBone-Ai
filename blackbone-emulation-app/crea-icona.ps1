$root = $PSScriptRoot
$desk = [Environment]::GetFolderPath('Desktop')
$s = (New-Object -ComObject WScript.Shell).CreateShortcut("$desk\BlackBone Emulation.lnk")
$s.TargetPath = "$root\node_modules\electron\dist\electron.exe"
$s.Arguments = "`"$root`""
$s.WorkingDirectory = $root
$s.IconLocation = "$root\build\icon.ico"
$s.Description = "BlackBone Emulation"
$s.Save()
