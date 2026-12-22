param([string]$Destination='D:\robot-blackbox-tools\unseen')
$ErrorActionPreference='Stop'
$ProgressPreference='SilentlyContinue'
New-Item -ItemType Directory -Force -Path $Destination | Out-Null
$files=@()
foreach($entry in @(@{id=21927431;kind='collision'},@{id=21941203;kind='contact'})){
    $record=Invoke-RestMethod "https://zenodo.org/api/records/$($entry.id)" -TimeoutSec 40
    foreach($file in ($record.files | Where-Object {$_.key -match ('^'+$entry.kind+'-batch-0[234]\.tar\.zst$')})){
        $files += [pscustomobject]@{key=$file.key;size=$file.size;checksum=$file.checksum;url="https://zenodo.org/records/$($entry.id)/files/$($file.key)?download=1"}
    }
}
$files | ConvertTo-Json -Depth 4 | Set-Content -Encoding utf8 "$Destination\manifest.json"
foreach($file in $files){
    $path=Join-Path $Destination $file.key
    $md5=$file.checksum -replace '^md5:',''
    if(Test-Path -LiteralPath $path){
        if((Get-FileHash -Algorithm MD5 -LiteralPath $path).Hash.ToLower() -eq $md5){Write-Output "Verified $($file.key)";continue}
        throw "Existing archive checksum differs: $path"
    }
    curl.exe --fail --location --retry 5 --retry-all-errors --connect-timeout 40 --max-time 1800 --continue-at - --silent --show-error -o "$path.partial" $file.url
    if($LASTEXITCODE){throw "Resume failed: $($file.key)"}
    if((Get-FileHash -Algorithm MD5 -LiteralPath "$path.partial").Hash.ToLower() -ne $md5){throw "Checksum mismatch: $($file.key)"}
    Move-Item -LiteralPath "$path.partial" -Destination $path
    Write-Output "Verified $($file.key)"
}
