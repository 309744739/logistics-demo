param([switch]$Demo,[switch]$Worker,[switch]$Dev,[int]$Port=8010)
$ErrorActionPreference='Stop'
Set-Location -LiteralPath $PSScriptRoot
$pythonPath=Join-Path $PSScriptRoot '.venv/Scripts/python.exe'
if (!(Test-Path -LiteralPath $pythonPath)) { $pythonPath=Join-Path $PSScriptRoot '../.venv/Scripts/python.exe' }
if (!(Test-Path -LiteralPath $pythonPath)) { $pythonPath='python' }
$env:PYTHONPATH=Join-Path $PSScriptRoot 'backend'
if ($Demo) { $env:CROSSBORDER_DEMO='1' }
& $pythonPath -m app.init_db
if ($LASTEXITCODE -ne 0) { throw '数据库初始化失败' }
if ($Worker) { & $pythonPath -m app.jobs; exit $LASTEXITCODE }
if (!(Test-Path -LiteralPath 'frontend/dist/index.html')) {
    Push-Location frontend
    try {
        if (!(Test-Path -LiteralPath node_modules)) { & npm.cmd ci; if ($LASTEXITCODE -ne 0) { throw '前端依赖安装失败' } }
        & npm.cmd run build
        if ($LASTEXITCODE -ne 0) { throw '前端构建失败' }
    } finally { Pop-Location }
}
if ($Dev) { & $pythonPath -m uvicorn app.main:app --host 127.0.0.1 --port $Port --reload } else { & $pythonPath -m uvicorn app.main:app --host 127.0.0.1 --port $Port }
