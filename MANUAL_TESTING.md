# SignalForge manual dashboard checks

Milestone 5 status: **not executed in a real browser**. Browser discovery returned an empty inventory with “The browser access host is unavailable.” HTTP, JavaScript orchestration and static accessibility tests passed; they do not establish rendered layout, real focus behavior, assistive-technology support or mobile usability.

Use this checklist on a machine with a browser. Record browser/version, viewport, zoom, result and any screenshot for each failing case. A passing checklist is not a comprehensive accessibility certification.

## Start an isolated manual workspace

From the repository root, after the README's environment/dependency setup:

```powershell
$env:SIGNALFORGE_DB = Join-Path (Get-Location) 'data\manual-ui.db'
python -m uvicorn signalforge.app:app --host 127.0.0.1 --port 8010 --no-proxy-headers
```

Open **http://127.0.0.1:8010**. This uses a separate database and avoids the normal port/database. If `manual-ui.db` already contains prior manual results, they remain saved; use their presence when checking history. Do not delete the normal research database to obtain an empty state.

Create artificial CSV fixtures in a second terminal in the same repository:

```powershell
@'
import csv
from copy import deepcopy
from pathlib import Path
from signalforge.data import demo_rows

folder = Path('data')
folder.mkdir(exist_ok=True)
rows = demo_rows()
for row in rows:
    row['close'] *= 1.123456
bad = deepcopy(rows)
bad[10]['close'] = 0
for name, values in [('manual-synthetic-valid.csv', rows), ('manual-invalid-price.csv', bad)]:
    with (folder / name).open('w', encoding='utf-8', newline='') as handle:
        writer = csv.DictWriter(handle, fieldnames=['date', 'close'])
        writer.writeheader()
        writer.writerows(values)
(folder / 'manual-too-large.csv').write_text('x' * 1_500_001, encoding='utf-8')
print('Created three artificial test fixtures under data/.')
'@ | python -
```

The fixtures are synthetic. Never present their returns as real market results.

## Desktop workflow (1440 × 900, 100% zoom)

| Action | Expected |
| --- | --- |
| Open the page | Overview explains the local data → signal → delayed simulation → evidence workflow, with no live orders. Initial loading resolves into an actionable ready state. |
| First visit with an empty manual DB | No invented metrics/graph. Dataset prompt explains loading demo or CSV. Research/risk/history empty states are readable. |
| Click Load synthetic demo | Selected data shows its synthetic name, count and observed date range. Symbol becomes `SYNTH`; no backtest is automatically run. |
| Run Trend momentum with defaults | Configuration is disabled while working. Persistent status reports progress. A saved result, equity curve, reports and downloads appear. |
| Inspect the headline and metric guide | Headline return/drawdown/chart are full history; risk ratios use the stated evaluation period. Research report uses matched evaluation metrics. N/A is explained. |
| Change lookback without running | A notice says results still show the saved experiment. The old chart/metrics do not silently change. |
| Run mean reversion and ridge | Each displays the correct saved model/name/data; saved parameters restore on reopening. Ridge training disclosure opens when selected. |
| Expand risk settings, use target 50%, cap 40%, volatility target 10% | New portfolio report shows cash, exposure, shares, costs, P&L and warning meanings. No leverage/live-account implication. |
| Download daily CSV and JSON | Both links are keyboard reachable and download. CSV retains daily columns. JSON includes research and portfolio histories. No data is sent to external services. |

## Comparison and history

1. Click **Compare all three strategies**. Expect three saved runs and identical evaluation dates. Actual costs may differ because turnover differs.
2. Switch comparison period between **Full evaluation** and **Final test segment**. Dates/metrics must match the selected scope. Exploratory-only comparisons show “Not reserved”/N/A for test performance, never invented zeros.
3. Use each **Open** button. The correct experiment and configuration should load. There is no automatic winner selection.
4. Open **Experiments**. Search by name, symbol and dataset. Filter by model; order by newest, oldest and name. Clear filters and confirm counts recover. Search covers the loaded latest 100 runs, not an unlimited server archive.
5. Open an older record that lacks research/portfolio data if one is present. Expect clear legacy explanations and working original CSV/JSON downloads, without automatic recomputation.
6. Delete **only a disposable manual-workspace result** after reading confirmation. Cancellation must preserve it. Confirmed deletion removes the result, retains its dataset, and clears its current chart if selected. A comparison missing a member must say “Incomplete comparison.”
7. Reload. Remaining experiments, comparisons and parameters should persist.

## Import and validation

1. Open **Import CSV**. The dialog has a visible title, explanation and labeled fields. Import `data/manual-synthetic-valid.csv` as **MANUAL-SYNTH · artificial fixture**. Expect 1,000 observations and an updated source summary. Choose an explicit symbol before running.
2. Import the same content again with a different name. Expect content deduplication/reuse of the original stored dataset, not a renamed or duplicated history.
3. Import `manual-invalid-price.csv`. Expect a row-level price error, no added dataset, and an enabled retry button. Fixing the file/name permits resubmission.
4. Import `manual-too-large.csv`. Expect the client size error before import. The dialog remains usable.
5. Try a whitespace-only experiment or dataset name. Expect a useful error and no saved mutation.
6. Set development to 80% and validation to 20%. Expect a persistent error explaining the final-test reserve. Correct to 60%/20% and retry.
7. Set lookback 100 and training window 30, then compare. Expect a training-window explanation before the request.
8. Set maximum position or an active volatility target to 0. Expect a positive-value explanation. A blank volatility target means Off; a 0% position is valid cash-only sizing.
9. Try a comparison with fewer than its required bars. Expect the required/available count and suggested ways to correct it.
10. Enter valid fractional fees/capital/percentage settings. Open the saved experiment and confirm the restored precision remains valid rather than being rejected by an arbitrary HTML step size.

## Keyboard and accessibility

1. Reload and press **Tab**. The skip link becomes visible. **Enter** moves to the main workspace without traversing all navigation.
2. Navigate all four views using **Tab/Shift+Tab/Enter/Space**. The selected navigation item is indicated; the newly selected view's heading receives programmatic focus.
3. Open configuration disclosures using the keyboard. A native-invalid control inside a closed disclosure should open that disclosure so the error can be corrected.
4. Focus **Inspect observation** below a plotted chart. **Arrow keys** move one bar; **Home/End** reach the first/last bar. The readout and guide update with UTC date labels and exact currency values. Confirm the dashed benchmark is distinguishable without relying only on color.
5. Open the equity data disclosure. First/last samples are available as a table; full CSV is downloadable.
6. Tab to wide table scroll regions and use horizontal arrow keys. Headers remain associated with columns. Confirm a visible focus ring on controls, summaries, links and table regions.
7. Open the import dialog: focus starts in Dataset name, Tab remains in the native dialog, **Escape** dismisses it and focus returns to the opener. Verify this behavior in the actual browser; the DOM test double cannot prove it.
8. With a screen reader, check status announcements for loading, save success, chart selection and errors. Check dialog name/description and range value text. Confirm there is no excessive repetitive announcement while hovering the chart.
9. At **200% zoom**, check that text and controls reflow, labels remain visible, and only wide tables need local horizontal scrolling.

## Responsive layout

Use browser device emulation at **390 × 844**, **768 × 1024**, **1024 × 768** and the desktop size above. Repeat core navigation/run/import/export operations.

- Mobile/tablet navigation should show text labels instead of requiring interpretation of unlabeled icons.
- No full-page horizontal scrolling or clipped form controls. Wide tables scroll inside their own focused region.
- On narrow phones metric cards stack; labels and large/negative values remain readable.
- Chart legends, source context, status and downloads remain available. Exact chart values can be inspected with the native range control on touch devices.
- Buttons/inputs are comfortably tappable; mobile numeric input does not unexpectedly zoom because of tiny text.
- Browser-native date/number controls and file pickers may differ; inspect their actual behavior rather than assuming the desktop result carries over.

## Network and recovery

Use browser developer tools while the isolated server is running:

1. In the Network request-blocking panel, block `*127.0.0.1:8010/api/*` and reload. Leave HTML/static assets unblocked so the app itself can render the error. Expect an explicit workspace error. Remove the block and click **Refresh workspace**. This must issue GETs only, not repeat saves. Full-browser Offline mode may prevent the HTML itself loading, so that alone cannot verify the app's error UI.
2. Throttle networking and run an experiment. Double-clicking or pressing Enter twice must not submit duplicate POSTs; configuration stays locked while the request is pending. Navigation remains available.
3. To fail only history GETs while permitting POSTs (URL-only blocking cannot distinguish them), first load the app normally and paste this test wrapper in its DevTools console:

   ```javascript
   window.signalForgeOriginalFetch ??= window.fetch.bind(window);
   window.fetch = (url, options = {}) => {
     if (String(url).endsWith('/api/runs') && (options.method || 'GET') === 'GET') {
       return Promise.reject(new TypeError('Manual history GET failure'));
     }
     return window.signalForgeOriginalFetch(url, options);
   };
   ```

   Run one experiment. A confirmed POST should display and cache its returned result without needing a history GET.
4. With that wrapper still active, compare all strategies. Expect **Comparison saved, but results could not be refreshed**. Restore normal fetch in the console, then click **Refresh workspace** rather than repeating the comparison:

   ```javascript
   window.fetch = window.signalForgeOriginalFetch;
   delete window.signalForgeOriginalFetch;
   ```
5. Interrupt a save so its outcome is unknown. Expect guidance to refresh history before retrying, rather than a false assertion that nothing was saved.
6. Restore normal networking (and the original fetch wrapper if still active), reload and inspect saved history for the actual committed outcome. Reloading also clears the temporary wrapper.

When finished, stop the manual server with **Ctrl+C**. In that terminal, clear the process-local database override if continuing other work:

```powershell
Remove-Item Env:SIGNALFORGE_DB
```

This removes only the terminal environment setting, not any database or saved file. The normal startup remains `python -m signalforge` at port 8000.
