$ErrorActionPreference='Stop'
Push-Location (Split-Path $PSScriptRoot -Parent)
try{
    $out='results/firmware-n16r8'
    $config=Get-Content -Raw "$out/sdkconfig.txt"
    foreach($expected in @('CONFIG_ESPTOOLPY_FLASHSIZE="16MB"','CONFIG_SPIRAM_MODE_OCT=y','CONFIG_SPIRAM=y','CONFIG_ESP_DEFAULT_CPU_FREQ_MHZ=240','CONFIG_UART_ISR_IN_IRAM=y')){
        if(!$config.Contains($expected)){throw "Missing build setting $expected"}
    }
    & 'D:\robot-blackbox-tools\venv\Scripts\python.exe' 'D:\robot-blackbox-tools\pio\packages\tool-esptoolpy\esptool.py' --chip esp32s3 image_info "$out/firmware.bin"
    if($LASTEXITCODE){throw "ESP image verification failed"}
    Get-FileHash -Algorithm SHA256 "$out/firmware.bin"
}finally{Pop-Location}
