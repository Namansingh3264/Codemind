param([switch]$VerifyGitHub, [switch]$Reindex, [ValidateNotNullOrEmpty()][string]$SymbolName,
      [ValidateNotNullOrEmpty()][string]$Keyword, [switch]$CheckEmpty, [switch]$CompareSemantic, [switch]$CompareHybrid,
      [switch]$CompareReranker)
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$directory = Join-Path $root '.local'
New-Item -Force -ItemType Directory $directory | Out-Null
$accountFile = Join-Path $directory 'demo-account.xml'
$receiptFile = Join-Path $directory 'phase1-receipt.json'
if (($SymbolName -or $Keyword -or $CompareSemantic -or $CompareHybrid -or $CompareReranker) -and (!(Test-Path $receiptFile) -or !(Test-Path $accountFile))) {
    throw 'Set up the Phase 1 demo snapshot and local login first.'
}
$base = 'http://127.0.0.1:8000/api/v1'
$headers = @{ 'X-CodeMind-Request' = '1' }
$session = New-Object Microsoft.PowerShell.Commands.WebRequestSession
function Send-Local($path, $data) {
    Invoke-RestMethod -Method Post -Uri "$base$path" -WebSession $session -Headers $headers -ContentType 'application/json' -Body ($data | ConvertTo-Json -Compress)
}
function Read-Local($path) {
    Invoke-RestMethod -Uri "$base$path" -WebSession $session
}
if (Test-Path -LiteralPath $accountFile) {
    try { $cred = Import-Clixml -LiteralPath $accountFile } catch {
        if ((Get-Content -Raw -LiteralPath $accountFile) -notmatch '</Objs>') {
            Move-Item -LiteralPath $accountFile -Destination ($accountFile + '.incomplete-' + [Guid]::NewGuid())
        } else { throw }
    }
    if ($cred -and $cred -isnot [PSCredential]) {
        Move-Item -LiteralPath $accountFile -Destination ($accountFile + '.incomplete-' + [Guid]::NewGuid())
        $cred = $null
    }
}
if ($cred) {
    $null = Send-Local '/auth/login' @{ email=$cred.UserName; password=$cred.GetNetworkCredential().Password }
} else {
    $password = [Guid]::NewGuid().ToString('N') + [Guid]::NewGuid().ToString('N')
    $email = 'demo-' + [Guid]::NewGuid().ToString('N').Substring(0,8) + '@codemind.local'
    $cred = New-Object PSCredential($email, (ConvertTo-SecureString $password -AsPlainText -Force))
    $temporary = $accountFile + '.' + [Guid]::NewGuid()
    $cred | Export-Clixml -LiteralPath $temporary
    $null = Send-Local '/auth/register' @{ email=$email; password=$password }
    Move-Item -LiteralPath $temporary -Destination $accountFile
}
$repoName = 'sindresorhus/is-plain-obj'
if (!(Test-Path -LiteralPath $receiptFile) -or $Reindex) {
    $result = Send-Local '/repositories' @{ url="https://github.com/$repoName" }
    $repoId = $result.repository_id
    $versionId = $result.version_id
    if ($result.job_id) {
        $deadline = (Get-Date).AddMinutes(4)
        do {
            $job = Read-Local "/repositories/$repoId/jobs/$($result.job_id)"
            if ($job.status -eq 'failed') { throw $job.error }
            if ((Get-Date) -gt $deadline) { throw 'Worker timed out. Inspect the job or restart the worker.' }
            if ($job.status -ne 'ready') { Start-Sleep -Milliseconds 350 }
        } until ($job.status -eq 'ready')
        $versionId = $job.version_id
    }
    $tree = Read-Local "/repositories/$repoId/versions/$versionId/tree"
    $file = $tree | Where-Object path -eq 'index.js' | Select-Object -First 1
    if (!$file) { throw 'Expected index.js in the public snapshot.' }
    $receipt = @{ repository_id=$repoId; version_id=$versionId; file_id=$file.id; sha=$result.sha; file_count=@($tree).Count; start=1; end=4 }
    $receipt | ConvertTo-Json | Set-Content -LiteralPath $receiptFile -Encoding utf8
}
$receipt = Get-Content -Raw -LiteralPath $receiptFile | ConvertFrom-Json
if ($CompareReranker) {
    & (Join-Path $PSScriptRoot 'compare-reranker.ps1') -Session $session -Receipt $receipt
    return
}
if ($CompareHybrid) {
    $endpoint = "/repositories/$($receipt.repository_id)/versions/$($receipt.version_id)/symbols"
    $question = 'Which function checks whether a value is an ordinary JavaScript object?'
    foreach ($term in 'isPlainObject','prototype',$question) {
        $q = [Uri]::EscapeDataString($term)
        $result = Read-Local "$endpoint/hybrid?q=$q&limit=50"
        if ($result.sha -cne $receipt.sha) { throw 'Snapshot SHA mismatch.' }
        Write-Output "$term | $($result.sha)"
        if ($result.fallback) { Write-Output "Lexical fallback: $($result.fallback)" }
        foreach ($hit in ($result.hits | Select-Object -First 3)) {
            $lex = if ($hit.lexical_rank) { $hit.lexical_rank } else { '-' }
            $sem = if ($hit.semantic_rank) { $hit.semantic_rank } else { '-' }
            Write-Output ("#{0} {1} | lexical {2}, semantic {3} | RRF {4:F8} | {5}" -f $hit.rank,$hit.name,$lex,$sem,$hit.rrf,$hit.github_url)
        }
        $target = $result.hits | Where-Object { $_.name -ceq 'isPlainObject' -and $_.path -ceq 'index.js' }
        Write-Output "isPlainObject ranks: lexical=$($target.lexical_rank) semantic=$($target.semantic_rank) hybrid=$($target.rank)"
        if ($term -eq $question) {
            $strict = Read-Local "$endpoint/keyword?q=$q&limit=50"
            $strictTarget = $strict | Where-Object { $_.name -ceq 'isPlainObject' -and $_.path -ceq 'index.js' }
            Write-Output "Lexical candidates: strict=$($strict.Count) partial=$($result.lexical_count); target retrieved: strict=$([bool]$strictTarget) partial=$([bool]$target.lexical_rank)"
        }
    }
    return
}
if ($CompareSemantic) {
    $endpoint = "/repositories/$($receipt.repository_id)/versions/$($receipt.version_id)/symbols"
    $question = 'Which function checks whether a value is an ordinary JavaScript object?'
    $query = [Uri]::EscapeDataString($question)
    $index = Send-Local "$endpoint/semantic/index" @{}
    Write-Output "$question | $($receipt.sha) | new document vectors: $($index.encoded)"
    foreach ($mode in 'keyword','semantic') {
        $clock = [Diagnostics.Stopwatch]::StartNew()
        $hits = Read-Local ("$endpoint/${mode}?q=$query&limit=50")
        $clock.Stop()
        $target = $hits | Where-Object { $_.path -ceq 'index.js' -and $_.name -ceq 'isPlainObject' } | Select-Object -First 1
        $position = if ($target) { "#$($target.rank)" } else { 'absent' }
        Write-Output ("{0}: {1} hits | {2:F2} ms localhost | isPlainObject {3}" -f $mode,$hits.Count,$clock.Elapsed.TotalMilliseconds,$position)
        foreach ($hit in ($hits | Select-Object -First 3)) {
            if ($hit.sha -cne $receipt.sha) { throw 'Snapshot SHA mismatch.' }
            $score = if ($mode -eq 'semantic') { $hit.cosine } else { $hit.bm25 }
            Write-Output ("#{0} {1} | {2:F6} | {3}:{4}-{5}" -f $hit.rank,$hit.name,$score,$hit.path,$hit.start_line,$hit.end_line)
            Write-Output $hit.snippet
            Write-Output $hit.github_url
        }
    }
    return
}
if ($Keyword) {
    $endpoint = "/repositories/$($receipt.repository_id)/versions/$($receipt.version_id)/symbols/keyword"
    $query = [Uri]::EscapeDataString($Keyword)
    $offset = 0
    do {
        $page = Read-Local ("${endpoint}?q=$query&offset=$offset")
        foreach ($hit in $page) {
            if ($hit.sha -cne $receipt.sha) { throw 'Snapshot SHA mismatch.' }
            Write-Output ("#{0} {1} {2} | BM25 {3:G8} | {4}:{5}-{6}" -f $hit.rank,$hit.kind,$hit.name,$hit.bm25,$hit.path,$hit.start_line,$hit.end_line)
            Write-Output $hit.snippet
            Write-Output $hit.github_url
        }
        $offset += $page.Count
    } while ($page.Count -eq 20)
    Write-Output ("{0} matches for {1}" -f $offset,$Keyword)
    if ($CheckEmpty) {
        $empty = Read-Local ("${endpoint}?q=codemindabsentkeyword841")
        if ($empty.Count) { throw 'Unexpected match for the demo negative control.' }
        Write-Output '0 matches for codemindabsentkeyword841'
    }
    return
}
if ($SymbolName) {
    $query = [Uri]::EscapeDataString($SymbolName)
    $endpoint = "/repositories/$($receipt.repository_id)/versions/$($receipt.version_id)/symbols"
    $offset = 0
    do {
        $matchesPage = Read-Local ("${endpoint}?name=$query&offset=$offset")
        foreach ($hit in $matchesPage) {
            if ($hit.sha -cne $receipt.sha) { throw 'Snapshot SHA mismatch.' }
            Write-Output ("{0} {1} | {2}:{3}-{4}" -f $hit.kind,$hit.name,$hit.path,$hit.start_line,$hit.end_line)
            Write-Output $hit.snippet
            Write-Output $hit.github_url
        }
        $offset += $matchesPage.Count
    } while ($matchesPage.Count -eq 20)
    if (!$offset) { Write-Output "No exact match for $SymbolName." }
    return
}
$path = "/repositories/$($receipt.repository_id)/versions/$($receipt.version_id)/files/$($receipt.file_id)?start=$($receipt.start)&end=$($receipt.end)"
$range = Read-Local $path
if ($range.sha -cne $receipt.sha) { throw 'Snapshot SHA mismatch.' }
if ($VerifyGitHub) {
    $raw = "https://raw.githubusercontent.com/$repoName/$($range.sha)/$($range.path)"
    $client = New-Object System.Net.WebClient
    try { $source = [Text.Encoding]::UTF8.GetString($client.DownloadData($raw)) } finally { $client.Dispose() }
    $lines = $source -split '\r?\n'
    $expected = $lines[($range.start-1)..($range.end-1)] -join "`n"
    if ($expected -cne $range.snippet) { throw 'Stored lines differ from pinned GitHub source.' }
    Write-Output 'Independent comparison with pinned GitHub source: MATCH'
}
Write-Output ("{0} files | {1} | {2}:{3}-{4}" -f $receipt.file_count,$range.sha,$range.path,$range.start,$range.end)
Write-Output $range.snippet
Write-Output $range.github_url
