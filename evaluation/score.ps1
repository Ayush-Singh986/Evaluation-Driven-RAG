# Loads OPENAI_API_KEY from ../.env and runs the RAGAS scorer against a run.
#
# The key stays in .env — gitignored, never committed, never passed on the command
# line where it would land in shell history.
#
#   .\evaluation\score.ps1 <run_id>
#   .\evaluation\score.ps1 <run_id> --pipelines naive,hybrid --concurrency 12

param(
    [Parameter(Mandatory = $true, Position = 0)][string]$RunId,
    [Parameter(ValueFromRemainingArguments = $true)][string[]]$Rest
)

$root = Split-Path -Parent $PSScriptRoot
$envFile = Join-Path $root '.env'
if (-not (Test-Path $envFile)) { throw "no .env at $envFile" }

$line = Get-Content $envFile | Select-String '^OPENAI_API_KEY='
if (-not $line) { throw 'OPENAI_API_KEY is not in .env' }

# Overwrite, do not fall back. This machine carries an unrelated user-level
# OPENAI_API_KEY from another project; without this assignment the harness would
# silently bill that key. The marker is what ragas_scorer.py checks before running.
$env:OPENAI_API_KEY = ($line.ToString() -split '=', 2)[1].Trim()
$env:RAG_ENGINE_EVAL_KEY_SOURCE = 'dotenv'

& (Join-Path $root 'eval\.venv\Scripts\python.exe') -m evaluation.metrics.ragas_scorer $RunId @Rest
