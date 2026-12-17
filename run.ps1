param(
    [int]$Port = 8765,
    [string]$HostAddress = "127.0.0.1"
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$env:PYTHONPATH = $Root
$env:PYTHONIOENCODING = "utf-8"

$candidates = @(
    (Join-Path $Root ".venv\Scripts\python.exe"),
    "D:\FastAPI\.venv\Scripts\python.exe",
    "python"
)
$python = $null
foreach ($candidate in $candidates) {
    if (Test-Path $candidate) {
        $python = $candidate
        break
    }
    if ($candidate -eq "python") {
        try {
            & python -c "import fastapi" 2>$null
            if ($LASTEXITCODE -eq 0) {
                $python = (Get-Command python).Source
                break
            }
        } catch { }
    }
}

if (-not $python) {
    Write-Host "未找到可用的 Python 环境。请先执行：" -ForegroundColor Yellow
    Write-Host "  python -m venv .venv"
    Write-Host "  .\.venv\Scripts\pip install -r requirements.txt"
    exit 1
}

Write-Host "家和账房 HomeLedger" -ForegroundColor Green
Write-Host "  http://${HostAddress}:$Port" -ForegroundColor Cyan
Write-Host "  演示账号：13800138000 / 13900139000，验证码 123456" -ForegroundColor DarkGray
Write-Host ""

Set-Location $Root
& $python -m uvicorn app.main:app --host $HostAddress --port $Port
