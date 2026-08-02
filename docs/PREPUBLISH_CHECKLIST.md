# Pre-publication checklist

Run this before pushing the repository to a public remote. Each item is a command or a
one-line check; nothing here changes the repository.

## 1. Secrets

```powershell
# Any tracked file whose name smells like a secret file
git ls-files | Select-String -Pattern "\.env$|\.pem|\.key|secret|token" -CaseSensitive:$false

# Any tracked file whose content smells like a key
git grep -n -E "sk-(proj-)?[A-Za-z0-9_-]{20,}|eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.|AKIA[0-9A-Z]{16}|BEGIN (RSA|OPENSSH|PRIVATE)" -- . ':(exclude).env.example'

# .env must be ignored and untracked
git check-ignore .env
git ls-files .env        # must print nothing

# Secrets must never have been committed
git log --all --oneline -- .env   # must print nothing
```

## 2. Git status

```powershell
git status                    # "working tree clean" (or only the intended files)
git log --oneline -5          # commit history reads intentionally
git remote -v                 # remote configured? (empty is fine before first push)
```

## 3. Large files

```powershell
# Tracked files larger than 1 MB
git ls-files | ForEach-Object {
  $l = (Get-Item $_ -ErrorAction SilentlyContinue).Length
  if ($l -gt 1MB) { "{0:N2} MB  {1}" -f ($l/1MB), $_ }
}

# Total repository weight
git count-objects -vH         # size-pack should stay well under ~50 MB
```

`docs-prueba/` holds the source PDFs on purpose; the run directories under
`evaluation/reports/` hold the benchmark evidence on purpose. Everything else should be
small.

## 4. Broken links

```powershell
# Every relative link in the markdown docs must resolve from its own directory
& ".\\eval\\.venv\\Scripts\\python.exe" -c "
from pathlib import Path
import re
files = [Path('README.md'), Path('docs/RAG_BENCHMARK_REPORT.md'), Path('docs/RESULTS.md'),
         Path('docs/HANDOFF.md'), Path('docs/PREPUBLISH_CHECKLIST.md'),
         Path('evaluation/README.md'), Path('eval/README.md')]
for f in files:
    for m in re.finditer(r'\]\(([^)]+)\)', f.read_text(encoding='utf-8')):
        t = m.group(1)
        if not t.startswith(('http', '#')) and not (f.parent / t.split('#')[0]).resolve().exists():
            print('BROKEN', f, t)
print('link check done')
"
```

## 5. Smoke

```powershell
# Helpers that must still import and self-document
eval\.venv\Scripts\python -m evaluation.metrics.retrieval --help
eval\.venv\Scripts\python -m evaluation.exports.charts --help

# Deterministic retrieval metrics are free to recompute on the published run
eval\.venv\Scripts\python -m evaluation.metrics.retrieval 20260802T142452__benchmark_extended_v2__e21536f
```
