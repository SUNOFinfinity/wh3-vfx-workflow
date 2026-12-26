[CmdletBinding()]
param(
    [string]$Source,
    [string]$Name='trial',
    [string]$Out,
    [double[]]$Times,
    [switch]$Check,
    [switch]$TrustHtml,
    [switch]$Native,
    [string]$Wrapper,
    [double[]]$FramingM,
    [switch]$Inspect,
    [switch]$ShaderOnly,
    [switch]$SandboxOnly,
    [switch]$Video
)
$ErrorActionPreference='Stop'
$opts=@('--check')
if (!$Check) {
    if (!$Source -or !$Out) {throw 'Specify -Source and a new -Out folder.'}
    $opts=@('--source',(Resolve-Path -LiteralPath $Source).Path,'--name',$Name,
            '--out',$ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Out))
    if ($TrustHtml) {$opts+='--trust-html'}
    if ($Native -or $Wrapper) {$opts+='--native'}
    if ($Wrapper) {$opts+=@('--wrapper',$Wrapper)}
    if ($FramingM) {
        if ($FramingM.Count -ne 3) {throw 'FramingM requires bottom,top,radius'}
        $opts+='--framing-m'
        foreach($v in $FramingM) {$opts+=$v.ToString('R',[Globalization.CultureInfo]::InvariantCulture)}
    }
    if ($Inspect) {$opts+='--inspect'}
    if ($ShaderOnly) {$opts+='--shader-only'}
    if ($SandboxOnly) {$opts+='--sandbox-only'}
    if ($Video) {$opts+='--video'}
    if ($Times) {
        $opts+='--times'
        foreach($t in $Times) {$opts+=$t.ToString('R',[Globalization.CultureInfo]::InvariantCulture)}
    }
}
$py=& (Join-Path $PSScriptRoot 'resolve_python.ps1')
& $py -B (Join-Path $PSScriptRoot 'external_port/runner.py') @opts
if ($LASTEXITCODE -ne 0) {throw "External Shader Port failed ($LASTEXITCODE)"}
