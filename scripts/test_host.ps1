param([string]$Python)
$ErrorActionPreference='Stop'
Push-Location (Split-Path $PSScriptRoot -Parent)
try {
    New-Item -ItemType Directory -Path results -Force | Out-Null
    if (-not $Python) {
        $Python = if (Test-Path .\.venv\Scripts\python.exe) { '.\.venv\Scripts\python.exe' } else { 'python' }
    }
    $env:Path="C:\msys64\ucrt64\bin;$env:Path"
    g++ -std=c++17 -Wall -Wextra -Werror -O2 -static edge/test_core.cpp -o results/edge_test.exe
    if($LASTEXITCODE){throw "C++ compilation failed"}
    & .\results\edge_test.exe
    if($LASTEXITCODE){throw "C++ validation failed"}
    g++ -std=c++17 -Wall -Wextra -Werror -O2 -static edge/test_wire_fixture.cpp -o results/wire_test.exe
    if($LASTEXITCODE){throw "Wire fixture compilation failed"}
    & .\results\wire_test.exe | Set-Content -Encoding ascii results/wire_fixture.hex
    if($LASTEXITCODE){throw "Wire fixture failed"}
    & $Python -B test_transport.py
    if($LASTEXITCODE){throw "Python transport validation failed"}
    & $Python -B test_mqtt.py
    if($LASTEXITCODE){throw "MQTT chunk validation failed"}
    & $Python -B -m unittest -v test_board_replay
    if($LASTEXITCODE){throw "Replay checker validation failed"}
} finally { Pop-Location }
