param([Parameter(Mandatory)]$Session, [Parameter(Mandatory)]$Receipt)
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$file = Join-Path $root 'evaluation/phase3b.json'
$dataset = Get-Content -Raw -Encoding UTF8 -LiteralPath $file | ConvertFrom-Json
if ($dataset.commit -cne $Receipt.sha) { throw 'This evaluation requires the frozen demo commit.' }
$repo = "http://127.0.0.1:8000/api/v1/repositories/$($Receipt.repository_id)"
$details = Invoke-RestMethod -Uri $repo -WebSession $Session
if ($details.name -cne $dataset.repository) { throw 'Demo repository mismatch.' }
$endpoint = "$repo/versions/$($Receipt.version_id)/symbols/hybrid"
$latencies = @{ hybrid=@(); reranked=@() }
$wins = @{ hybrid=0; reranked=0 }

function Read-Ranking($query, $mode) {
    $flag = if ($mode -eq 'reranked') { 'true' } else { 'false' }
    $timer = [Diagnostics.Stopwatch]::StartNew()
    $result = Invoke-RestMethod -WebSession $Session -Uri ("${endpoint}?q=$query&depth=20&limit=50&rerank=$flag")
    $timer.Stop()
    $status = if ($mode -eq 'reranked') { 'applied' } else { 'disabled' }
    if ($result.sha -cne $dataset.commit -or $result.reranker -ne $status -or $result.fallback) {
        throw "Incomplete comparison. Mode $mode, reranker $($result.reranker), fallback $($result.fallback)."
    }
    return @{ hits=$result.hits; ms=$timer.Elapsed.TotalMilliseconds }
}

function Percentile($values, $fraction) {
    $sorted = @($values | Sort-Object)
    return $sorted[[int][Math]::Ceiling($fraction * $sorted.Count)-1]
}

Write-Output ("Frozen cases SHA256 {0} | commit {1}" -f (Get-FileHash -LiteralPath $file).Hash,$dataset.commit)
foreach ($case in $dataset.cases) {
    $query = [Uri]::EscapeDataString($case.query)
    $reference = @{}
    $times = @{ hybrid=@(); reranked=@() }
    foreach ($mode in 'hybrid','reranked') { $reference[$mode] = (Read-Ranking $query $mode).hits }
    for ($i=0; $i -lt 7; $i++) {
        $order = if ($i % 2) { 'reranked','hybrid' } else { 'hybrid','reranked' }
        foreach ($mode in $order) {
            $run = Read-Ranking $query $mode
            if (($run.hits.symbol_id -join ',') -ne ($reference[$mode].symbol_id -join ',')) {
                throw "Unstable $mode ordering for $($case.query)"
            }
            $times[$mode] += $run.ms
            $latencies[$mode] += $run.ms
        }
    }
    $old = @{}
    foreach ($hit in $reference.hybrid) { $old[$hit.symbol_id] = $hit }
    if ($reference.reranked.Count -ne $old.Count) { throw 'Candidate count changed.' }
    foreach ($hit in $reference.reranked) {
        if ($old[$hit.symbol_id].github_url -cne $hit.github_url -or $old[$hit.symbol_id].snippet -cne $hit.snippet) {
            throw 'Candidate evidence changed.'
        }
    }
    Write-Output "$($case.query) | expected $($case.expected) | $($case.path):$($case.lines -join '-')"
    foreach ($mode in 'hybrid','reranked') {
        $hits = $reference[$mode]
        $target = $hits | Where-Object { $_.name -ceq $case.expected -and $_.path -ceq $case.path }
        $rank = if ($target) { $target.rank } else { 'absent' }
        if ($rank -eq 1) { $wins[$mode]++ }
        $score = if ($mode -eq 'hybrid') { 'rrf' } else { 'rerank_score' }
        $ties = @()
        for ($j=1; $j -lt $hits.Count; $j++) {
            if ($hits[$j].$score -eq $hits[$j-1].$score) { $ties += "$($hits[$j-1].name)=$($hits[$j].name)" }
        }
        $tieText = if ($ties.Count) { $ties -join ',' } else { 'none' }
        Write-Output ("  {0}: rank={1} first={2} warm median={3:F2} ms score ties={4}" -f $mode,$rank,$hits[0].name,(Percentile $times[$mode] 0.5),$tieText)
    }
}
foreach ($mode in 'hybrid','reranked') {
    Write-Output ("{0}: top-1 {1}/{2}, warm n={3}, median={4:F2} ms, p95={5:F2} ms" -f $mode,$wins[$mode],$dataset.cases.Count,$latencies[$mode].Count,(Percentile $latencies[$mode] 0.5),(Percentile $latencies[$mode] 0.95))
}
