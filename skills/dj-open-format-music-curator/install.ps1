<#
.SYNOPSIS
    Instalador global de la skill 'dj-open-format-music-curator' para Windows (PowerShell).

.DESCRIPTION
    Instala la skill en la carpeta global de skills de tu agente IA (Antigravity, Claude Code,
    Codex, Cursor o estándar ~/.agents/skills), configura un entorno virtual .venv con mutagen
    si hace falta y ejecuta el preflight de verificación.

.EXAMPLE
    .\install.ps1
    .\install.ps1 -Agent antigravity
    .\install.ps1 -Agent all
    .\install.ps1 -Target "C:\ruta\personalizada\skills"
#>

[CmdletBinding()]
param(
    [ValidateSet("auto", "antigravity", "claude", "codex", "cursor", "agents", "all")]
    [string]$Agent = "auto",
    [string]$Target = "",
    [switch]$ForceVenv,
    [switch]$NoVenv
)

$ErrorActionPreference = "Stop"
$SkillName = "dj-open-format-music-curator"
$SourceDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$HomeDir = $env:USERPROFILE

# Resolve destination parent directories
$DestParents = @()
if ($Target -ne "") {
    $DestParents += $Target
} else {
    switch ($Agent) {
        "antigravity" { $DestParents += Join-Path $HomeDir ".gemini\config\skills" }
        "claude"      { $DestParents += Join-Path $HomeDir ".claude\skills" }
        "codex"       { $DestParents += Join-Path $HomeDir ".codex\skills" }
        "cursor"      { $DestParents += Join-Path $HomeDir ".cursor\skills" }
        "agents"      { $DestParents += Join-Path $HomeDir ".agents\skills" }
        "all" {
            $DestParents += @(
                (Join-Path $HomeDir ".gemini\config\skills"),
                (Join-Path $HomeDir ".claude\skills"),
                (Join-Path $HomeDir ".agents\skills"),
                (Join-Path $HomeDir ".codex\skills"),
                (Join-Path $HomeDir ".cursor\skills")
            )
        }
        "auto" {
            if ((Test-Path (Join-Path $HomeDir ".gemini\config")) -or (Test-Path (Join-Path $HomeDir ".gemini"))) {
                $DestParents += Join-Path $HomeDir ".gemini\config\skills"
            }
            if (Test-Path (Join-Path $HomeDir ".claude")) {
                $DestParents += Join-Path $HomeDir ".claude\skills"
            }
            if (Test-Path (Join-Path $HomeDir ".agents")) {
                $DestParents += Join-Path $HomeDir ".agents\skills"
            }
            if (Test-Path (Join-Path $HomeDir ".codex")) {
                $DestParents += Join-Path $HomeDir ".codex\skills"
            }
            if (Test-Path (Join-Path $HomeDir ".cursor")) {
                $DestParents += Join-Path $HomeDir ".cursor\skills"
            }
            if ($DestParents.Count -eq 0) {
                $DestParents += Join-Path $HomeDir ".gemini\config\skills"
            }
        }
    }
}

# Locate Python 3.9+
$PythonCmd = $null
foreach ($cand in @("python", "python3", "py")) {
    $found = Get-Command $cand -ErrorAction SilentlyContinue
    if ($found) {
        $testArgs = if ($cand -eq "py") { @("-3", "-c", "import sys; raise SystemExit(0 if sys.version_info >= (3, 9) else 1)") } else { @("-c", "import sys; raise SystemExit(0 if sys.version_info >= (3, 9) else 1)") }
        & $cand @testArgs 2>$null
        if ($LASTEXITCODE -eq 0) {
            $PythonCmd = $cand
            break
        }
    }
}

if (-not $PythonCmd) {
    Write-Error "Se requiere Python 3.9 o superior en PATH. Instálalo desde https://www.python.org/downloads/ o con: winget install Python.Python.3.12"
    exit 1
}

function Invoke-Py {
    param([string[]]$PyArgs)
    if ($PythonCmd -eq "py") {
        & py -3 @PyArgs
    } else {
        & $PythonCmd @PyArgs
    }
}

function Copy-SkillTree {
    param([string]$Src, [string]$Dst)
    if (Test-Path $Dst) {
        Remove-Item -Recurse -Force $Dst
    }
    New-Item -ItemType Directory -Force -Path (Join-Path $Dst "scripts") | Out-Null
    New-Item -ItemType Directory -Force -Path (Join-Path $Dst "references") | Out-Null

    foreach ($f in @("SKILL.md", "README.md", "requirements.txt", "install.sh", "install.ps1")) {
        $srcFile = Join-Path $Src $f
        if (Test-Path $srcFile) {
            Copy-Item -Force $srcFile (Join-Path $Dst $f)
        }
    }
    Copy-Item -Force (Join-Path $Src "references\*.md") (Join-Path $Dst "references")
    Copy-Item -Force (Join-Path $Src "scripts\*.py") (Join-Path $Dst "scripts")
}

function Setup-VenvIfNeeded {
    param([string]$SkillPath)
    if ($NoVenv) { return }

    if (-not $ForceVenv) {
        Invoke-Py @("-c", "import mutagen") 2>$null
        if ($LASTEXITCODE -eq 0) {
            Write-Host "  [OK] 'mutagen' ya está disponible en Python del sistema."
            return
        }
    }

    $VenvDir = Join-Path $SkillPath ".venv"
    $VenvPip = Join-Path $VenvDir "Scripts\pip.exe"
    if (-not (Test-Path $VenvPip)) {
        Write-Host "  -> Creando entorno virtual aislado en $VenvDir..."
        Invoke-Py @("-m", "venv", $VenvDir)
    }
    Write-Host "  -> Instalando dependencias desde requirements.txt..."
    & $VenvPip install --quiet -r (Join-Path $SkillPath "requirements.txt")
    Write-Host "  [OK] Dependencias instaladas en $VenvDir."
}

Write-Host "=== Instalando skill global: $SkillName ==="
Write-Host "Origen: $SourceDir"
Write-Host ""

$InstalledPaths = @()
$RealSrc = (Resolve-Path $SourceDir).Path.TrimEnd("\")

foreach ($parent in $DestParents) {
    New-Item -ItemType Directory -Force -Path $parent | Out-Null
    $dest = Join-Path $parent $SkillName
    $samePath = $false
    if (Test-Path $dest) {
        $realDst = (Resolve-Path $dest).Path.TrimEnd("\")
        if ($realDst -ieq $RealSrc) { $samePath = $true }
    }

    if ($samePath) {
        Write-Host "[SKIP COPY] Ya estás instalado directamente en $dest"
    } else {
        Copy-SkillTree -Src $SourceDir -Dst $dest
        Write-Host "[COPIADO] $dest"
    }
    $InstalledPaths += $dest
}

Write-Host ""
Write-Host "=== Verificando dependencias Python ==="
foreach ($dest in $InstalledPaths) {
    Setup-VenvIfNeeded -SkillPath $dest
}

Write-Host ""
Write-Host "=== Ejecutando preflight ==="
$FirstDest = $InstalledPaths[0]
$VenvPy = Join-Path $FirstDest ".venv\Scripts\python.exe"
$CheckScript = Join-Path $FirstDest "scripts\check_env.py"

if (Test-Path $VenvPy) {
    & $VenvPy $CheckScript
} else {
    Invoke-Py @($CheckScript)
}

if ($LASTEXITCODE -eq 0) {
    Write-Host ""
    Write-Host "Instalación global completada."
    Write-Host "Reinicia tu agente (si ya estaba abierto) y ejecútala desde cualquier carpeta con:"
    Write-Host "  /$SkillName `"C:\ruta\a\tu\carpeta-de-musica`""
} else {
    Write-Host ""
    Write-Host "La skill se instaló en: $($InstalledPaths -join ', ')"
    Write-Host "Completa las dependencias faltantes indicadas arriba antes de ejecutarla."
    exit 1
}
