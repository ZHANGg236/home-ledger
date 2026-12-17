param(
    [int]$Port = 8766,
    [string]$HostAddress = "127.0.0.1",
    [switch]$Reset
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$DemoDb = Join-Path $Root "data\demo_interview.db"

if ($Reset -and (Test-Path $DemoDb)) {
    Remove-Item "$DemoDb*" -Force -ErrorAction SilentlyContinue
    Write-Host "Demo database reset" -ForegroundColor Yellow
}

$env:PYTHONPATH = $Root
$env:PYTHONIOENCODING = "utf-8"
$env:HOMELEDGER_DATA_DIR = Join-Path $Root "data"
$env:HOMELEDGER_DB = $DemoDb
$env:HOMELEDGER_ENV = "development"
$env:HOMELEDGER_DEMO_MODE = "1"
$env:HOMELEDGER_SEED_DEMO = "1"
$env:HOMELEDGER_AGENT_SCHEDULER = "0"

# Local LLM key: put it in .env.llm (excluded by git/docker), never in code.
$LlmEnv = Join-Path $Root ".env.llm"
if (Test-Path $LlmEnv) {
    Get-Content -LiteralPath $LlmEnv -Encoding UTF8 | ForEach-Object {
        $line = $_.Trim()
        if ($line -and -not $line.StartsWith("#") -and $line.Contains("=")) {
            $parts = $line.Split("=", 2)
            $name = $parts[0].Trim()
            $value = $parts[1].Trim().Trim('"').Trim("'")
            if ($name -like "HOMELEDGER_LLM_*") {
                [Environment]::SetEnvironmentVariable($name, $value, "Process")
            }
        }
    }
    Write-Host "Loaded LLM config from .env.llm" -ForegroundColor DarkGray
}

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
    Write-Host "Python not found. Install dependencies first." -ForegroundColor Red
    exit 1
}

$lanIp = $null
if ($HostAddress -eq "0.0.0.0") {
    try {
        $lanIp = (Get-NetIPAddress -AddressFamily IPv4 |
            Where-Object { $_.IPAddress -notlike "127.*" -and $_.IPAddress -notlike "169.254*" } |
            Select-Object -First 1).IPAddress
    } catch { }
}

Write-Host "HomeLedger - interview demo mode" -ForegroundColor Green
Write-Host "  PC:    http://127.0.0.1:$Port/?demo=a" -ForegroundColor Cyan
if ($lanIp) {
    Write-Host "  Phone: http://${lanIp}:$Port/?demo=a" -ForegroundColor Cyan
}
Write-Host "  Using data\demo_interview.db (never your real bills)" -ForegroundColor DarkGray
Write-Host "  Demo accounts: 13800138000 / 13900139000, code 123456" -ForegroundColor DarkGray
Write-Host ""

Set-Location $Root
& $python -m uvicorn app.main:app --host $HostAddress --port $Port
