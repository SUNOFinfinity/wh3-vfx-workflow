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
    [switch]$Video,
    [switch]$Character
)
$ErrorActionPreference='Stop'
if ($Character) {
    if ($TrustHtml -or $Native -or $Wrapper -or $Times -or $FramingM -or $PSBoundParameters.ContainsKey('Name')) {throw 'Character mode uses character.json. Do not combine with VFX arguments.'}
    $baker = if ($env:WH3_VFX_BAKER) { $env:WH3_VFX_BAKER } else { Join-Path (Split-Path (Split-Path $PSScriptRoot)) 'baker' }
    & (Join-Path $baker 'character_port\Character.ps1') -Source $Source -Out $Out -Check:$Check -Inspect:$Inspect -ShaderOnly:$ShaderOnly -Video:$Video -SandboxOnly:$SandboxOnly
    return
}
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
& (Join-Path $PSScriptRoot 'Shaders.ps1') external @opts
