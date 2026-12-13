<# Run one isolated research operation; never switch an active release. #>
[CmdletBinding()]
param(
    [ValidateSet('Search', 'Index', 'Probe', 'Check')]
    [string]$Stage = 'Search',
    [ValidateSet('cai_xanh', 'xa_lach', 'rau_muong', 'ngo', 'cai_cuc')]
    [string]$Crop = 'rau_muong',
    [string]$Question,
    [switch]$Rerank,
    [switch]$DevelopmentSmoke
)
$ErrorActionPreference = 'Stop'
$taskRoot = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$taskOut = Join-Path $taskRoot '.runtime\canonical_retrieval\review_complete'
$taskReport = Join-Path $taskRoot 'reports\agricultural_canonical'
if (!(Test-Path (Join-Path $taskOut 'chunking_embedding_result.json'))) {
    throw 'Missing completed E5 worker output; no embedding is started by this wrapper.'
}
$taskImage = docker inspect --format '{{.Image}}' agro-weather-backend-1
if ($LASTEXITCODE -ne 0) { throw 'Docker inspection failed. Start Docker Desktop and check access.' }
$taskMountJson = docker inspect --format '{{json .Mounts}}' agro-weather-backend-1
if ($LASTEXITCODE -ne 0) { throw 'Cannot inspect existing model-cache mount.' }
$taskMounts = ConvertFrom-Json -InputObject ($taskMountJson -join "`n")
$taskCache = $null
foreach ($taskMount in $taskMounts) {
    if ($taskMount.Destination -eq '/home/app/.cache/huggingface') {
        $taskCache = $taskMount.Name
    }
}
if (!$taskCache) { throw 'Existing Hugging Face cache volume not found.' }
$taskRelativeOut = '.runtime/canonical_retrieval/review_complete'
$taskRevision = '953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e'
$taskSnapshot = "$taskRelativeOut/model_cache/models--BAAI--bge-reranker-v2-m3/snapshots/$taskRevision"
$taskNetwork = if ($Stage -eq 'Probe') { 'none' } else { 'agro-weather_default' }
$taskDockerArgs = @(
    'run', '--rm', '--pull', 'never', '--network', $taskNetwork,
    '--cpus', '4', '--memory', '6g', '--memory-swap', '6g',
    '--env', 'PYTHONDONTWRITEBYTECODE=1', '--env', 'HF_HUB_OFFLINE=1',
    '--env', 'TRANSFORMERS_OFFLINE=1', '--env', 'TOKENIZERS_PARALLELISM=false',
    '--mount', "type=bind,source=$taskRoot,target=/work,readonly",
    '--mount', "type=bind,source=$taskOut,target=/work/$taskRelativeOut",
    '--mount', "type=bind,source=$taskReport,target=/work/reports/agricultural_canonical",
    '--mount', "type=volume,source=$taskCache,target=/home/app/.cache/huggingface,readonly",
    '--workdir', '/work', '--entrypoint', 'python', $taskImage.Trim(),
    '-X', 'utf8', '-m', 'pipelines.knowledge.canonical_retrieval'
)
$taskCommand = switch ($Stage) {
    'Search' { 'search-worker' }
    'Index' { 'index-evaluation' }
    'Probe' { 'probe-reranker' }
    'Check' { 'evaluate-worker' }
}
$taskDockerArgs += @($taskCommand, '--out', $taskRelativeOut, '--qdrant-url', 'http://qdrant:6333')
if ($Stage -ne 'Index') { $taskDockerArgs += '--allow-model-execution' }
if ($Stage -eq 'Search') {
    if (!$Question) { throw 'Supply -Question and -Crop for a single source-context search.' }
    $taskDockerArgs += @('--question', $Question, '--crop', $Crop)
}
if ($Stage -eq 'Check') {
    $taskDockerArgs += @('--evaluation-profile', 'pipeline')
    if ($DevelopmentSmoke) { $taskDockerArgs += '--development-smoke' }
}
if ($Stage -eq 'Probe' -or $Rerank) {
    if (!(Test-Path (Join-Path $taskOut 'reranker_model_proof.json'))) {
        throw 'Acquire the pinned model first: python -m pipelines.knowledge.canonical_retrieval acquire-reranker --out .runtime/canonical_retrieval/review_complete --allow-model-download'
    }
    $taskDockerArgs += @('--reranker-model-path', $taskSnapshot,
                         '--reranker-proof', "$taskRelativeOut/reranker_model_proof.json")
}
& docker @taskDockerArgs
if ($LASTEXITCODE -ne 0) { throw "RAG $Stage failed (exit $LASTEXITCODE). See the actual error above." }
