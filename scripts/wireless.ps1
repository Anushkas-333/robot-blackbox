param([string]$Port='COM8',[string]$InterfaceAlias='Wi-Fi')
$ErrorActionPreference='Stop'
Push-Location (Split-Path $PSScriptRoot -Parent)
try {
    $python='D:\robot-blackbox-tools\venv\Scripts\python.exe'
    $ip=(Get-NetIPAddress -InterfaceAlias $InterfaceAlias -AddressFamily IPv4 | Where-Object {$_.AddressState -eq 'Preferred'} | Select-Object -First 1).IPAddress
    if(!$ip){throw 'Connect this laptop to your private 2.4 GHz hotspot first'}
    & $python -B wireless_check.py --port $Port --host $ip
    if($LASTEXITCODE){throw 'Wireless test did not finish. See the message above.'}
    & $python -B viewer.py
    if($LASTEXITCODE){throw 'Dashboard regeneration failed'}
} finally {Pop-Location}
