param([string]$Port, [string]$Tools='D:\robot-blackbox-tools')
$ErrorActionPreference='Stop'
$root=Split-Path $PSScriptRoot -Parent
$env:PLATFORMIO_CORE_DIR="$Tools\pio"
$env:PLATFORMIO_BUILD_DIR="$Tools\build"
$env:IDF_COMPONENT_CACHE_PATH="$Tools\components"
$env:UV_CACHE_DIR="$Tools\uv"
$env:PIP_CACHE_DIR="$Tools\pip"
$env:TEMP=$env:TMP="$Tools\tmp"
$env:Path="$Tools\venv\Scripts;$env:Path"
$stage="$Tools\stage"
New-Item -Type Directory -Path $stage,"$Tools\tmp" -Force | Out-Null
if (!(Test-Path "$Tools\venv\Scripts\pio.exe")) {
    uv venv --python 3.12 "$Tools\venv"
    if ($LASTEXITCODE) { throw "venv creation failed" }
    uv pip install --python "$Tools\venv\Scripts\python.exe" platformio==6.2.0 pyserial
    if ($LASTEXITCODE) { throw "PlatformIO installation failed" }
}
# Stage on D: to keep the IDF build and its large generated files off C:.
foreach ($name in 'firmware','firmware_assets','feature_extractor.cpp','recorder_core.hpp','edge') {
    if(Test-Path "$root\$name"){Copy-Item -LiteralPath "$root\$name" -Destination $stage -Force -Recurse}
}
# Regenerate the staged configuration if the source defaults change.
$hash=(Get-FileHash "$root\firmware\sdkconfig.defaults" -Algorithm SHA256).Hash
$hashFile="$stage\firmware\.defaults.hash"
$old=if(Test-Path $hashFile){(Get-Content -Raw -LiteralPath $hashFile).Trim()}else{''}
if($old -ne $hash){
    $config="$stage\firmware\sdkconfig.esp32s3"
    if(Test-Path -LiteralPath $config){
       Move-Item -LiteralPath $config -Destination "$config.backup-$(Get-Date -Format yyyyMMdd-HHmmss)"
    }
    Set-Content -LiteralPath $hashFile -Value $hash
}
Push-Location "$stage\firmware"
try {
    $opts=@('run','-j','4')
    if($Port){$opts+=@('--target','upload','--upload-port',$Port)}
    & "$Tools\venv\Scripts\pio.exe" @opts
    if ($LASTEXITCODE) {throw "ESP32-S3 build failed"}
    $out="$root\results\firmware-n16r8"
    New-Item -ItemType Directory -Path $out -Force | Out-Null
    foreach($file in 'firmware.bin','bootloader.bin','partitions.bin','firmware.elf'){
        Copy-Item -LiteralPath "$Tools\build\esp32s3\$file" -Destination $out -Force
    }
    Copy-Item -LiteralPath "$stage\firmware\sdkconfig.esp32s3" -Destination "$out\sdkconfig.txt" -Force
    Copy-Item -LiteralPath "$stage\firmware\dependencies.lock" -Destination "$out\dependencies.lock" -Force
    Copy-Item -LiteralPath "$out\firmware.bin" -Destination "$root\results\firmware.bin" -Force
    $receipt=[ordered]@{
     target='ESP32-S3 N16R8';flash_bytes=16777216;psram_bytes=8388608
     app_image_bytes=(Get-Item "$out/firmware.bin").Length
     sha256=(Get-FileHash "$out/firmware.bin").Hash
     bootloader_sha256=(Get-FileHash "$out/bootloader.bin").Hash
     partition_sha256=(Get-FileHash "$out/partitions.bin").Hash
     uart_isr_iram=[bool](Select-String -Quiet -Path "$out/sdkconfig.txt" -Pattern '^CONFIG_UART_ISR_IN_IRAM=y')
    }
    $receipt | ConvertTo-Json | Set-Content "$out/build_receipt.json" -Encoding utf8
    Get-FileHash "$out\firmware.bin" -Algorithm SHA256
} finally { Pop-Location }
