param([ValidateSet("studio","core")][string]$Profile="studio",[string]$Wheelhouse="")
$ErrorActionPreference="Stop"
if ($Wheelhouse) { $Wheelhouse=(Resolve-Path $Wheelhouse).Path }
Push-Location $PSScriptRoot
try {
    python -m venv .venv
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    $target=if ($Profile -eq "studio") { ".[studio,export]" } else { "." }
    if ($Wheelhouse) { & .\.venv\Scripts\python.exe -m pip install --no-index --find-links $Wheelhouse $target }
    else { & .\.venv\Scripts\python.exe -m pip install $target }
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    & .\.venv\Scripts\python.exe -m aethersignal doctor --json
    exit $LASTEXITCODE
} finally { Pop-Location }
