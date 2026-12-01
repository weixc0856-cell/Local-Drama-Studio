#requires -Version 5.1
[CmdletBinding()]
param(
    [switch]$WithComfyUI,
    [switch]$WithControlNetAux,
    [string]$ComfyUIRef = "",
    [string]$TorchIndexUrl = "https://download.pytorch.org/whl/xpu"
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot

$EnvFile = Join-Path $Root '.env'
if (Test-Path $EnvFile) {
  Get-Content -LiteralPath $EnvFile | ForEach-Object {
    if ($_ -match '^\s*([A-Za-z0-9_]+)\s*=\s*(.+?)\s*$') {
      $k = $matches[1]; $v = $matches[2].Trim('"').Trim("'")
      if (-not [Environment]::GetEnvironmentVariable($k)) { [Environment]::SetEnvironmentVariable($k, $v) }
    }
  }
}
Set-Location $Root

Write-Host "[1/4] Sync orchestration environment (.venv)"
uv sync --python 3.12
if ($LASTEXITCODE -ne 0) { throw "uv sync failed" }

Write-Host "[2/4] Prepare directories"
foreach ($d in @("logs", "projects", "workflows", "runtime")) {
    New-Item -ItemType Directory -Force -Path (Join-Path $Root $d) | Out-Null
}

if (-not $WithComfyUI) {
    if ($WithControlNetAux) { throw "Use -WithControlNetAux with -WithComfyUI" }
    Write-Host "[3/4] ComfyUI install skipped (pass -WithComfyUI to build runtime/ComfyUI)"
    Write-Host "[4/4] Done"
    exit 0
}

$ComfyDir = Join-Path $Root "runtime\ComfyUI"
$ComfyVenv = Join-Path $ComfyDir ".venv"
$ComfyPy = Join-Path $ComfyVenv "Scripts\python.exe"

Write-Host "[3/4] Install ComfyUI engine at $ComfyDir"
if (-not (Test-Path (Join-Path $ComfyDir ".git"))) {
    git clone https://github.com/comfyanonymous/ComfyUI.git $ComfyDir
    if ($LASTEXITCODE -ne 0) { throw "git clone ComfyUI failed" }
    if ($ComfyUIRef -ne "") {
        git -C $ComfyDir checkout $ComfyUIRef
        if ($LASTEXITCODE -ne 0) { throw "git checkout $ComfyUIRef failed" }
    }
}

if (-not (Test-Path $ComfyPy)) {
    uv venv --python 3.12 $ComfyVenv
    if ($LASTEXITCODE -ne 0) { throw "uv venv for ComfyUI failed" }
}

Write-Host "  - PyTorch XPU from $TorchIndexUrl"
uv pip install --python $ComfyPy torch torchvision torchaudio --index-url $TorchIndexUrl
if ($LASTEXITCODE -ne 0) { throw "PyTorch XPU install failed" }

Write-Host "  - ComfyUI requirements (torch lines filtered out to keep the XPU build)"
$Req = Join-Path $ComfyDir "requirements.txt"
$Filtered = Join-Path $env:TEMP "comfyui-requirements-no-torch.txt"
Get-Content $Req | Where-Object { $_ -notmatch '^\s*(torch|torchvision|torchaudio)\b' } |
    Set-Content -Encoding utf8 $Filtered
uv pip install --python $ComfyPy -r $Filtered
if ($LASTEXITCODE -ne 0) { throw "ComfyUI requirements install failed" }

Write-Host "  - ComfyUI-GGUF custom node"
$GgufDir = Join-Path $ComfyDir "custom_nodes\ComfyUI-GGUF"
if (-not (Test-Path (Join-Path $GgufDir ".git"))) {
    git clone https://github.com/city96/ComfyUI-GGUF.git $GgufDir
    if ($LASTEXITCODE -ne 0) { throw "git clone ComfyUI-GGUF failed" }
}
$GgufReq = Join-Path $GgufDir "requirements.txt"
if (Test-Path $GgufReq) {
    uv pip install --python $ComfyPy -r $GgufReq
    if ($LASTEXITCODE -ne 0) { throw "ComfyUI-GGUF requirements install failed" }
}

$ModelsRoot = $env:DRAMA_MODELS_ROOT
if (-not $ModelsRoot) { throw "Set DRAMA_MODELS_ROOT in .env (see .env.example)" }
Write-Host "  - extra_model_paths.yaml -> $ModelsRoot"
$template = Get-Content -LiteralPath (Join-Path $Root "config\comfyui_extra_model_paths.yaml") -Raw
$template.Replace('${DRAMA_MODELS_ROOT}', $ModelsRoot) |
  Set-Content -LiteralPath (Join-Path $ComfyDir "extra_model_paths.yaml") -Encoding utf8

if ($WithControlNetAux) {
    $AuxDir = Join-Path $ComfyDir "custom_nodes\comfyui_controlnet_aux"
    $AuxRef = "c2655d2970d810d8a3d71deed204cdf416b66132"
    if (-not (Test-Path -LiteralPath $AuxDir)) {
        git clone --no-checkout https://github.com/Fannovel16/comfyui_controlnet_aux.git $AuxDir
        if ($LASTEXITCODE -ne 0) { throw "ControlNet Aux clone failed" }
        git -C $AuxDir checkout --detach $AuxRef
        if ($LASTEXITCODE -ne 0) { throw "ControlNet Aux checkout failed" }
    }
    $AuxFiltered = New-TemporaryFile
    try {
        # Keep the installed XPU wheel set and use CPU ONNX for DWPose.
        Get-Content -LiteralPath (Join-Path $AuxDir "requirements.txt") |
          Where-Object { $_ -notmatch '^\s*(torch|torchvision|onnxruntime-gpu)([\s<>=!~;\[]|$)' } |
          Set-Content -Encoding ascii -LiteralPath $AuxFiltered.FullName
        Add-Content -LiteralPath $AuxFiltered.FullName -Value "onnxruntime"
        uv pip install --python $ComfyPy -r $AuxFiltered.FullName
        if ($LASTEXITCODE -ne 0) { throw "ControlNet Aux requirements install failed" }
    } finally {
        Remove-Item -LiteralPath $AuxFiltered.FullName
    }
    $AuxConfig = Join-Path $AuxDir "config.yaml"
    if (-not (Test-Path -LiteralPath $AuxConfig)) {
        $AuxCache = (Join-Path $ModelsRoot "annotators").Replace('\', '/')
        $AuxCacheYaml = ConvertTo-Json -InputObject $AuxCache -Compress
        [IO.File]::WriteAllLines($AuxConfig, [string[]]@(
            "annotator_ckpts_path: $AuxCacheYaml",
            'custom_temp_path: null',
            'USE_SYMLINKS: false',
            'EP_list: ["CPUExecutionProvider"]'
        ), [Text.UTF8Encoding]::new($false))
    }
}

Write-Host "[4/4] Probe PyTorch XPU"
& $ComfyPy -c "import torch; print('torch', torch.__version__); print('xpu_available', torch.xpu.is_available()); print('device_count', torch.xpu.device_count()); [print('device', i, torch.xpu.get_device_name(i)) for i in range(torch.xpu.device_count())]"
if ($LASTEXITCODE -ne 0) { throw "PyTorch XPU probe failed" }

Write-Host "Setup complete. Next: scripts\doctor.ps1"
