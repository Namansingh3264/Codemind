$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$cred = Import-Clixml (Join-Path $root '.local/demo-account.xml')
$receipt = Get-Content (Join-Path $root '.local/phase1-receipt.json') -Raw | ConvertFrom-Json
$session = New-Object Microsoft.PowerShell.Commands.WebRequestSession
$api = 'http://127.0.0.1:8000/api/v1'
$ollama = 'http://127.0.0.1:11434/api'
$model = 'qwen2.5-coder:0.5b'
function Send-Local($url,$data) {
    Invoke-RestMethod $url -Method Post -WebSession $session -Headers @{'X-CodeMind-Request'='1'} -ContentType 'application/json' -Body ($data | ConvertTo-Json -Depth 6 -Compress) -TimeoutSec 90
}
$null = Send-Local "$api/auth/login" @{email=$cred.UserName; password=$cred.GetNetworkCredential().Password}
$base = "$api/repositories/$($receipt.repository_id)/versions/$($receipt.version_id)"
$null = Send-Local "$ollama/generate" @{model=$model;keep_alive=0}
$cases = @(
    @('cold','Which function checks whether a value is an ordinary JavaScript object?'),
    @('warm','Which function checks whether a value is an ordinary JavaScript object?'),
    @('cold','How many iterations does runLoop perform per input?'),
    @('warm','How many iterations does runLoop perform per input?'),
    @('unsupported','Which SMTP host delivers password resets?')
)
$results = foreach ($case in $cases) {
    if ($case[0] -eq 'warm') {
        $null = Send-Local "$ollama/generate" @{model=$model;keep_alive='1m';options=@{num_ctx=1024;num_gpu=0;num_thread=2}}
    }
    $resident = @((Invoke-RestMethod "$ollama/ps").models | Where-Object name -eq $model).Count -gt 0
    if (($case[0] -eq 'warm') -ne $resident -and $case[0] -ne 'unsupported') {throw "Unexpected residency for $($case[0])"}
    $thread = Send-Local "$base/conversations" @{}
    $timer = [Diagnostics.Stopwatch]::StartNew()
    $stream = Send-Local "$base/conversations/$($thread.id)/messages" @{question=$case[1];request_id=[Guid]::NewGuid().ToString()}
    $timer.Stop()
    $item = (($stream.Trim() -split '\n')[-1] | ConvertFrom-Json).turn
    $cite = $item.citation
    if ($cite) {
        $raw = Invoke-RestMethod "$base/files/$($cite.file_id)?start=$($cite.start)&end=$($cite.end)" -WebSession $session
        foreach ($field in 'path','start','end','snippet','sha','github_url') {
            if ($raw.$field -cne $cite.$field) {throw "Invalid citation $field"}
        }
        if ($cite.sha -cne $receipt.sha) {throw 'Unexpected commit'}
    }
    [pscustomobject]@{mode=$case[0];resident=$resident;question=$case[1];status=$item.status;reason=$item.reason;
        answer=$item.answer;citation=$cite;generation_ms=$item.latency_ms;total_ms=$timer.ElapsedMilliseconds;
        load_ns=$item.load_duration;input_tokens=$item.prompt_eval_count;output_tokens=$item.eval_count}
}
$results | ConvertTo-Json -Depth 7
