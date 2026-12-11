# Isolated CPU llama-server instance for the Unlimited-SVG POC (port 8091).
# Who starts, who stops: kill this process when the POC finishes; 8080 stays free.
param(
    [string]$AiHome = $env:DRAMA_AI_HOME,
    [string]$Root = ""
)
$ErrorActionPreference = "Stop"
if (-not $AiHome) { throw "Set DRAMA_AI_HOME or pass -AiHome" }
if (-not $Root) { $Root = Join-Path $AiHome "poc\20261204-model-trials" }
$Model = Join-Path $Root "models\svg\Unlimited-SVG-Q8_0.gguf"
$Mmproj = Join-Path $Root "models\svg\mmproj-Unlimited-SVG-F16.gguf"
$LlamaServer = Join-Path $AiHome "bin\llama-server.exe"
& $LlamaServer -m $Model --mmproj $Mmproj --no-mmproj-offload `
    --host 127.0.0.1 --port 8091 -ngl 0 -c 32768 --parallel 1 -fa on `
    --alias unlimited-svg --jinja
