$ErrorActionPreference='Stop'
Push-Location (Split-Path $PSScriptRoot -Parent)
try {
    $env:Path="C:\msys64\ucrt64\bin;$env:Path"
    g++ -std=c++17 -Wall -Wextra -Werror -O2 -static edge/test_core.cpp -o results/edge_test.exe
    if($LASTEXITCODE){throw "C++ compilation failed"}
    & .\results\edge_test.exe
    if($LASTEXITCODE){throw "C++ validation failed"}
    g++ -std=c++17 -Wall -Wextra -Werror -O2 -static edge/test_wire_fixture.cpp -o results/wire_test.exe
    if($LASTEXITCODE){throw "Wire fixture compilation failed"}
    & .\results\wire_test.exe | Set-Content -Encoding ascii results/wire_fixture.hex
    if($LASTEXITCODE){throw "Wire fixture failed"}
    & .\.venv\Scripts\python.exe -B test_transport.py
    if($LASTEXITCODE){throw "Python transport validation failed"}
    & .\.venv\Scripts\python.exe -B test_mqtt.py
    if($LASTEXITCODE){throw "MQTT chunk validation failed"}
    & .\.venv\Scripts\python.exe -B -m unittest -v test_board_replay
    if($LASTEXITCODE){throw "Replay checker validation failed"}
} finally { Pop-Location }
