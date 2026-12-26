[CmdletBinding()]
param([string]$SkillsDir = '', [switch]$Isolated)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'skill_deployment.ps1')
$removed = 0
foreach ($name in $SkillNames) {
    $dst = Join-Path $SkillsDir $name
    if (!(Test-Path -LiteralPath $dst)) { continue }
    if (!(Test-OwnedSkill $dst)) {
        Write-Warning "Kept unrelated or unmarked skill: $dst"
        continue
    }
    Save-Skill $name
    $removed++
}
if (!$Isolated -and $removed -and [Environment]::GetEnvironmentVariable('WH3_VFX_BAKER','User') -eq $BakerDir) {
    [Environment]::SetEnvironmentVariable('WH3_VFX_BAKER',$null,'User')
}
Write-Host "Uninstalled $removed skills. Local environment, configuration and projects kept."
