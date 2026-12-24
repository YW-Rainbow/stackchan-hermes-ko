# StackChan Windows 도구 진입점. 백업하기.bat, 올리기.bat, 되돌리기.bat, 기록받기.bat이 부릅니다.
# 종료 코드: 0 완료, 1 멈춤(오류), 2 사용자가 취소
param(
    [ValidateSet('backup', 'flash', 'log')][string]$Action = 'flash',
    [ValidateSet('latest', 'previous')][string]$Which = 'latest',
    [string]$Root = ''
)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'stackchan-lib.ps1')
if (-not $Root) { $Root = Split-Path -Parent $PSScriptRoot }

try {
    Invoke-StackChan -Action $Action -Root $Root -Which $Which
    exit 0
} catch {
    $kind = $_.Exception.Data['StackChan']
    Write-Host ''
    if ($kind -eq 'cancel') {
        Write-Host $_.Exception.Message -ForegroundColor Yellow
        exit 2
    }
    if ($kind -eq 'stop') { Write-Host "멈춤: $($_.Exception.Message)" -ForegroundColor Red }
    else { Write-Host "예상하지 못한 오류로 멈췄습니다: $($_.Exception.Message)" -ForegroundColor Red }
    exit 1
}
