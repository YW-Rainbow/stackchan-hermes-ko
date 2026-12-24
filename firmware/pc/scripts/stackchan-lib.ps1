# StackChan Windows 도구의 공통 함수. stackchan.ps1이 불러 씁니다. Windows PowerShell 5.1에서 동작합니다.
# 기기에는 0xd000(otadata.bin)과 0x20000(app.bin)만 씁니다. 백업은 읽기만 합니다.

$script:FlashBytes = 16777216
$script:OtadataAt = 0xd000
$script:OtadataSize = 8192
$script:AppAt = 0x20000
$script:AppMax = 0x4f0000
$script:TableAt = 0x8000
$script:TableSize = 0xc00
$script:NamePattern = '^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$'
$script:PackageFiles = @('app.bin', 'otadata.bin', 'partition-table.bin', 'manifest.json')

function Stop-StackChan([string]$message, [string]$kind = 'stop') {
    $e = New-Object System.Exception $message
    $e.Data['StackChan'] = $kind
    throw $e
}

# 아래 다섯 함수는 시험에서 가짜로 바꿉니다.
function Get-StackChanPorts {
    if (-not (Get-Command Get-CimInstance -ErrorAction SilentlyContinue)) { Stop-StackChan 'Windows에서 실행해 주세요. 장치 목록을 읽을 수 없습니다.' }
    # Espressif USB 장치 번호는 VID_303A입니다.
    @(Get-CimInstance Win32_PnPEntity |
        Where-Object { $_.PNPDeviceID -match 'VID_303A' -and $_.Name -match '\((COM\d+)\)' } |
        ForEach-Object { if ($_.Name -match '\((COM\d+)\)') { $Matches[1] } } |
        Sort-Object -Unique)
}
function Read-StackChanAnswer([string]$prompt) { Read-Host $prompt }
function Get-StackChanStamp { Get-Date -Format 'yyyyMMdd-HHmmss' }
function Open-StackChanSerial([string]$port) {
    $p = New-Object System.IO.Ports.SerialPort $port, 115200
    $p.ReadTimeout = 500
    $p.Encoding = New-Object System.Text.UTF8Encoding($false)
    $p.Open()
    $p
}
function Test-StackChanStopKey {
    try { [Console]::KeyAvailable -and [Console]::ReadKey($true).Key -eq 'Q' } catch { $false }
}

function Get-Sha256([string]$path) { (Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash.ToLower() }
function Join-Paths([string]$first) {
    $p = $first
    foreach ($part in $args) { $p = Join-Path $p $part }
    $p
}

function Invoke-StackChanTool([string]$tool, [string[]]$toolArgs) {
    # esptool이 stderr에 쓰는 줄 때문에 멈추지 않도록 이 함수 안에서만 Continue로 둡니다.
    $ErrorActionPreference = 'Continue'
    $global:LASTEXITCODE = 0
    $lines = @(& $tool @toolArgs 2>&1 | ForEach-Object { $s = "$_"; Write-Host $s; $s })
    New-Object PSObject -Property @{ Code = $LASTEXITCODE; Text = ($lines -join "`n") }
}

function Assert-Esptool([string]$tool) {
    if (-not (Test-Path -LiteralPath $tool -PathType Leaf)) {
        Stop-StackChan "esptool을 찾지 못했습니다: $tool`n공식 esptool v5 Windows 판을 받아 esptool 폴더에 esptool.exe를 넣어 주세요."
    }
    $r = Invoke-StackChanTool $tool @('version')
    if ($r.Code -ne 0 -or $r.Text -notmatch '(\d+)\.(\d+)\.(\d+)') { Stop-StackChan 'esptool 버전을 확인하지 못했습니다. 공식 esptool v5인지 확인해 주세요.' }
    if ($Matches[1] -ne '5') { Stop-StackChan "esptool v5가 필요합니다. 지금 파일은 v$($Matches[0])입니다." }
}

function Get-StackChanPort {
    $ports = @(Get-StackChanPorts)
    if ($ports.Count -eq 0) {
        Stop-StackChan ("StackChan을 찾지 못했습니다.`n- 본체 옆면 USB-C에 연결해 주세요. 뒤쪽 받침의 포트는 인식되지 않습니다.`n" +
            "- 그래도 안 되면 옆면 RST 버튼을 약 3초 눌러 내려받기 모드로 바꾼 뒤 다시 실행해 주세요.")
    }
    if ($ports.Count -gt 1) { Stop-StackChan "Espressif 장치가 여러 대 연결되어 있습니다($($ports -join ', ')). StackChan 한 대만 연결한 뒤 다시 실행해 주세요." }
    $ports[0]
}

function Get-MacFromText([string]$text) {
    if ($text -match 'MAC:\s*([0-9A-Fa-f]{2}(?::[0-9A-Fa-f]{2}){5})') { return $Matches[1].ToLower() }
    $null
}

function Get-StackChanDevice([string]$tool, [string]$port) {
    $r = Invoke-StackChanTool $tool @('--chip', 'esp32s3', '-p', $port, 'flash-id')
    if ($r.Code -ne 0) { Stop-StackChan "$port 의 기기를 확인하지 못했습니다. ESP32-S3가 아니거나 연결이 끊겼을 수 있습니다." }
    if ($r.Text -notmatch 'ESP32-S3') { Stop-StackChan 'ESP32-S3 기기가 아닙니다. 쓰지 않고 멈춥니다.' }
    if ($r.Text -notmatch 'Detected flash size:\s*(\d+)MB' -or $Matches[1] -ne '16') { Stop-StackChan '플래시 용량이 16MB인 기기만 다룹니다. 쓰지 않고 멈춥니다.' }
    $mac = Get-MacFromText $r.Text
    if (-not $mac) { Stop-StackChan '기기 MAC 주소를 읽지 못했습니다.' }
    New-Object PSObject -Property @{ Port = $port; Mac = $mac }
}

function Confirm-StackChan([string]$question) {
    Write-Host ''
    $a = Read-StackChanAnswer "$question 계속하려면 y를 입력해 주세요"
    if ("$a".Trim() -notmatch '^(y|yes)$') { Stop-StackChan '취소했습니다. 기기에 아무것도 쓰지 않았습니다.' 'cancel' }
}

function Read-PartitionTable([byte[]]$bytes, [string]$label) {
    $rows = @()
    for ($i = 0; $i + 32 -le $bytes.Length; $i += 32) {
        if ($bytes[$i] -eq 0xAA -and $bytes[$i + 1] -eq 0x50) {
            $rows += New-Object PSObject -Property @{
                Type = $bytes[$i + 2]; SubType = $bytes[$i + 3]
                Offset = [BitConverter]::ToUInt32($bytes, $i + 4); Size = [BitConverter]::ToUInt32($bytes, $i + 8)
                Label = [Text.Encoding]::ASCII.GetString($bytes, $i + 12, 16).TrimEnd([char]0)
                Flags = [BitConverter]::ToUInt32($bytes, $i + 28)
            }
            continue
        }
        if ($bytes[$i] -eq 0xEB -and $bytes[$i + 1] -eq 0xEB) {
            $md5 = [Security.Cryptography.MD5]::Create().ComputeHash($bytes, 0, $i)
            for ($k = 0; $k -lt 16; $k++) { if ($md5[$k] -ne $bytes[$i + 16 + $k]) { Stop-StackChan "$label 파티션 표가 손상되었습니다." } }
            break
        }
        if ($bytes[$i] -eq 0xFF -and $bytes[$i + 1] -eq 0xFF) { break }
        Stop-StackChan "$label 파티션 표를 읽지 못했습니다."
    }
    if ($rows.Count -eq 0) { Stop-StackChan "$label 파티션 표가 비어 있습니다." }
    , $rows
}

function Get-TableText($rows) { ($rows | ForEach-Object { '{0},{1},{2},{3},{4},{5}' -f $_.Label, $_.Type, $_.SubType, $_.Offset, $_.Size, $_.Flags }) -join ';' }

function Read-VersionName([string]$root, [string]$which) {
    $file = Join-Paths $root 'firmware' "$which.txt"
    if (-not (Test-Path -LiteralPath $file -PathType Leaf)) { Stop-StackChan "firmware 폴더에 $which.txt가 없습니다. 올릴 펌웨어를 고를 수 없습니다." }
    $name = (Get-Content -Raw -LiteralPath $file).Trim()
    if ($name -notmatch $script:NamePattern -or $name.Contains('..')) { Stop-StackChan "$which.txt의 펌웨어 이름이 올바르지 않습니다." }
    $name
}

function Test-StackChanPackage([string]$root, [string]$which) {
    $name = Read-VersionName $root $which
    $dir = Join-Paths $root 'firmware' $name
    if (-not (Test-Path -LiteralPath $dir -PathType Container)) { Stop-StackChan "펌웨어 폴더 $name 이 없습니다." }
    $sumFile = Join-Path $dir 'SHA256SUMS.txt'
    if (-not (Test-Path -LiteralPath $sumFile -PathType Leaf)) { Stop-StackChan "$name 폴더에 SHA256SUMS.txt가 없습니다." }
    $sums = @{}
    foreach ($line in Get-Content -LiteralPath $sumFile) {
        $line = $line.TrimEnd()
        if ($line -eq '') { continue }
        if ($line -notmatch '^([0-9a-f]{64}) [ *]([A-Za-z0-9._-]+)$' -or $script:PackageFiles -notcontains $Matches[2] -or $sums.ContainsKey($Matches[2])) {
            Stop-StackChan "$name 폴더의 SHA256SUMS.txt가 손상되었습니다."
        }
        $sums[$Matches[2]] = $Matches[1]
    }
    foreach ($f in $script:PackageFiles) {
        if (-not $sums.ContainsKey($f)) { Stop-StackChan "$name 폴더의 SHA256SUMS.txt에 $f 가 빠졌습니다." }
        $path = Join-Path $dir $f
        if (-not (Test-Path -LiteralPath $path -PathType Leaf)) { Stop-StackChan "$name 폴더에 $f 파일이 없습니다." }
        if ((Get-Sha256 $path) -ne $sums[$f]) { Stop-StackChan "$name 폴더의 $f 파일이 손상되었습니다. 펌웨어 폴더를 다시 준비해 주세요." }
    }
    $m = Get-Content -Raw -Encoding UTF8 -LiteralPath (Join-Path $dir 'manifest.json') | ConvertFrom-Json
    if ($m.format -ne 1 -or $m.name -ne $name -or $m.chip -ne 'esp32s3' -or $m.flashSize -ne '16MB') { Stop-StackChan "$name 폴더의 manifest.json이 이 기기용이 아닙니다." }
    $app = Join-Path $dir 'app.bin'; $ota = Join-Path $dir 'otadata.bin'
    $appLen = (Get-Item -LiteralPath $app).Length
    if ((Get-Item -LiteralPath $ota).Length -ne $script:OtadataSize) { Stop-StackChan 'otadata.bin 크기가 8192바이트가 아닙니다.' }
    if ($appLen -le 0 -or $appLen -gt $script:AppMax) { Stop-StackChan 'app.bin 크기가 앱 영역(0x4f0000)을 넘습니다.' }
    $table = [IO.File]::ReadAllBytes((Join-Path $dir 'partition-table.bin'))
    $rows = Read-PartitionTable $table '펌웨어 묶음의'
    $otaRow = @($rows | Where-Object { $_.Type -eq 1 -and $_.SubType -eq 0 -and $_.Offset -eq $script:OtadataAt -and $_.Size -eq $script:OtadataSize })
    $appRow = @($rows | Where-Object { $_.Type -eq 0 -and $_.Offset -eq $script:AppAt -and $_.Size -ge $appLen })
    if ($otaRow.Count -ne 1 -or $appRow.Count -ne 1) { Stop-StackChan '펌웨어 묶음의 파티션 표가 공식 배치와 다릅니다.' }
    New-Object PSObject -Property @{ Name = $name; Dir = $dir; App = $app; Otadata = $ota; Table = $rows; Sample = [bool]$m.sample }
}

function Find-StackChanBackup([string]$root, [string]$mac) {
    $dir = Join-Path $root 'backup'
    if (-not (Test-Path -LiteralPath $dir)) { return $null }
    foreach ($j in Get-ChildItem -LiteralPath $dir -Filter 'stackchan-*.json' | Sort-Object Name -Descending) {
        try { $m = Get-Content -Raw -LiteralPath $j.FullName | ConvertFrom-Json } catch { continue }
        if ($m.mac -ne $mac) { continue }
        $bin = [IO.Path]::ChangeExtension($j.FullName, '.bin')
        if (-not (Test-Path -LiteralPath $bin -PathType Leaf)) { continue }
        if ((Get-Item -LiteralPath $bin).Length -ne $script:FlashBytes -or $m.size -ne $script:FlashBytes) { continue }
        if ((Get-Sha256 $bin) -eq $m.sha256) { return $bin }
    }
    $null
}

function Invoke-StackChanBackup([string]$root, [string]$tool) {
    Assert-Esptool $tool
    $d = Get-StackChanDevice $tool (Get-StackChanPort)
    Write-Host "포트 $($d.Port), ESP32-S3, 16MB, MAC $($d.Mac)" -ForegroundColor Cyan
    Write-Host '기기 전체 16MiB를 읽어 backup 폴더에 저장합니다. 기기가 다시 시작되고 몇 분 걸립니다.'
    Write-Host '백업에는 저장된 Wi-Fi 비밀번호와 서버 정보가 들어 있으니 다른 사람과 공유하지 마세요.' -ForegroundColor Yellow
    Confirm-StackChan '이 기기를 백업할까요?'
    $dir = Join-Path $root 'backup'
    New-Item -ItemType Directory -Force -Path $dir | Out-Null
    $base = 'stackchan-{0}-{1}' -f $d.Mac.Replace(':', ''), (Get-StackChanStamp)
    $bin = Join-Path $dir "$base.bin"; $json = Join-Path $dir "$base.json"; $part = "$bin.partial"
    if ((Test-Path -LiteralPath $bin) -or (Test-Path -LiteralPath $json)) { Stop-StackChan "같은 이름의 백업이 이미 있습니다: $base.bin. 덮어쓰지 않고 멈춥니다." }
    if (Test-Path -LiteralPath $part) { Remove-Item -LiteralPath $part }
    try {
        $r = Invoke-StackChanTool $tool @('--chip', 'esp32s3', '-p', $d.Port, '-b', '460800', 'read-flash', '0', '0x1000000', $part)
        if ($r.Code -ne 0) { Stop-StackChan '기기를 읽다가 실패했습니다. USB 연결을 확인하고 다시 실행해 주세요.' }
        if ((Get-MacFromText $r.Text) -ne $d.Mac) { Stop-StackChan '읽는 동안 기기가 바뀌었습니다. 백업을 저장하지 않습니다.' }
        if (-not (Test-Path -LiteralPath $part) -or (Get-Item -LiteralPath $part).Length -ne $script:FlashBytes) { Stop-StackChan '읽은 크기가 16MiB가 아닙니다. 백업을 저장하지 않습니다.' }
        $v = Invoke-StackChanTool $tool @('--chip', 'esp32s3', '-p', $d.Port, '-b', '460800', 'verify-flash', '0', $part)
        if ($v.Code -ne 0 -or (Get-MacFromText $v.Text) -ne $d.Mac) { Stop-StackChan '백업 파일이 기기 내용과 다릅니다. 다시 실행해 주세요.' }
        $sha = Get-Sha256 $part
        [IO.File]::Move($part, $bin)
    } finally {
        if (Test-Path -LiteralPath $part) { Remove-Item -LiteralPath $part }
    }
    $meta = New-Object PSObject -Property ([ordered]@{ format = 1; mac = $d.Mac; chip = 'esp32s3'; flashSize = '16MB'; size = $script:FlashBytes; sha256 = $sha })
    [IO.File]::WriteAllText($json, ($meta | ConvertTo-Json), (New-Object System.Text.UTF8Encoding($false)))
    Write-Host ''
    Write-Host "백업을 저장했습니다: backup\$base.bin" -ForegroundColor Green
}

function Invoke-StackChanFlash([string]$root, [string]$tool, [string]$which) {
    $pkg = Test-StackChanPackage $root $which
    Write-Host "올릴 펌웨어: $($pkg.Name) ($which), 파일 확인 완료" -ForegroundColor Cyan
    Assert-Esptool $tool
    $d = Get-StackChanDevice $tool (Get-StackChanPort)
    $backup = Find-StackChanBackup $root $d.Mac
    if (-not $backup) { Stop-StackChan "MAC $($d.Mac) 기기의 온전한 전체 백업이 없습니다. 백업하기.bat을 먼저 실행해 주세요." }
    $tmp = Join-Path (Join-Path $root 'backup') ('table-{0}.partial' -f [Guid]::NewGuid().ToString('N'))
    try {
        $r = Invoke-StackChanTool $tool @('--chip', 'esp32s3', '-p', $d.Port, 'read-flash', '0x8000', '0xc00', $tmp)
        if ($r.Code -ne 0 -or -not (Test-Path -LiteralPath $tmp)) { Stop-StackChan '기기의 파티션 표를 읽지 못했습니다.' }
        if ((Get-MacFromText $r.Text) -ne $d.Mac) { Stop-StackChan '확인하는 동안 기기가 바뀌었습니다. 쓰지 않고 멈춥니다.' }
        $device = Read-PartitionTable ([IO.File]::ReadAllBytes($tmp)) '기기의'
    } finally {
        if (Test-Path -LiteralPath $tmp) { Remove-Item -LiteralPath $tmp }
    }
    if ((Get-TableText $device) -ne (Get-TableText $pkg.Table)) {
        Stop-StackChan '기기의 파티션 표가 이 펌웨어와 다릅니다. 앱만 바꾸면 켜지지 않을 수 있어 멈춥니다. README의 전체 복구 안내를 읽어 주세요.'
    }
    Write-Host ''
    Write-Host "포트 $($d.Port), ESP32-S3, 16MB, MAC $($d.Mac)" -ForegroundColor Cyan
    Write-Host "백업 확인: backup\$(Split-Path -Leaf $backup)"
    Write-Host "쓸 곳: 0xd000 otadata.bin, 0x20000 app.bin ($($pkg.Name))"
    if ($pkg.Sample) { Write-Host '이 펌웨어는 example.invalid 샘플입니다. 올려도 대화가 되지 않습니다.' -ForegroundColor Yellow }
    Confirm-StackChan '이 기기에 펌웨어를 쓸까요?'
    Write-Host '쓰는 중입니다. 끝날 때까지 USB를 빼지 마세요.' -ForegroundColor Cyan
    $w = Invoke-StackChanTool $tool @('--chip', 'esp32s3', '-p', $d.Port, '-b', '460800', 'write-flash', '0xd000', $pkg.Otadata, '0x20000', $pkg.App)
    if ($w.Code -ne 0) {
        Stop-StackChan ('쓰기에 실패했습니다. 옆면 RST 버튼을 약 3초 눌러 내려받기 모드로 바꾼 뒤 다시 실행해 주세요.' +
            "`n계속 실패하면 README의 전체 복구 안내를 따라 backup\$(Split-Path -Leaf $backup)로 되돌릴 수 있습니다.")
    }
    Write-Host ''
    Write-Host "$($pkg.Name) 펌웨어를 썼습니다. 전원을 껐다 켠 뒤 얼굴이 나오는지 확인해 주세요." -ForegroundColor Green
}

function Invoke-StackChanLog([string]$root) {
    $port = Get-StackChanPort
    $dir = Join-Path $root 'logs'
    New-Item -ItemType Directory -Force -Path $dir | Out-Null
    $name = 'stackchan-log-{0}.txt' -f (Get-StackChanStamp)
    $file = Join-Path $dir $name; $part = "$file.partial"
    if ((Test-Path -LiteralPath $file) -or (Test-Path -LiteralPath $part)) { Stop-StackChan "같은 이름의 기록이 이미 있습니다: $name" }
    try { $serial = Open-StackChanSerial $port } catch { Stop-StackChan "$port 를 열지 못했습니다. 다른 프로그램이 이 포트를 쓰고 있으면 닫은 뒤 다시 실행해 주세요." }
    $writer = New-Object System.IO.StreamWriter($part, $false, (New-Object System.Text.UTF8Encoding($false)))
    $count = 0
    Write-Host "기록 받는 중: $port -> logs\$name" -ForegroundColor Cyan
    Write-Host '기기가 다시 시작될 수 있습니다. 시험이 끝나면 Q 키를 눌러 주세요.' -ForegroundColor Cyan
    try {
        while (-not (Test-StackChanStopKey)) {
            try { $line = $serial.ReadLine() }
            catch {
                $inner = $_.Exception; while ($inner.InnerException) { $inner = $inner.InnerException }
                if ($inner -is [TimeoutException]) { continue }
                Write-Host '연결이 끊겼습니다. 받은 데까지 저장합니다.' -ForegroundColor Yellow
                break
            }
            $line = $line -replace '\x1b\[[0-9;]*[A-Za-z]', '' -replace "`r", ''
            Write-Host $line
            $writer.Write($line + "`n"); $writer.Flush()
            $count++
        }
    } finally {
        $writer.Close()
        $serial.Close()
        [IO.File]::Move($part, $file)
    }
    Write-Host ''
    Write-Host "기록을 저장했습니다: logs\$name ($count 줄)" -ForegroundColor Green
    Write-Host '기록에 Wi-Fi 이름, 서버 주소, 대화 내용이 들어 있을 수 있습니다. 공유하기 전에 직접 확인해 주세요.' -ForegroundColor Yellow
}

function Invoke-StackChan([string]$Action, [string]$Root, [string]$Which = 'latest', [string]$Esptool = '') {
    if (-not $Esptool) { $Esptool = Join-Paths $Root 'esptool' 'esptool.exe' }
    switch ($Action) {
        'backup' { Invoke-StackChanBackup $Root $Esptool }
        'flash' { Invoke-StackChanFlash $Root $Esptool $Which }
        'log' { Invoke-StackChanLog $Root }
        default { Stop-StackChan "알 수 없는 작업입니다: $Action" }
    }
}
