# Shared .env loader (dot-source: . "$PSScriptRoot\_env.ps1")

function Import-DotEnv {
    param(
        [string]$Path = (Join-Path $PSScriptRoot '..\.env')
    )

    if (-not (Test-Path -LiteralPath $Path)) {
        Write-Host ".env file not found: $Path" -ForegroundColor Red
        Write-Host "Create it from .env.example and fill in the keys." -ForegroundColor Yellow
        exit 1
    }

    foreach ($line in Get-Content -LiteralPath $Path) {
        $t = $line.Trim()
        if ($t -eq '' -or $t.StartsWith('#')) { continue }

        $idx = $t.IndexOf('=')
        if ($idx -lt 1) { continue }

        $name = $t.Substring(0, $idx).Trim()
        $value = $t.Substring($idx + 1).Trim()

        # Strip wrapping quotes (single or double)
        if ($value.Length -ge 2) {
            $first = $value[0]
            $last = $value[$value.Length - 1]
            if (($first -eq '"' -and $last -eq '"') -or ($first -eq "'" -and $last -eq "'")) {
                $value = $value.Substring(1, $value.Length - 2)
            }
        }

        # Process scope only
        [Environment]::SetEnvironmentVariable($name, $value, 'Process')
    }
}

function Resolve-DotEnvPath {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Root
    )

    $own = Join-Path $Root '.env'
    if (Test-Path -LiteralPath $own) {
        return $own
    }

    $gitPath = Join-Path $Root '.git'
    if ((Test-Path -LiteralPath $gitPath -PathType Leaf)) {
        $firstLine = (Get-Content -LiteralPath $gitPath -TotalCount 1).Trim()
        if ($firstLine.StartsWith('gitdir:')) {
            $gitDir = $firstLine.Substring(8).Trim()
            # Worktree: <main>/.git/worktrees/<name> -> main checkout root is
            # three parents up from the gitdir itself.
            if (-not [System.IO.Path]::IsPathRooted($gitDir)) { $gitDir = Join-Path $Root $gitDir }
            $mainRoot = Split-Path (Split-Path (Split-Path $gitDir -Parent) -Parent) -Parent
            $mainEnv = Join-Path $mainRoot '.env'
            if (Test-Path -LiteralPath $mainEnv) {
                return $mainEnv
            }
        }
    }

    return $own
}
