<#
  Visible live run: opens four peer windows that share files, chat and download
  automatically (scripts\live\<name>.txt). You can type your own commands too.

      powershell -ExecutionPolicy Bypass -File scripts\start_live_demo.ps1
#>
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
python scripts\generate_test_files.py | Out-Null
$names = "A","B","C","D"
for ($i = 0; $i -lt 4; $i++) {
    $n = $names[$i]; $port = 5000 + $i
    $a = "main.py --name $n --port $port --ip 127.0.0.1 --script scripts\live\$n.txt"
    if ($i -gt 0) { $a += " --bootstrap 127.0.0.1:5000" }
    Start-Process powershell -ArgumentList "-NoExit", "-Command", "Set-Location '$root'; `$host.UI.RawUI.WindowTitle = 'Peer $n'; python $a"
    Start-Sleep -Milliseconds 800
}
