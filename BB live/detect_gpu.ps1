# Prints:  <kind>|<graphics card name>
# kind = cu128 (RTX 50) | cu124 (RTX 30/40, A-series) | cu121 (GTX 10/16, RTX 20) | cu118 (GTX 9xx and older) | dml (AMD / Intel) | cpu
$names = @()
try { $names = @(Get-CimInstance Win32_VideoController | ForEach-Object { $_.Name }) } catch {}
function Done($k, $n) { Write-Output "$k|$n"; exit 0 }

$nv = $names | Where-Object { $_ -match 'NVIDIA|GeForce|Quadro|RTX|GTX|Tesla|TITAN' } | Select-Object -First 1
if ($nv) {
  # 1) the most reliable way: the card's compute capability from the NVIDIA driver
  try {
    $c = (& nvidia-smi --query-gpu=compute_cap --format=csv,noheader 2>$null | Select-Object -First 1)
    if ($c -match '^\s*\d+(\.\d+)?\s*$') {
      $cap = [double]::Parse($c.Trim(), [Globalization.CultureInfo]::InvariantCulture)
      if ($cap -ge 10.0) { Done 'cu128' $nv }
      if ($cap -ge 8.0)  { Done 'cu124' $nv }
      if ($cap -ge 6.0)  { Done 'cu121' $nv }
      Done 'cu118' $nv
    }
  } catch {}
  # 2) otherwise from the name
  if ($nv -match 'RTX\s*50\d\d|RTX\s*PRO|Blackwell')                                  { Done 'cu128' $nv }
  if ($nv -match 'RTX\s*[34]0\d\d|RTX\s*A\d|RTX\s*\d000\s*Ada|\b(A100|A10|A30|L4|L40|H100)\b') { Done 'cu124' $nv }
  if ($nv -match 'RTX\s*20\d\d|GTX\s*(16|10)\d\d|TITAN|Quadro|Tesla|MX\d')              { Done 'cu121' $nv }
  if ($nv -match 'GTX\s*[5-9]\d\d')                                                     { Done 'cu118' $nv }
  Done 'cu124' $nv
}
$other = $names | Where-Object { $_ -match 'AMD|Radeon|ATI|Intel.*(Arc|Iris|UHD|HD Graphics)' } | Select-Object -First 1
if ($other) { Done 'dml' $other }
Done 'cpu' ($names -join ', ')
