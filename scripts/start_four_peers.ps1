<#
  Opens four PowerShell windows, one peer in each (single-laptop mode).

  Usage (from the project folder):
      powershell -ExecutionPolicy Bypass -File scripts\start_four_peers.ps1
      powershell -ExecutionPolicy Bypass -File scripts\start_four_peers.ps1 -Demo        # slow uploads for the kill demo
      powershell -ExecutionPolicy Bypass -File scripts\start_four_peers.ps1 -Count 5     # five peers A..E

  Peer A starts first; B, C, D use A only as a bootstrap introduction.
#>
param(
    [switch]$Demo,
    [int]$BasePort = 5000,
    [int]$Count = 4
)

$root = Split-Path -Parent $PSScriptRoot
$names = "A","B","C","D","E","F","G","H"
$activate = Join-Path $root ".venv\Scripts\Activate.ps1"

for ($i = 0; $i -lt $Count; $i++) {
    $name = $names[$i]
    $port = $BasePort + $i
    $peerArgs = "main.py --name $name --port $port --ip 127.0.0.1"
    if ($i -gt 0) { $peerArgs += " --bootstrap 127.0.0.1:$BasePort" }
    if ($Demo)    { $peerArgs += " --demo" }
    $command = "Set-Location '$root'; `$host.UI.RawUI.WindowTitle = 'Peer $name (UDP $port)'; "
    if (Test-Path $activate) { $command += ". '$activate'; " }
    $command += "python $peerArgs"
    Start-Process powershell -ArgumentList "-NoExit", "-Command", $command
    Start-Sleep -Milliseconds 800
}
Write-Host "Started $Count peers on UDP ports $BasePort..$($BasePort + $Count - 1)."
Write-Host "In each window type:  /shareall   (shares runtime\<name>\shared\*)"
