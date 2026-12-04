param([ValidateSet("studio","core","dev")][string]$Profile="studio",[string]$Wheelhouse="")
$ErrorActionPreference="Stop"
if ($Wheelhouse) { $Wheelhouse=(Resolve-Path $Wheelhouse).Path }
Push-Location $PSScriptRoot
try {
    $installArgs=@("tools/install_profile.py","--profile",$Profile)
    if ($Wheelhouse) { $installArgs+=@("--wheelhouse",$Wheelhouse) }
    & python @installArgs
    exit $LASTEXITCODE
} finally { Pop-Location }
