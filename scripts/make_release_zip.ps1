$ErrorActionPreference = "Stop"

$Root = Resolve-Path (Join-Path $PSScriptRoot "..")
$DistDir = Join-Path $Root "dist"
$StageRoot = Join-Path $DistDir "_release_stage"
$VersionFile = Join-Path $Root "VERSION"
if (-not (Test-Path $VersionFile)) {
    throw "Missing required VERSION file."
}
$Version = (Get-Content -LiteralPath $VersionFile -Raw).Trim()
if (-not ($Version -match "^\d+\.\d+\.\d+(-[A-Za-z0-9.-]+)?$")) {
    throw "Invalid VERSION value: $Version"
}
$PackageName = "reference_board_finder_v{0}_windows_{1}.zip" -f $Version, (Get-Date -Format "yyyyMMdd")
$ZipPath = Join-Path $DistDir $PackageName

$privateStateExcludes = @(
    ".env",
    ".venv",
    ".claude",
    ".pytest_cache",
    ".playwright-cli",
    "output",
    "__pycache__",
    "refboard.db",
    "data/browser_profile",
    "data/images",
    "data/exports"
)

Write-Host ""
Write-Host "Building clean release zip..."
Write-Host "Root: $Root"
Write-Host "Version: $Version"
Write-Host "Output: $ZipPath"
Write-Host ""
Write-Host "Private/local state excluded:"
foreach ($item in $privateStateExcludes) {
    Write-Host "  - $item"
}
Write-Host ""

New-Item -ItemType Directory -Force -Path $DistDir | Out-Null
if (Test-Path $StageRoot) {
    Remove-Item -LiteralPath $StageRoot -Recurse -Force
}
New-Item -ItemType Directory -Force -Path $StageRoot | Out-Null

function Copy-ReleaseItem {
    param(
        [Parameter(Mandatory = $true)][string]$RelativePath
    )

    $src = Join-Path $Root $RelativePath
    $dst = Join-Path $StageRoot $RelativePath
    if (-not (Test-Path $src)) {
        throw "Missing required release item: $RelativePath"
    }

    $parent = Split-Path -Parent $dst
    if ($parent) {
        New-Item -ItemType Directory -Force -Path $parent | Out-Null
    }

    if ((Get-Item $src).PSIsContainer) {
        # Only source files belong in a distribution. Never copy a directory wholesale.
        $allowed = @{ "app" = @(".py", ".html", ".js", ".css"); "scripts" = @(".py", ".ps1"); "docs" = @(".md"); "tests" = @(".py") }
        Get-ChildItem -LiteralPath $src -Recurse -File | Where-Object {
            $_.Extension -in $allowed[$RelativePath] -and $_.Name -notlike ".env*" -and
            $_.FullName.Substring($src.Length) -notmatch '[\\/](data|browser_profile|\.venv|\.cache|dist|output|__pycache__)[\\/]'
        } | ForEach-Object {
            $target = Join-Path $dst $_.FullName.Substring($src.Length + 1)
            New-Item -ItemType Directory -Force -Path (Split-Path -Parent $target) | Out-Null
            Copy-Item -LiteralPath $_.FullName -Destination $target
        }
    }
    else {
        Copy-Item -LiteralPath $src -Destination $dst -Force
    }
}

$requiredItems = @(
    "0_先看这里.txt",
    "1_首次配置.bat",
    "2_启动工具.bat",
    "app",
    "scripts",
    "tests",
    "requirements.txt",
    "requirements-dev.txt",
    "run.py",
    "run_mcp.py",
    "start.bat",
    "configure.bat",
    "make_release_zip.bat",
    ".env.example",
    ".gitignore",
    "VERSION",
    "CHANGELOG.md",
    "RELEASE_NOTES.md",
    "README.md",
    "AGENTS.md",
    "CODEMAP.md",
    "TASKS.md",
    "README_START_HERE.md",
    "CONFIG_GUIDE.md",
    "HANDOFF.md",
    "docs"
)

foreach ($item in $requiredItems) {
    Copy-ReleaseItem $item
}

foreach ($dir in @("data", "data\images", "data\library", "data\exports")) {
    New-Item -ItemType Directory -Force -Path (Join-Path $StageRoot $dir) | Out-Null
}

Get-ChildItem -LiteralPath $StageRoot -Recurse -Force -Directory -Filter "__pycache__" |
    Remove-Item -Recurse -Force

$blockedRelativePaths = @(
    ".env",
    ".venv",
    ".claude",
    ".pytest_cache",
    ".playwright-cli",
    "output",
    "data\refboard.db",
    "data\browser_profile",
    "data\images",
    "data\exports"
)

foreach ($blocked in $blockedRelativePaths) {
    $candidate = Join-Path $StageRoot $blocked
    if (Test-Path $candidate) {
        if ($blocked -in @("data\images", "data\exports")) {
            Get-ChildItem -LiteralPath $candidate -Force | Remove-Item -Recurse -Force
        }
        else {
            Remove-Item -LiteralPath $candidate -Recurse -Force
        }
    }
}

if (Test-Path $ZipPath) {
    Remove-Item -LiteralPath $ZipPath -Force
}

Push-Location $StageRoot
try {
    Compress-Archive -Path * -DestinationPath $ZipPath -Force
}
finally {
    Pop-Location
}

try {
    Remove-Item -LiteralPath $StageRoot -Recurse -Force
}
catch {
    Write-Host ""
    Write-Host "[WARN] Release zip was created, but temporary stage cleanup failed:"
    Write-Host "  $($_.Exception.Message)"
    Write-Host "  Temporary directory: $StageRoot"
    Write-Host "  You may delete this directory manually after Explorer or antivirus releases it."
}

Write-Host ""
Write-Host "Release zip created:"
Write-Host "  $ZipPath"
Write-Host ""
Write-Host "This package intentionally excludes .env, .venv, .claude, .pytest_cache, .playwright-cli, output, __pycache__, refboard.db, data/browser_profile, data/images, and data/exports."
Write-Host ""
