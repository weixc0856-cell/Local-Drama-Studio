# Shared helpers for Windows PowerShell 5.1 runtime scripts.
function Import-DramaDotEnv([string]$RepoRoot) {
    $EnvFile = Join-Path $RepoRoot '.env'
    if (-not (Test-Path -LiteralPath $EnvFile)) { return }
    Get-Content -LiteralPath $EnvFile | ForEach-Object {
        $line = $_.Trim()
        if (-not $line -or $line.StartsWith('#')) { return }
        if ($line -match '^([A-Za-z0-9_]+)\s*=\s*(.+?)\s*$') {
            $k = $matches[1]
            $v = $matches[2].Trim()
            if ($v.StartsWith('"') -and $v.EndsWith('"') -and $v.Length -ge 2) {
                $v = $v.Substring(1, $v.Length - 2)
            } elseif ($v.StartsWith("'") -and $v.EndsWith("'") -and $v.Length -ge 2) {
                $v = $v.Substring(1, $v.Length - 2)
            } else {
                $v = ($v -replace '\s+#.*$', '').Trim()
            }
            if (-not [Environment]::GetEnvironmentVariable($k)) {
                [Environment]::SetEnvironmentVariable($k, $v)
            }
        }
    }
}

function Write-Utf8NoBom([string]$Path, [string]$Content) {
    [IO.File]::WriteAllText($Path, $Content, [Text.UTF8Encoding]::new($false))
}

# Resolve paths through the same Python module as the production CLI.
function Get-DramaRuntimePaths([string]$RepoRoot, [switch]$ComfyUI) {
    $ProjectPython = Join-Path $RepoRoot '.venv\Scripts\python.exe'
    if (-not (Test-Path -LiteralPath $ProjectPython)) {
        throw 'Project Python is missing. Run scripts/setup.ps1 first.'
    }
    $Src = Join-Path $RepoRoot 'src'
    $Resolver = "import json, sys; sys.path.insert(0, sys.argv[1]); from drama_studio.paths import output_location, comfy_directory_args; paths = dict(logs=str(output_location('logs')), comfy_logs=str(output_location('logs', 'comfyui'))); "
    if ($ComfyUI) {
        $Resolver += "paths.update(comfy_user=str(output_location('comfyui', 'user')), comfy_args=comfy_directory_args()); "
    }
    $Resolver += "print(json.dumps(paths))"
    $Json = & $ProjectPython -B -c $Resolver $Src
    if ($LASTEXITCODE -ne 0) {
        throw 'Could not resolve external runtime paths. Check DRAMA_OUTPUT_ROOT or config/local-paths.yaml.'
    }
    return ($Json | ConvertFrom-Json)
}
