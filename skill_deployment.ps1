# Shared by install and uninstall. Never delete or overwrite an existing skill tree.
$SkillNames = @('wh3-vfx-author-preview','wh3-action-vfx-from-pack','wh3-vfx-bake-pack','wh3-vfx-shader-port','vfx-art-direction')
$OwnerFile = '.wh3-vfx-owner'
$BakerDir = Join-Path $PSScriptRoot 'baker'
$BackupRoot = Join-Path $PSScriptRoot ('work\skill-backups\' + [guid]::NewGuid().ToString('N'))
if (!$SkillsDir) {
    if ($Isolated) { $SkillsDir = Join-Path $PSScriptRoot 'work\isolated-skills' }
    elseif ($env:CODEX_HOME) { $SkillsDir = Join-Path $env:CODEX_HOME 'skills' }
    else { $SkillsDir = Join-Path $HOME '.codex\skills' }
}
$SkillsDir = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($SkillsDir).TrimEnd('\')
if (!$SkillsDir -or $SkillsDir -eq (Join-Path $PSScriptRoot 'skills')) { throw 'Choose a separate SkillsDir.' }
if ($Isolated) {
    $work = (Join-Path $PSScriptRoot 'work') + '\'
    if (!$SkillsDir.StartsWith($work, [StringComparison]::OrdinalIgnoreCase)) {
        throw '-Isolated requires a SkillsDir inside this checkout under work\.'
    }
}
function Assert-PhysicalPath([string]$Path) {
    $cursor = [IO.Path]::GetFullPath($Path)
    while ($cursor) {
        if ((Test-Path -LiteralPath $cursor) -and ((Get-Item -Force -LiteralPath $cursor).Attributes -band [IO.FileAttributes]::ReparsePoint)) {
            throw "Refusing linked path: $cursor"
        }
        $cursor = Split-Path -Parent $cursor
    }
}
function Test-OwnedSkill([string]$Path) {
    $marker = Join-Path $Path $OwnerFile
    return (Test-Path -LiteralPath $marker -PathType Leaf) -and ([IO.File]::ReadAllText($marker) -eq $BakerDir)
}
function Save-Skill([string]$Name) {
    if ($Name -notin $SkillNames) { throw 'Unknown skill' }
    $source = Join-Path $SkillsDir $Name
    $dest = Join-Path $BackupRoot $Name
    Assert-PhysicalPath $source
    Assert-PhysicalPath $dest
    # Keep the archive on the same volume for a single directory rename.
    if ([IO.Path]::GetPathRoot($source) -ne [IO.Path]::GetPathRoot($dest)) {
        $sibling = Join-Path (Split-Path -Parent $SkillsDir) ('wh3-skill-backups\' + (Split-Path $BackupRoot -Leaf))
        $dest = Join-Path $sibling $Name
        Assert-PhysicalPath $dest
    }
    New-Item -ItemType Directory -Path (Split-Path -Parent $dest) -Force | Out-Null
    [IO.Directory]::Move($source, $dest)
    Write-Host "  Saved previous skill: $dest"
}
Assert-PhysicalPath $SkillsDir
