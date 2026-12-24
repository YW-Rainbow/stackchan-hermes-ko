# StackChan Windows 도구 모의시험. 실제 USB 장치와 esptool 없이 가짜 장치와 가짜 도구로 실행합니다.
# 실행: pwsh -NoProfile -File firmware/pc/test.ps1   (Node.js 22 이상 필요)
$ErrorActionPreference = 'Stop'
$Here = $PSScriptRoot
. (Join-Path (Join-Path $Here 'scripts') 'stackchan-lib.ps1')

$script:Pass = 0; $script:Fail = 0
function Ok([string]$name, [bool]$cond, [string]$why = '') {
    if ($cond) { $script:Pass++; Write-Host "ok   $name" }
    else { $script:Fail++; Write-Host "FAIL $name $why" -ForegroundColor Red }
}
function Expect([string]$name, [string]$kind, [scriptblock]$act, [string]$like = '*') {
    try { & $act; Ok $name $false 'no error' }
    catch {
        $k = $_.Exception.Data['StackChan']; $m = $_.Exception.Message
        Ok $name ($k -eq $kind -and $m -like $like) "kind=$k msg=$m"
    }
}

# 가짜 의존 함수: 포트 목록, 사용자 입력, 시각, 시리얼 포트
$script:FakePorts = @('COM9')
$script:Answers = New-Object System.Collections.Queue
$script:Stamp = '20000101-000000'
function Get-StackChanPorts { @($script:FakePorts) }
function Read-StackChanAnswer([string]$prompt) {
    if ($script:Answers.Count -eq 0) { throw "unexpected prompt: $prompt" }
    $script:Answers.Dequeue()
}
function Get-StackChanStamp { $script:Stamp }

$work = Join-Path ([IO.Path]::GetTempPath()) ("stackchan-pc-test-" + [Guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $work | Out-Null
# 시험이 중간에 멈춰도 16MiB 이미지 사본이 남지 않도록 끝에서 항상 지웁니다.
try {
$fake = Join-Path (Join-Path $Here 'test') 'fake-esptool.ps1'
$env:FAKE_ESP_CALLS = Join-Path $work 'calls.txt'

function New-PartTable([object[]]$rows) {
    $ms = New-Object IO.MemoryStream
    foreach ($r in $rows) {
        $e = New-Object byte[] 32
        $e[0] = 0xAA; $e[1] = 0x50; $e[2] = $r[1]; $e[3] = $r[2]
        [BitConverter]::GetBytes([uint32]$r[3]).CopyTo($e, 4)
        [BitConverter]::GetBytes([uint32]$r[4]).CopyTo($e, 8)
        [Text.Encoding]::ASCII.GetBytes($r[0]).CopyTo($e, 12)
        $ms.Write($e, 0, 32)
    }
    $body = $ms.ToArray()
    $md5 = [Security.Cryptography.MD5]::Create().ComputeHash($body)
    $out = New-Object byte[] 3072
    for ($i = 0; $i -lt 3072; $i++) { $out[$i] = 0xFF }
    $body.CopyTo($out, 0)
    $out[$body.Length] = 0xEB; $out[$body.Length + 1] = 0xEB
    $md5.CopyTo($out, $body.Length + 16)
    , $out
}
$official = @(@('nvs', 1, 2, 0x9000, 0x4000), @('otadata', 1, 0, 0xd000, 0x2000), @('phy_init', 1, 1, 0xf000, 0x1000),
    @('ota_0', 0, 0x10, 0x20000, 0x4f0000), @('ota_1', 0, 0x11, 0x510000, 0x4f0000), @('assets', 1, 0x82, 0xA00000, 0x600000))
$table = New-PartTable $official

function New-Build([string]$dir, [int]$seed, [int]$otaSize = 8192, [string]$text = 'http://robot.local/') {
    New-Item -ItemType Directory -Force -Path (Join-Path $dir 'partition_table') | Out-Null
    $app = New-Object byte[] 65536
    (New-Object Random $seed).NextBytes($app); $app[0] = 0xE9
    [Text.Encoding]::ASCII.GetBytes($text).CopyTo($app, 100)
    [IO.File]::WriteAllBytes((Join-Path $dir 'stack-chan.bin'), $app)
    $ota = New-Object byte[] $otaSize
    for ($i = 0; $i -lt $otaSize; $i++) { $ota[$i] = 0xFF }
    [IO.File]::WriteAllBytes((Join-Path $dir 'ota_data_initial.bin'), $ota)
    [IO.File]::WriteAllBytes((Join-Path (Join-Path $dir 'partition_table') 'partition-table.bin'), $table)
    , $app
}
function Pack([string]$build, [string]$out, [string]$name, [string[]]$more = @()) {
    $o = & node (Join-Path $Here 'package.mjs') --build $build --out $out --name $name @more 2>&1
    $script:PackOut = ($o | ForEach-Object { "$_" }) -join "`n"
    $LASTEXITCODE
}

# 1) 패키징 도구
$b1 = Join-Path $work 'build1'; $app1 = New-Build $b1 1
$b2 = Join-Path $work 'build2'; $app2 = New-Build $b2 2
$base = Join-Path $work 'install base'
Ok 'package v1' ((Pack $b1 $base 'v1') -eq 0) $script:PackOut
Ok 'package v2' ((Pack $b2 $base 'v2') -eq 0) $script:PackOut
$fw = Join-Path $base 'firmware'
Ok 'latest is v2' ((Get-Content -Raw (Join-Path $fw 'latest.txt')).Trim() -eq 'v2')
Ok 'previous is v1' ((Get-Content -Raw (Join-Path $fw 'previous.txt')).Trim() -eq 'v1')
Ok 'tool files copied' ((Test-Path -LiteralPath (Join-Path $base '올리기.bat')) -and (Test-Path (Join-Path (Join-Path $base 'scripts') 'stackchan-lib.ps1')))
$sumBefore = Get-Content -Raw (Join-Path (Join-Path $fw 'v1') 'SHA256SUMS.txt')
Ok 'existing name refused' ((Pack $b2 $base 'v1') -ne 0)
Ok 'existing version kept' ((Get-Content -Raw (Join-Path (Join-Path $fw 'v1') 'SHA256SUMS.txt')) -eq $sumBefore)
Ok 'bad name refused' ((Pack $b2 $base '../x') -ne 0)
$bs = Join-Path $work 'build-sample'; New-Build $bs 3 8192 'http://example.invalid:8003/' | Out-Null
Ok 'sample refused' ((Pack $bs $base 'sample') -ne 0)
$bo = Join-Path $work 'build-ota'; New-Build $bo 4 4096 | Out-Null
Ok 'bad otadata refused' ((Pack $bo $base 'badota') -ne 0)
Ok 'refusals left latest' ((Get-Content -Raw (Join-Path $fw 'latest.txt')).Trim() -eq 'v2')
$mf = Get-Content -Raw (Join-Path (Join-Path $fw 'v2') 'manifest.json') | ConvertFrom-Json
Ok 'manifest target' ($mf.chip -eq 'esp32s3' -and $mf.flashSize -eq '16MB' -and $mf.name -eq 'v2')

# 2) 가짜 장치 이미지
$image0 = New-Object byte[] 16777216
(New-Object Random 9).NextBytes($image0)
$table.CopyTo($image0, 0x8000)
$baseImage = Join-Path $work 'device.img'
[IO.File]::WriteAllBytes($baseImage, $image0)

$script:N = 0
function New-Case {
    $script:N++
    $root = Join-Path $work ("case $script:N 한글")
    Copy-Item -Recurse -LiteralPath $base -Destination $root
    $img = Join-Path $root 'device.img'
    Copy-Item -LiteralPath $baseImage -Destination $img
    $env:FAKE_ESP_IMAGE = $img
    foreach ($v in 'FAKE_ESP_MAC', 'FAKE_ESP_CHIP', 'FAKE_ESP_FLASH', 'FAKE_ESP_VERSION', 'FAKE_ESP_FAIL', 'FAKE_ESP_SHORT') { Remove-Item "env:$v" -ErrorAction SilentlyContinue }
    Set-Content -LiteralPath $env:FAKE_ESP_CALLS -Value ''
    $script:FakePorts = @('COM9'); $script:Answers.Clear(); $script:Stamp = '20000101-000000'
    $root
}
function Writes { @(Get-Content -LiteralPath $env:FAKE_ESP_CALLS | Where-Object { $_ -match 'write-flash' }) }
function Run([string]$root, [string]$action, [string]$which = 'latest') {
    Invoke-StackChan -Action $action -Root $root -Which $which -Esptool $fake
}
function Backups([string]$root) { @(Get-ChildItem -LiteralPath (Join-Path $root 'backup') -ErrorAction SilentlyContinue) }

# 3) 백업
$r = New-Case
$script:Answers.Enqueue('y')
Run $r 'backup'
$bk = Join-Path (Join-Path $r 'backup') 'stackchan-020000000001-20000101-000000.bin'
Ok 'backup file 16MiB' ((Test-Path -LiteralPath $bk) -and (Get-Item -LiteralPath $bk).Length -eq 16777216)
$meta = Get-Content -Raw -LiteralPath ($bk -replace '\.bin$', '.json') | ConvertFrom-Json
Ok 'backup meta' ($meta.mac -eq '02:00:00:00:00:01' -and $meta.sha256 -eq (Get-FileHash -LiteralPath $bk -Algorithm SHA256).Hash.ToLower())
Ok 'backup no write' ((Writes).Count -eq 0)
$script:Answers.Enqueue('y')
Expect 'backup no overwrite' 'stop' { Run $r 'backup' } '*이미*'
Ok 'backup kept' ((Get-FileHash -LiteralPath $bk -Algorithm SHA256).Hash.ToLower() -eq $meta.sha256)

$r = New-Case; $script:Answers.Enqueue('n')
Expect 'backup cancel' 'cancel' { Run $r 'backup' }
Ok 'backup cancel no file' ((Backups $r).Count -eq 0)
$r = New-Case; $script:Answers.Enqueue('y'); $env:FAKE_ESP_FAIL = 'read-flash'
Expect 'backup read fail' 'stop' { Run $r 'backup' }
Ok 'backup fail no file' ((Backups $r).Count -eq 0)
$r = New-Case; $script:Answers.Enqueue('y'); $env:FAKE_ESP_SHORT = '1'
Expect 'backup short' 'stop' { Run $r 'backup' } '*16MiB*'
Ok 'backup short no file' ((Backups $r).Count -eq 0)

# 4) 포트와 기기 확인
$r = New-Case; $script:FakePorts = @()
Expect 'no port' 'stop' { Run $r 'flash' } '*찾지 못*'
$r = New-Case; $script:FakePorts = @('COM3', 'COM9')
Expect 'many ports' 'stop' { Run $r 'flash' } '*여러*'
Ok 'many ports no tool call' (@(Get-Content -LiteralPath $env:FAKE_ESP_CALLS | Where-Object { $_ -match 'COM' }).Count -eq 0)
$r = New-Case; $env:FAKE_ESP_CHIP = 'ESP32'
Expect 'wrong chip' 'stop' { Run $r 'backup' }
$r = New-Case; $env:FAKE_ESP_FLASH = '8MB'
Expect 'wrong flash size' 'stop' { Run $r 'backup' } '*16MB*'
$r = New-Case; $env:FAKE_ESP_VERSION = '4.8.1'
Expect 'esptool v4 refused' 'stop' { Run $r 'backup' } '*v5*'
$r = New-Case
Expect 'esptool missing' 'stop' { Invoke-StackChan -Action backup -Root $r -Esptool (Join-Path $r 'none.exe') } '*esptool*'

# 5) 올리기
function With-Backup([string]$root) { $script:Answers.Enqueue('y'); Run $root 'backup'; Set-Content -LiteralPath $env:FAKE_ESP_CALLS -Value ''; $script:Stamp = '20000101-000001' }
function Slice([string]$img, [int]$at, [int]$len) { $a = [IO.File]::ReadAllBytes($img); , ($a[$at..($at + $len - 1)]) }
function Same($a, $b) { $a.Length -eq $b.Length -and -not (Compare-Object $a $b -SyncWindow 0) }

$r = New-Case
Expect 'flash needs backup' 'stop' { Run $r 'flash' } '*백업*'
Ok 'no backup no write' ((Writes).Count -eq 0)

$r = New-Case; With-Backup $r; $script:Answers.Enqueue('y')
Run $r 'flash'
$w = @(Writes)
Ok 'flash one write' ($w.Count -eq 1)
Ok 'flash only two regions' ($w.Count -eq 1 -and $w[0] -match ' write-flash 0xd000 \S.*otadata\.bin 0x20000 \S.*app\.bin$' -and ($w[0] -split ' 0x').Count -eq 3) ($w -join '|')
Ok 'flash wrote app v2' (Same (Slice $env:FAKE_ESP_IMAGE 0x20000 65536) $app2)
Ok 'flash otadata blank' (@(Slice $env:FAKE_ESP_IMAGE 0xd000 8192 | Where-Object { $_ -ne 0xFF }).Count -eq 0)
Ok 'flash kept others' (Same (Slice $env:FAKE_ESP_IMAGE 0x9000 0x4000) $image0[0x9000..0xCFFF])

$r = New-Case; With-Backup $r; $script:Answers.Enqueue('y')
Run $r 'flash' 'previous'
Ok 'rollback wrote v1' (Same (Slice $env:FAKE_ESP_IMAGE 0x20000 65536) $app1)

$r = New-Case; With-Backup $r; $script:Answers.Enqueue('n')
Expect 'flash cancel' 'cancel' { Run $r 'flash' }
Ok 'flash cancel no write' ((Writes).Count -eq 0)

$r = New-Case; With-Backup $r; $script:Answers.Enqueue('y'); $env:FAKE_ESP_FAIL = 'write-flash'
Expect 'flash write fail' 'stop' { Run $r 'flash' } '*실패*'

$r = New-Case; With-Backup $r; $env:FAKE_ESP_MAC = '02:00:00:00:00:02'
Expect 'backup of other device' 'stop' { Run $r 'flash' } '*백업*'
Ok 'other device no write' ((Writes).Count -eq 0)

$r = New-Case; With-Backup $r
$bad = New-PartTable @(@('nvs', 1, 2, 0x9000, 0x6000), @('otadata', 1, 0, 0xf000, 0x2000), @('ota_0', 0, 0x10, 0x20000, 0x300000))
$img = [IO.File]::ReadAllBytes($env:FAKE_ESP_IMAGE); $bad.CopyTo($img, 0x8000); [IO.File]::WriteAllBytes($env:FAKE_ESP_IMAGE, $img)
Expect 'partition mismatch' 'stop' { Run $r 'flash' } '*파티션*'
Ok 'partition mismatch no write' ((Writes).Count -eq 0)

$r = New-Case; With-Backup $r
$bkf = Get-ChildItem -LiteralPath (Join-Path $r 'backup') -Filter '*.bin' | Select-Object -First 1
$fs = [IO.File]::OpenWrite($bkf.FullName); $fs.WriteByte(0x00); $fs.Close()
Expect 'damaged backup' 'stop' { Run $r 'flash' } '*백업*'

# 6) 펌웨어 묶음 손상
function FwDir([string]$root, [string]$name) { Join-Path (Join-Path $root 'firmware') $name }
$r = New-Case
$f = Join-Path (FwDir -root $r -name 'v2') 'app.bin'; $bytes = [IO.File]::ReadAllBytes($f); $bytes[10] = $bytes[10] -bxor 1; [IO.File]::WriteAllBytes($f, $bytes)
Expect 'damaged app' 'stop' { Run $r 'flash' } '*app.bin*'
Ok 'damaged app no tool call' (@(Get-Content -LiteralPath $env:FAKE_ESP_CALLS | Where-Object { $_ -match 'COM' }).Count -eq 0)
$r = New-Case; Remove-Item -LiteralPath (Join-Path (FwDir -root $r -name 'v2') 'otadata.bin')
Expect 'missing file' 'stop' { Run $r 'flash' } '*otadata.bin*'
$r = New-Case; Add-Content -LiteralPath (Join-Path (FwDir -root $r -name 'v2') 'SHA256SUMS.txt') -Value 'not a hash line'
Expect 'broken sums' 'stop' { Run $r 'flash' } '*SHA256SUMS*'
$r = New-Case; Add-Content -LiteralPath (Join-Path (FwDir -root $r -name 'v2') 'SHA256SUMS.txt') -Value ('0' * 64 + '  ../escape.bin')
Expect 'escape in sums' 'stop' { Run $r 'flash' } '*SHA256SUMS*'
$r = New-Case; Set-Content -LiteralPath (Join-Path (FwDir -root $r -name '') 'latest.txt') -Value '..\v1'
Expect 'escape in latest' 'stop' { Run $r 'flash' } '*latest*'
$r = New-Case; Remove-Item -LiteralPath (Join-Path (FwDir -root $r -name '') 'previous.txt')
Expect 'no previous' 'stop' { Run $r 'flash' 'previous' } '*previous*'
$r = New-Case; $p = Join-Path (FwDir -root $r -name 'v2') 'manifest.json'
(Get-Content -Raw $p) -replace 'esp32s3', 'esp32' | Set-Content -LiteralPath $p -NoNewline
Expect 'manifest changed' 'stop' { Run $r 'flash' } '*manifest.json*'

# 7) 기록받기
$r = New-Case
$script:Lines = New-Object System.Collections.Queue
foreach ($l in @("boot`r", ([string][char]27 + '[0;32mI (10) app: 안녕' + [string][char]27 + '[0m'), 'done')) { $script:Lines.Enqueue($l) }
function Open-StackChanSerial([string]$port) {
    $o = New-Object PSObject
    $o | Add-Member ScriptMethod ReadLine { if ($script:Lines.Count -eq 0) { throw (New-Object TimeoutException) }; $script:Lines.Dequeue() }
    $o | Add-Member ScriptMethod Close { }
    $o
}
function Test-StackChanStopKey { $script:Lines.Count -eq 0 }
Run $r 'log'
$logs = @(Get-ChildItem -LiteralPath (Join-Path $r 'logs') -Filter '*.txt')
Ok 'log saved' ($logs.Count -eq 1)
if ($logs.Count -eq 1) { Ok 'log cleaned' ((Get-Content -Raw -Encoding UTF8 -LiteralPath $logs[0].FullName) -eq "boot`nI (10) app: 안녕`ndone`n") }
$r = New-Case; $script:FakePorts = @('COM3', 'COM9')
Expect 'log many ports' 'stop' { Run $r 'log' } '*여러*'

# 8) 파일 형식
foreach ($bat in Get-ChildItem -LiteralPath $Here -Filter '*.bat') {
    $b = [IO.File]::ReadAllBytes($bat.FullName)
    $ascii = @($b | Where-Object { $_ -gt 127 }).Count -eq 0
    $text = [Text.Encoding]::ASCII.GetString($b)
    $crlf = ($text -split "`n").Count -eq ($text -split "`r`n").Count
    Ok "bat ascii crlf $($bat.Name)" ($ascii -and $crlf -and $text.EndsWith("`r`n"))
}
Ok 'bat count' (@(Get-ChildItem -LiteralPath $Here -Filter '*.bat').Count -eq 4)
foreach ($ps in Get-ChildItem -LiteralPath $Here -Recurse -Filter '*.ps1') {
    $b = [IO.File]::ReadAllBytes($ps.FullName)
    Ok "ps1 utf8 bom $($ps.Name)" ($b[0] -eq 0xEF -and $b[1] -eq 0xBB -and $b[2] -eq 0xBF)
}

# 9) 진입 스크립트의 종료 코드 (Windows 장치 조회가 없는 곳에서는 멈춰야 함)
$entry = Join-Path (Join-Path $Here 'scripts') 'stackchan.ps1'
$pw = (Get-Process -Id $PID).Path
& $pw -NoProfile -File $entry -Action backup -Root (New-Case) *> $null
Ok 'entry exits 1 on stop' ($LASTEXITCODE -eq 1)

} finally {
    Remove-Item -Recurse -Force -LiteralPath $work
}
Write-Host ""
Write-Host "pass $script:Pass, fail $script:Fail"
if ($script:Fail -gt 0) { exit 1 }
exit 0
