# Segment 6 (Windows PowerShell): statistics, tables and figures from the stored 405-run results.
# Writes only to a temporary folder; results/ and figures/ are left untouched.
$Host.UI.RawUI.WindowTitle = "SEG2102 demo segment 6"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$env:PYTHONIOENCODING = "utf-8"
$Pause = 2.5
function Run($cmd) {
    Write-Host -NoNewline "PS $((Get-Location).Path)> " -ForegroundColor Green; Write-Host $cmd -ForegroundColor White
    Start-Sleep -Milliseconds 1200; Invoke-Expression $cmd | Out-Host; Start-Sleep $Pause
}
function Hdr($t) { Write-Host ""; Write-Host "# $t" -ForegroundColor Cyan; Start-Sleep 1.5 }
Clear-Host
Write-Host ("=" * 82) -ForegroundColor Magenta
Write-Host " SEG2102 Group 6 | Segment 6: statistics, tables and figures" -ForegroundColor Magenta
Write-Host " automated demo script: demo/seg6_analysis.ps1   ($(Get-Date -Format 'yyyy-MM-dd HH:mm:ss'))" -ForegroundColor DarkMagenta
Write-Host ("=" * 82) -ForegroundColor Magenta
Start-Sleep 3
Set-Location (Split-Path $PSScriptRoot -Parent)
$T = Join-Path $env:TEMP "seg2102_demo"
Hdr "Re-run the analysis on the stored CSVs (copy in a temporary folder)"
Run 'Remove-Item -Recurse -Force $T -ErrorAction SilentlyContinue; New-Item -ItemType Directory $T | Out-Null; Copy-Item -Recurse results\stage4 $T\res; "copied $((Get-ChildItem $T\res -Recurse -File).Count) files"'
Run 'py scripts/plot_figures.py $T\res $T\figs > $T\analysis.txt; "exit code: $LASTEXITCODE"'
Run 'Get-Content -Encoding UTF8 $T\analysis.txt -TotalCount 11'
Run 'if (Compare-Object (Get-Content -Encoding UTF8 results\stage4\analysis_output.txt) (Get-Content -Encoding UTF8 $T\analysis.txt)) { "DIFFERENT" } else { "analysis output IDENTICAL to results/stage4/analysis_output.txt" }'
Hdr "The regenerated figures are identical to the ones in the report"
Run 'Get-ChildItem $T\figs\*.png | ForEach-Object { $a = (Get-FileHash $_).Hash; $b = (Get-FileHash "figures\$($_.Name)").Hash; "{0,-36} {1}" -f $_.Name, $(if ($a -eq $b) { "same bytes as figures/" } else { "differs" }) }'
Hdr "Tables II-IV exactly as printed in the report"
Run 'py scripts/print_report_tables.py results/stage4'
Write-Host ""; Write-Host "# end of segment" -ForegroundColor Magenta
if ($env:DEMO_MARK) { New-Item -ItemType File -Force $env:DEMO_MARK | Out-Null; while ($true) { Start-Sleep 60 } }
