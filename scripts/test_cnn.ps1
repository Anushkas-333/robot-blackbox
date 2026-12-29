$ErrorActionPreference='Stop'
Push-Location (Split-Path $PSScriptRoot -Parent)
try{
    New-Item -ItemType Directory -Path results -Force | Out-Null
    $env:Path="C:\msys64\ucrt64\bin;$env:Path"
    g++ -std=c++17 -O2 -Wall -Wextra -Werror -static edge/test_cnn.cpp -o results/cnn_parity.exe
    if($LASTEXITCODE){throw "CNN check compilation failed"}
    & .\results\cnn_parity.exe
    if($LASTEXITCODE){throw "CNN preprocessing mismatch"}
}finally{Pop-Location}
