# Design Sample

A Power BI file that keeps the design patterns of the harness, and the place to try every change to the harness before it is used on a real report. The data is made up and calculated with fixed formulas, so the numbers are the same every time; table and measure names are neutral (`Measure A`, `Group A`).

The data is small on purpose, so that the file opens fast and is light on the computer: 13 months, 4 groups, 3 categories, 4,668 rows. Do not add rows unless a new pattern needs them.

Open `source/Sample Design.pbip`. The first time, Power BI calculates the data itself; if it shows **Refresh now**, press it.

| Page | Patterns |
| --- | --- |
| Overview | A complete page: header, filters, row of cards, trend, ranking, table |
| Charts | Columns with a plan line, grouped columns, donut, 100% bars, scatter |
| Card | 4 tiles in 2 equal rows (L18); 1–3 tiles in one row with sub-metrics on the right; a narrower tile with sub-metrics below (L16) |
| Table | Table with companion columns (L7), matrix with two levels; two low visuals stacked to match a high one (L17) |
| Test | Empty. Try things here and delete them afterwards |

## When Changing the Harness

Run from this folder so that the scripts read the right `harness.json`. If the file is not open yet, open it with `python ..\..\harness\scripts\desktop_bridge.py open "source\Sample Design.pbip"`: Power BI stays in the background and does not take the screen.

1. Apply the change to `source/Sample Design.Report` with the harness scripts. Build new things on the **Test** page first.
2. `python ..\..\harness\scripts\desktop_bridge.py reload "source\Sample Design.Report" --discard-unsaved`. Only for this sample file may unsaved changes be dropped; whoever edits by hand in Power BI presses Ctrl+S first. After a change to the model, add `--model`.
3. `python ..\..\harness\scripts\desktop_bridge.py screenshot "source\Sample Design.Report" .work\shots`, and look at all five pages yourself.
4. `python ..\..\harness\scripts\check_report_design.py "source\Sample Design.Report"`, `check_structure.py`, `check_card_values.py` and `check_empty_space.py` must show no errors or warnings.
5. If a new rule has a new look, add a pattern to the page where it belongs, then clean up the Test page.

`.work/semantic_model.json` is not in git. Create it again with the file open: `python ..\..\harness\scripts\extract_model.py --output .work\semantic_model.json`.
