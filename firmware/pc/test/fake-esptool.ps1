# 시험용 가짜 esptool. 실제 장치 대신 16MiB 이미지 파일을 읽고 씁니다.
# 환경 변수: FAKE_ESP_IMAGE(이미지 경로), FAKE_ESP_MAC, FAKE_ESP_CHIP, FAKE_ESP_FLASH,
# FAKE_ESP_VERSION, FAKE_ESP_FAIL(실패시킬 명령), FAKE_ESP_SHORT(읽기를 1바이트 덜 함),
# FAKE_ESP_CALLS(호출 기록 파일)
$ErrorActionPreference = 'Stop'
$list = @($args | ForEach-Object { "$_" })
if ($env:FAKE_ESP_CALLS) { Add-Content -LiteralPath $env:FAKE_ESP_CALLS -Value ($list -join ' ') }

$ver = if ($env:FAKE_ESP_VERSION) { $env:FAKE_ESP_VERSION } else { '5.1.0' }
$chip = if ($env:FAKE_ESP_CHIP) { $env:FAKE_ESP_CHIP } else { 'ESP32-S3' }
$flash = if ($env:FAKE_ESP_FLASH) { $env:FAKE_ESP_FLASH } else { '16MB' }
$mac = if ($env:FAKE_ESP_MAC) { $env:FAKE_ESP_MAC } else { '02:00:00:00:00:01' }

# 앞쪽 공통 옵션 건너뛰기
$i = 0
while ($i -lt $list.Count -and $list[$i].StartsWith('-')) { $i += 2 }
$cmd = if ($i -lt $list.Count) { $list[$i] } else { '' }
$rest = @(if ($i + 1 -lt $list.Count) { $list[($i + 1)..($list.Count - 1)] })

if ($cmd -eq 'version') { Write-Output "esptool v$ver"; Write-Output $ver; exit 0 }

Write-Output "esptool v$ver"
Write-Output "Connected to $chip on COM9:"
Write-Output "Chip type:          $chip (QFN56) (revision v0.2)"
Write-Output "MAC:                $mac"
if ($env:FAKE_ESP_FAIL -eq $cmd) { Write-Output "A fatal error occurred: fake failure"; exit 2 }
if ($chip -ne 'ESP32-S3') { Write-Output "A fatal error occurred: This chip is $chip, not ESP32-S3. Wrong chip argument?"; exit 2 }

function Num([string]$s) { [Convert]::ToInt64($s.Replace('0x', ''), $(if ($s.StartsWith('0x')) { 16 } else { 10 })) }
$img = $env:FAKE_ESP_IMAGE

switch ($cmd) {
    'flash-id' { Write-Output "Detected flash size: $flash"; exit 0 }
    'read-flash' {
        $addr = Num $rest[0]; $size = Num $rest[1]
        if ($env:FAKE_ESP_SHORT) { $size -= 1 }
        $all = [IO.File]::ReadAllBytes($img)
        $buf = New-Object byte[] $size
        [Array]::Copy($all, $addr, $buf, 0, $size)
        [IO.File]::WriteAllBytes($rest[2], $buf)
        Write-Output "Read $size bytes from $($rest[0])"
        exit 0
    }
    'write-flash' {
        $all = [IO.File]::ReadAllBytes($img)
        for ($k = 0; $k -lt $rest.Count; $k += 2) {
            $b = [IO.File]::ReadAllBytes($rest[$k + 1])
            [Array]::Copy($b, 0, $all, (Num $rest[$k]), $b.Length)
        }
        [IO.File]::WriteAllBytes($img, $all)
        Write-Output "Hash of data verified."
        exit 0
    }
    'verify-flash' {
        $all = [IO.File]::ReadAllBytes($img)
        for ($k = 0; $k -lt $rest.Count; $k += 2) {
            $b = [IO.File]::ReadAllBytes($rest[$k + 1]); $a = Num $rest[$k]
            for ($j = 0; $j -lt $b.Length; $j++) { if ($all[$a + $j] -ne $b[$j]) { Write-Output "Verification failed"; exit 2 } }
        }
        Write-Output "Verification successful (digest matched)."
        exit 0
    }
    default { Write-Output "unknown command $cmd"; exit 2 }
}
