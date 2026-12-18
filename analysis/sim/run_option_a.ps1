# Option A run (2026-11-24): full-year history. Run from C:\InternshipUT.
# Stops at the first step that fails (a guard / check raises SystemExit -> exit code 1).
$ErrorActionPreference = 'Stop'
$env:PYTHONIOENCODING = 'utf-8'
$py = '.\.venv\Scripts\python.exe'
$out = 'analysis\sim\out'

function Invoke-Step($title, $script, $stepArgs) {
    Write-Host ""
    Write-Host "==================== $title ====================" -ForegroundColor Cyan
    $t = Get-Date
    & $py $script @stepArgs
    if ($LASTEXITCODE -ne 0) { Write-Host "STOPPED at: $title (exit $LASTEXITCODE)" -ForegroundColor Red; exit 1 }
    Write-Host ("done in {0:n1} min" -f ((Get-Date) - $t).TotalMinutes) -ForegroundColor Green
}

# 1. keep copies of the outputs that will be overwritten (season-only history versions)
Write-Host "==================== 1. copies of the old outputs ====================" -ForegroundColor Cyan
foreach ($pair in @(@('s06_v1_season_history', 's06_*.csv'), @('s09_v2_season_history', 's09_*'),
                     @('s09_v2_season_history', 's09c_summary_split.csv'), @('s09_v2_season_history', 'room_flags.csv'))) {
    $dest = Join-Path $out $pair[0]
    New-Item -ItemType Directory -Force $dest | Out-Null
    Get-ChildItem (Join-Path $out $pair[1]) -File | ForEach-Object {
        Copy-Item $_.FullName $dest
        Write-Host ("  copied {0} -> {1}" -f $_.Name, $pair[0])
    }
}

Invoke-Step '2. s05d full-year history (guard vs s05)' 'analysis\sim\s05d_room_day_history.py' @()
Invoke-Step '3. s06 predictors (check: same scored days and truth)' 'analysis\sim\s06_unused_day_predictability.py' @()
Invoke-Step '4. s09 simulation (about 12 min)' 'analysis\sim\s09_rule_planner.py' @()
Invoke-Step '5. s09c flagged-rooms split' 'analysis\sim\s09c_flagged_rooms_split.py' @()

# 6. the 10 smoke-test answers were built with the old history: delete them and their summary files
Write-Host ""
Write-Host "==================== 6. delete s10 smoke-test outputs ====================" -ForegroundColor Cyan
foreach ($f in @('answers_qwen25.jsonl', 'plans_qwen25.csv', 's10_day_predictions.csv', 's10_summary.csv')) {
    $p = Join-Path $out "s10\$f"
    if (Test-Path $p) { Remove-Item $p -Confirm:$false; Write-Host "  deleted $p" }
}

Invoke-Step '7. s10 --check (prompt diff vs s10a run 2)' 'analysis\sim\s10_llm_planner.py' @('--check')
Write-Host ""
Write-Host "ALL STEPS FINISHED" -ForegroundColor Green
