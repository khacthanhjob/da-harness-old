# Power BI project

Uses the reusable harness in `harness/` (see `harness/README.md`). Project settings are in `harness.json`.

- The harness says how to build, the user says what to show. Do not add metrics, comparison periods, targets or conclusions the user has not asked for: ask. Examples in the harness docs are not suggestions.
- If a choice needed for the task is empty in `harness.json` (`periods`, `cardPeriods`, `language`, `lowerIsBetter`...), ask and record the answer there.
- Before creating or changing report pages or visuals, read `harness/design/DESIGN_RULES.md`, then the file named by `designRules` if set; that file wins. Chart titles are complete, self-explanatory and in `language`.
- Use the theme named by `theme`. If it is not set, keep the report's own theme. If the file is missing, ask for it; do not invent a replacement.
- KPI cards: use `python harness/scripts/build_card.py` for the sub-measures (calculation, title, label, color) and the visual. Do not write them by hand. For sub-measures it does not cover (targets, shares) and any other label measure, follow `harness/design/MEASURE_RULES.md`.
- After building or changing a card, run `python harness/scripts/check_card_values.py <Name.Report>` with the report open (`build_card.py --report` does it by itself). Fix K1-K8 before handing over and look at K9: a sub-measure must not contradict its main measure.
- Font sizes, visual sizes and rounded corners: use `python harness/scripts/sync_layout.py <Name.Report>` (preview first, then `--apply`). Do not place them by hand. Run it again after adding a card or a chart.
- Every page with data has a "data updated" line between the filters and the first chart (after `header_rows.py`): `python harness/scripts/update_line.py <Name.Report>`. If `updateLine.lines` is empty, ask which date column tells how recent each data source is.
- Page header: use `python harness/scripts/header_rows.py <Name.Report>` (preview first, then `--apply`) after adding a page or a filter. First row: logo, page title, page navigation on the right; second row: buttons, dropdowns, date filters on the right. Every set of buttons needs a title that says what it filters. Then take a screenshot and check by eye that logo, title and navigation are level; if the logo picture has empty margins, set `header.logoOffset`.
- Tables and matrices: after adding or moving columns, run `python harness/scripts/pair_columns.py <Name.Report>` (preview first, then `--apply`), so that a share or change stands right next to its measure, in the same color.
- After changing a report, run `python harness/scripts/check_report_design.py <.pbix or .Report>` and fix every `ERROR`.
- Before editing `.Report` or `.SemanticModel` files by hand, run `python harness/scripts/backup.py save <folder>`. Harness scripts back up by themselves. To undo: `python harness/scripts/backup.py restore` (preview first, then `--apply`); ask before adding `--force`.
- To see what is in a report, run `python harness/scripts/report_summary.py <.pbix or .Report>` (`--page`, `--field`) instead of reading its files. To see what a session changed, run `python harness/scripts/what_changed.py <Name.Report>`.
- Copy pages, add or change visuals, fields, filters, bookmarks, pictures and interactions with `python harness/scripts/report_tool.py <Name.Report> ...` (preview first, then `--apply`), not by writing JSON; the commands are in `harness/README.md`. Cards, headers and sizes keep their own scripts. Ask before `sanitize`, `delete`, `bulk-delete` or adding `--force`.
- When unsure how a visual or setting is written in the files, read `python harness/scripts/report_tool.py guide <topic>` instead of guessing; for looks, the project's rules win.
- After editing report or model files by hand, run `python harness/scripts/check_structure.py <Name.Report>` before reloading and fix every `ERROR`.
- Before changing the formula of a measure that is in use, run `python harness/scripts/compare_values.py save <Name.Report>` with the report open; afterwards `check` with `--expect` for the measures meant to change, and explain every other difference.
- Before handing over a report, run `python harness/scripts/check_all.py <Name.Report>` (`--live` with the report open) and fix every `ERROR`.
- When numbers look wrong, or after adding a table or relationship, run `python harness/scripts/check_data.py <Name.Report>` with the report open and tell the user what it finds.
- Rename measures, columns, hierarchies and tables only with `python harness/scripts/rename_field.py <Name.Report> --rename <old> <new>` (preview first, then `--apply`), never by find and replace. Then update the `harness.json` settings it lists.
- After adding or moving visuals, run `python harness/scripts/tab_order.py <Name.Report>` (preview first, then `--apply`).
- After changing a report, also run `python harness/scripts/check_links.py <.pbix or .Report>` and fix every `ERROR`; ask before deleting parts it calls unused.
- After editing `.Report` or `.SemanticModel` files yourself, run `python harness/scripts/desktop_bridge.py reload <Name.Report>` (`--model` for the semantic model), then check the pages with its `screenshot` command. Harness scripts reload by themselves. Never add `--discard-unsaved` without asking.
- Do not refresh data unless it is needed: when the user wants the newest data, or after changing a calculated column, a calculated table or a source query. A "Refresh now" bar after a layout, format or measure change is no reason. When needed, make all model edits first, then run `python harness/scripts/desktop_bridge.py refresh <Name.Report>` once; it leaves unsaved work, so ask the user to press Ctrl+S.
- After changing measures, run `python harness/scripts/check_model.py <.pbix> [<other .pbix>]`. Fix every `ERROR`; ask before deleting measures it calls unused.
- Keep `harness/` free of anything specific to this report: put it in `harness.json`.
