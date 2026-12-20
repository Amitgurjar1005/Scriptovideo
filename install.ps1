$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot

$pythonLauncher = Get-Command py -ErrorAction SilentlyContinue
if ($pythonLauncher) {
    $pythonCommand = 'py'
    $pythonArgs = @('-3')
} else {
    $pythonCommand = 'python'
    $pythonArgs = @()
}

& $pythonCommand @pythonArgs -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 8) else 1)'
if ($LASTEXITCODE -ne 0) {
    throw 'Python 3.8 or newer is required.'
}

$venvPython = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path $venvPython)) {
    & $pythonCommand @pythonArgs -m venv (Join-Path $PSScriptRoot '.venv')
    if ($LASTEXITCODE -ne 0) { throw 'Could not create the virtual environment.' }
}
& $venvPython -m pip install --upgrade pip
if ($LASTEXITCODE -ne 0) { throw 'Could not upgrade pip.' }
& $venvPython -m pip install --require-hashes -r (Join-Path $PSScriptRoot 'requirements.lock')
if ($LASTEXITCODE -ne 0) { throw 'Could not install Python dependencies.' }
& $venvPython (Join-Path $PSScriptRoot 'diagnostics.py')
if ($LASTEXITCODE -ne 0) { throw 'Diagnostics found missing requirements. Install FFmpeg and run this script again.' }
