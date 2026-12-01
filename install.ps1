<#
.SYNOPSIS
    Instalador global del monorepo 'Portal DJ — DJ Skills' para Windows (PowerShell).

.DESCRIPTION
    Descubre e instala globalmente todas las skills del directorio ./skills/ (o solo las
    indicadas con -Skill) en Antigravity, Claude Code, Codex, Cursor o ~/.agents/skills.

.EXAMPLE
    .\install.ps1
    .\install.ps1 -List
    .\install.ps1 -Skill dj-open-format-music-curator
    .\install.ps1 -Agent antigravity
    .\install.ps1 -Agent all
#>

[CmdletBinding()]
param(
    [switch]$List,
    [string[]]$Skill = @(),
    [ValidateSet("auto", "antigravity", "claude", "codex", "cursor", "agents", "all")]
    [string]$Agent = "auto",
    [string]$Target = "",
    [switch]$ForceVenv,
    [switch]$NoVenv
)

$ErrorActionPreference = "Stop"
$RepoDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$SkillsRoot = Join-Path $RepoDir "skills"

$AvailableSkills = @()
if (Test-Path $SkillsRoot) {
    Get-ChildItem -Path $SkillsRoot -Directory | Sort-Object Name | ForEach-Object {
        if (Test-Path (Join-Path $_.FullName "SKILL.md")) {
            $AvailableSkills += $_.Name
        }
    }
}

if ($AvailableSkills.Count -eq 0) {
    Write-Error "No se encontraron skills válidas dentro de $SkillsRoot."
    exit 1
}

if ($List) {
    Write-Host "Skills disponibles en Portal DJ — DJ Skills:"
    foreach ($s in $AvailableSkills) {
        Write-Host "  - $s  (/$s)"
    }
    exit 0
}

$SkillsToInstall = if ($Skill.Count -eq 0) { $AvailableSkills } else { $Skill }
foreach ($req in $SkillsToInstall) {
    if ($AvailableSkills -notcontains $req) {
        Write-Error "La skill '$req' no existe. Disponibles: $($AvailableSkills -join ', ')"
        exit 1
    }
}

Write-Host "=================================================="
Write-Host "  Portal DJ — DJ Skills (Instalador Monorepo)"
Write-Host "=================================================="
Write-Host "Skills seleccionadas ($($SkillsToInstall.Count)): $($SkillsToInstall -join ', ')"
Write-Host ""

$Failures = 0
foreach ($s in $SkillsToInstall) {
    $SkillDir = Join-Path $SkillsRoot $s
    $SkillInstaller = Join-Path $SkillDir "install.ps1"
    if (Test-Path $SkillInstaller) {
        $params = @{ Agent = $Agent }
        if ($Target -ne "") { $params["Target"] = $Target }
        if ($ForceVenv) { $params["ForceVenv"] = $true }
        if ($NoVenv) { $params["NoVenv"] = $true }
        & $SkillInstaller @params
        if ($LASTEXITCODE -ne 0) { $Failures++ }
    } else {
        $HomeDir = $env:USERPROFILE
        $DestParents = @()
        if ($Target -ne "") {
            $DestParents += $Target
        } elseif ($Agent -eq "antigravity") {
            $DestParents += Join-Path $HomeDir ".gemini\config\skills"
        } elseif ($Agent -eq "claude") {
            $DestParents += Join-Path $HomeDir ".claude\skills"
        } elseif ($Agent -eq "codex") {
            $DestParents += Join-Path $HomeDir ".codex\skills"
        } elseif ($Agent -eq "cursor") {
            $DestParents += Join-Path $HomeDir ".cursor\skills"
        } elseif ($Agent -eq "agents") {
            $DestParents += Join-Path $HomeDir ".agents\skills"
        } elseif ($Agent -eq "all") {
            $DestParents += @(
                (Join-Path $HomeDir ".gemini\config\skills"),
                (Join-Path $HomeDir ".claude\skills"),
                (Join-Path $HomeDir ".agents\skills"),
                (Join-Path $HomeDir ".codex\skills"),
                (Join-Path $HomeDir ".cursor\skills")
            )
        } else {
            if ((Test-Path (Join-Path $HomeDir ".gemini\config")) -or (Test-Path (Join-Path $HomeDir ".gemini"))) { $DestParents += Join-Path $HomeDir ".gemini\config\skills" }
            if (Test-Path (Join-Path $HomeDir ".claude")) { $DestParents += Join-Path $HomeDir ".claude\skills" }
            if (Test-Path (Join-Path $HomeDir ".agents")) { $DestParents += Join-Path $HomeDir ".agents\skills" }
            if (Test-Path (Join-Path $HomeDir ".codex")) { $DestParents += Join-Path $HomeDir ".codex\skills" }
            if (Test-Path (Join-Path $HomeDir ".cursor")) { $DestParents += Join-Path $HomeDir ".cursor\skills" }
            if ($DestParents.Count -eq 0) { $DestParents += Join-Path $HomeDir ".gemini\config\skills" }
        }
        foreach ($parent in $DestParents) {
            New-Item -ItemType Directory -Force -Path $parent | Out-Null
            $dst = Join-Path $parent $s
            if (Test-Path $dst) { Remove-Item -Recurse -Force $dst }
            Copy-Item -Recurse -Force $SkillDir $dst
            Write-Host "[COPIADO] $dst"
        }
    }
    Write-Host ""
}

if ($Failures -gt 0) {
    Write-Host "Instalación terminada con $Failures advertencia(s)/dependencia(s) pendiente(s)."
    exit 1
}

Write-Host "Todas las skills seleccionadas quedaron instaladas globalmente."
