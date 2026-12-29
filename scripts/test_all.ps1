$ErrorActionPreference='Stop'
Push-Location (Split-Path $PSScriptRoot -Parent)
try {
    & .\scripts\test_host.ps1
    & .\scripts\test_cnn.ps1
    & .\.venv\Scripts\python.exe -B test_board_client.py
    if($LASTEXITCODE){throw "Fixture protocol simulation failed"}
    uv run --no-project --python 3.12 --with-requirements requirements-inference.txt python model_regression.py
    if($LASTEXITCODE){throw "Model regression failed"}
    & .\.venv\Scripts\python.exe -B freeze_baseline.py
    if($LASTEXITCODE){throw "Baseline checksum failed"}
    & .\.venv\Scripts\python.exe -B viewer.py --demo
    if($LASTEXITCODE){throw "Dashboard generation failed"}
    if(Test-Path 'D:\robot-blackbox-tools\venv\Scripts\python.exe'){
        & 'D:\robot-blackbox-tools\venv\Scripts\python.exe' -B test_mqtt_loopback.py
        if($LASTEXITCODE){throw "MQTT loopback failed"}
        & 'D:\robot-blackbox-tools\venv\Scripts\python.exe' -B test_mqtt_restart.py
        if($LASTEXITCODE){throw "MQTT interruption test failed"}
    }
}finally{Pop-Location}

