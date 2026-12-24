# Create a bench-only image. Do not install this as regular recorder firmware.
# It restarts during the second payload write after boot. Production sources
# are left intact. Always restore the normal application after the test.
param([string]$Tools='D:\robot-blackbox-tools')
$ErrorActionPreference='Stop'
$root=Split-Path $PSScriptRoot -Parent
$env:PLATFORMIO_CORE_DIR="$Tools\pio"
$env:PLATFORMIO_BUILD_DIR="$Tools\build"
$env:IDF_COMPONENT_CACHE_PATH="$Tools\components"
$env:TEMP=$env:TMP="$Tools\tmp"
$env:Path="$Tools\venv\Scripts;$env:Path"
$stage="$Tools\stage\firmware"
$out="$root\results\board\interruption"
New-Item -ItemType Directory -Force -Path $out | Out-Null
$file="$stage\main\main.cpp"
$original=[IO.File]::ReadAllBytes($file)
if ((Get-FileHash $file).Hash -ne (Get-FileHash "$root\firmware\main\main.cpp").Hash) {throw "Run normal build first"}
$source=[IO.File]::ReadAllText($file)
$old='bool write(size_t p,const void* data,size_t n)override{return partition&&esp_partition_write(partition,p,data,n)==ESP_OK;}'
if(!$source.Contains($old)){throw "Unsupported storage wrapper"}
$replacement=@'
bool write(size_t p,const void* data,size_t n)override{
        static unsigned payloads=0;
        if(partition && p%Journal::SlotBytes==Journal::PayloadOffset &&
           n==sizeof(Clip) && ++payloads==2){
            // Leave half a waveform on real flash, with no commit marker.
            if(esp_partition_write(partition,p,data,n/2)!=ESP_OK)return false;
            uart_wait_tx_done(Port,pdMS_TO_TICKS(200));
            const char text[]="RBX_TEST_HALF_PAYLOAD_WRITTEN\n";
            uart_write_bytes(Port,text,sizeof(text)-1);
            uart_wait_tx_done(Port,pdMS_TO_TICKS(200));
            esp_restart();
        }
        return partition&&esp_partition_write(partition,p,data,n)==ESP_OK;
    }
'@
Push-Location $stage
try{
    [IO.File]::WriteAllText($file,$source.Replace($old,$replacement))
    & "$Tools\venv\Scripts\pio.exe" run -j 4
    if($LASTEXITCODE){throw 'Bench build failed'}
    if((Get-FileHash "$Tools\build\esp32s3\partitions.bin").Hash -ne (Get-FileHash "$root\results\firmware-n16r8\partitions.bin").Hash){throw 'Partition mismatch'}
    Copy-Item -LiteralPath "$Tools\build\esp32s3\firmware.bin" -Destination "$out\bench-only.bin" -Force
    Get-FileHash "$out\bench-only.bin"
} finally {
    [IO.File]::WriteAllBytes($file,$original)
    Pop-Location
}
