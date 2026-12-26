# Thin entry point. Use the shared baker selected for this project.
$ErrorActionPreference = 'Stop'
$b = if ($env:WH3_VFX_BAKER) { $env:WH3_VFX_BAKER } else { Join-Path (Split-Path (Split-Path $PSScriptRoot)) 'baker' }
$py = & (Join-Path $b 'resolve_python.ps1')
$skill = Split-Path $PSScriptRoot -Leaf
& $py (Join-Path $b 'workflow_shaders.py') --skill $skill @args
if ($LASTEXITCODE -ne 0) { throw "$skill shader check failed ($LASTEXITCODE)" }
