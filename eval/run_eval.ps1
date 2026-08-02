# Loads OPENAI_API_KEY from ../.env into the process environment and runs the
# RAGAS scorer. The key stays in .env — gitignored, never committed, never passed
# on the command line where it would land in shell history.
#
#   .\eval\run_eval.ps1                      # score all three pipelines
#   .\eval\run_eval.ps1 naive hybrid         # score a subset

param([Parameter(ValueFromRemainingArguments = $true)][string[]]$Pipelines)

$root = Split-Path -Parent $PSScriptRoot
$envFile = Join-Path $root '.env'
if (-not (Test-Path $envFile)) { throw "no .env at $envFile" }

$line = Get-Content $envFile | Select-String '^OPENAI_API_KEY='
if (-not $line) { throw 'OPENAI_API_KEY is not in .env' }

# Overwrite, do not fall back. This machine carries an unrelated user-level
# OPENAI_API_KEY from another project; without this assignment the harness would
# silently bill that key instead of the one dedicated to evaluation. The marker
# below is what ragas_eval.py checks before it will run at all.
$env:OPENAI_API_KEY = ($line.ToString() -split '=', 2)[1].Trim()
$env:RAG_ENGINE_EVAL_KEY_SOURCE = 'dotenv'

& (Join-Path $PSScriptRoot '.venv\Scripts\python.exe') (Join-Path $PSScriptRoot 'ragas_eval.py') @Pipelines
