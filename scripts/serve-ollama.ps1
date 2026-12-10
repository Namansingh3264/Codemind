$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$exe = Join-Path $root '.local\ollama\ollama.exe'
if (!(Test-Path -LiteralPath $exe)) { throw 'Provision the approved portable Ollama runtime first. See README.md.' }
$env:OLLAMA_MODELS = Join-Path $root '.local\ollama-models'
$env:OLLAMA_HOST = '127.0.0.1:11434'
$env:OLLAMA_NO_CLOUD = '1'
$env:OLLAMA_NUM_PARALLEL = '1'
$env:OLLAMA_MAX_LOADED_MODELS = '1'
$env:OLLAMA_CONTEXT_LENGTH = '1024'
& $exe serve
exit $LASTEXITCODE

