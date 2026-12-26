[CmdletBinding()]
param([string]$Source,[string]$Out,[switch]$Check,[switch]$Inspect,[switch]$ShaderOnly,[switch]$Video,[switch]$SandboxOnly)
$ErrorActionPreference='Stop'
$baker = Split-Path -Parent $PSScriptRoot
$py=& (Join-Path $baker 'resolve_python.ps1')
if ($Check) {
    & $py -B "$PSScriptRoot/port.py" --check
} else {
    if (!$Source -or !$Out){throw 'Specify -Source (character.json directory) and a new -Out directory.'}
    if (($Video -and ($Inspect -or $ShaderOnly)) -or ($Inspect -and $ShaderOnly)){throw 'Choose one mode.'}
    $opts=@('--source',(Resolve-Path -LiteralPath $Source).Path,'--out',$ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Out))
    if ($Inspect){$opts+='--inspect'}
    if ($ShaderOnly){$opts+='--shader-only'}
    if ($Video){$opts+='--video'}
    & $py -B "$PSScriptRoot/port.py" @opts
}
if ($LASTEXITCODE) {throw "Character sandbox blocked: $LASTEXITCODE"}
