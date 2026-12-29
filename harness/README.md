# Power BI Harness

Reusable tools for Power BI projects, built on **[microsoft/powerbi-modeling-mcp](https://github.com/microsoft/powerbi-modeling-mcp)** (`v1.0.1`). It automates *how* a dashboard is built; *what* it shows is up to each project. This folder contains no metrics, business terms or design direction: those choices live in `harness.json`, outside it.

## Add It to a Project

From a checkout of the harness repository:

```powershell
python harness\init_project.py "D:\Project\<project>" --report-name "<report name>"
```

Then, in the project folder:

```powershell
pip install -r harness\requirements.txt
python harness\scripts\report_tool.py install   # optional: tools of others for editing and checking reports; needs Node.js 20
```

This creates `harness/`, `harness.json`, `.mcp.json`, `.claude/settings.json`, `CLAUDE.md` and `source/`. Run the same command again to update `harness/`: your `harness.json`, `CLAUDE.md`, other MCP servers and other hooks are kept, but edits made to the harness's own files are overwritten.

```text
<project>\
├── harness.json        # Settings for this report
├── .mcp.json           # Registers powerbi-modeling-mcp in Claude Code
├── .claude\            # settings.json: checks and backs up what Claude edits
├── CLAUDE.md           # Rules for Claude
├── source\             # .pbix / .pbip files
├── output\             # Generated model JSON, graphs, plans
└── harness\            # This folder, same in every project
```

## `harness.json`

Found from the current folder upwards. Every setting is optional; command-line flags win.

| Setting | Default | Meaning |
| --- | --- | --- |
| `reportName` | `""` | Part of the Power BI Desktop window title. If empty, exactly one report must be open |
| `outputDir` | `"output"` | Where generated files go |
| `measureTable` | `null` | Host table for brand-new origin measures |
| `labelTable` | `null` | Separate table for Label measures |
| `dateColumn` | `null` | e.g. `'Date'[Date]`; detected from the model if `null` |
| `maxDateMeasure` | `null` | Measure with the last data date; required by `--yoy-mode maxdate` |
| `style` | `"modern"` | `modern` or `prefix` |
| `periods` | `[]` | Comparison periods for derived measures. Nothing is assumed: choose them here or with `--periods` |
| `language` | `null` | `vi` or `en`: chart titles and generated card titles. Required for KPI cards |
| `theme` | `null` | Theme file of the project. `null` = keep the theme of the report |
| `themeOverrides` | `null` | JSON with changes that `apply_theme_overrides.py` merges into a theme |
| `designRules` | `null` | The project's own design rules, added to `design/DESIGN_RULES.md` |
| `maxChartsPerPage`, `minTitleWords` | `8`, `4` | Limits of the design checker |
| `autoReload` | `true` | Show changes written by harness scripts in the open Power BI Desktop |
| `autoRefresh` | `false` | Press "Refresh now" after every model reload. Off by default: refresh only when it is needed |
| `refreshButton` | `"Refresh now"` | Text of that button in the language of your Desktop |
| `pageWidth`, `visualGap` | `1920`, `16` | Page width and smallest distance between visuals, in px. The page height is free |
| `headerGap` | `32` | Distance from the title and filters to the first chart or card, in px (rule L8) |
| `companionColumnWidth` | `64` | Width in px of a table column that adds meaning to the measure before it (rule L7) |
| `updateLine` | left, no lines | "Data updated" line of each page (rule D1) |
| `cardPeriods`, `cardColors`, `lowerIsBetter`, `cardRowWidth` | `[]`, green/red/gray, `[]`, `390` | See [KPI Cards](#kpi-cards) |
| `maxEmptySpace` | `0.25` | Largest empty share of the width or height of a chart or table (rule L17) |
| `header`, `fontSizes`, `fontFamily`, `titleFontFamily`, `chartSpace`, `compactCards` | See `scripts/project_config.py` | See [Header, Font Sizes and Visual Sizes](#header-font-sizes-and-visual-sizes) |
| `yoyMode` | `"standard"` | `standard` or `maxdate` |
| `measureTemplates` | `null` | Own copy of `config/measure_templates.json`, for other naming or DAX |
| `factTables` | `[]` | Fact tables not named `fact...` |
| `dynamicMeasureTables` | `[]` | Tables whose measures are all switch/parameter measures |
| `helperMeasures` | `[]` | Technical measures, not KPIs |
| `measureRoles` | `{}` | `{"<measure>": "<role>"}` for measures the graph classifies wrongly. Roles are otherwise read from the formula and format: `origin`, `period_shift`, `diff`, `diff_pct`, `label`, `ratio`, `dynamic`, `helper`, `derived` |

---

## Quick Start

> Run commands from the project folder. Make sure the report named in `harness.json` is open in Power BI Desktop before running live MCP commands.

### 1. List Origin Measures & Coverage Matrix

See every origin measure in the model and which periods and layers (`Diff`, `Diff%`, `Label`) already exist:

```powershell
python harness\scripts\automate_measures.py --list-origins
```

### 2. Preview & Validate Derived Measures + Generate Creation Graph (Safe Dry-Run)

Generates the interactive **Measure Creation Graph** (`output/creation_graph_<origin>.html` & `.mmd`) showing upstream tables/columns, the origin measure, and all planned derived measures in strict topological order (`Step 1` → `Step 4`), and validates every generated DAX expression live via MCP `dax_query_operations(Validate)`:

```powershell
python harness\scripts\automate_measures.py `
  --origin "Measure A" `
  --periods "PY,PM,PD,YoY" `
  --style modern `
  --validate-dax
```

### 3. Apply (Create Measures Atomically in Power BI Desktop via MCP)

Once you've reviewed the creation graph and DAX validation, pass `--apply` to create the measures in Power BI Desktop inside a transaction via `measure_operations(Create)`:

```powershell
python harness\scripts\automate_measures.py `
  --origin "Measure A" `
  --periods "PY,PM,PD,YoY" `
  --style modern `
  --validate-dax `
  --apply
```

> **Important:** After `--apply`, press **Ctrl+S** in Power BI Desktop to save the updated `.pbix` file.

### 4. Supported Options

| Flag | Default | Description |
| --- | --- | --- |
| `--origin` | *(required)* | Exact name of an existing origin measure (or new name when paired with `--origin-dax`) |
| `--origin-dax` | `None` | Create a brand-new origin measure first (Step 0), then derive all variants from it |
| `--periods` | `periods` in `harness.json`; required if empty | Comma-separated: `PY`, `PM`, `PD`, `YoY`, `YoY Full`, `YoY ToDate`, `YTD`, `MTD`, `QTD` |
| `--layers` | `period,diff,diff_pct,label` | Layers to generate (prerequisite layers are auto-included). Also `title`, `color`: see [KPI Cards](#kpi-cards) |
| `--style` | `modern` | `modern` (`Measure A PY`) or `prefix` (`# PY Measure A`) |
| `--pct-mode` | `growth` | `growth` = `DIVIDE(this - vs, ABS(vs))` (recommended) or `ratio` = `DIVIDE(this, vs, 0)` |
| `--yoy-mode` | `standard` | `standard` = `SAMEPERIODLASTYEAR('Date'[Date])` or `maxdate` (only up to the same date last year as `maxDateMeasure`) |
| `--table` | *(auto)* | Host table for created measures (auto-detected from origin measure) |
| `--label-table` | *(same as `--table`)* | Optional separate table for Label measures (e.g. `Label`) |
| `--overwrite` | `False` | Update existing derived measures instead of skipping them |
| `--validate-dax` | `False` | Validate all generated DAX against live Power BI Desktop via MCP |
| `--apply` | `False` | Execute transactional `Create`/`Update` in Power BI Desktop (omit for safe dry-run) |

### Two kinds of year-over-year

| Period | Last year's value | Use it for |
| --- | --- | --- |
| `YoY Full` | The whole selected period | Finished periods, or how much of last year's total has been reached |
| `YoY ToDate` | Only up to the same date as the latest data | Growth while the current period is still running |

Each gets its own value, Diff, Diff % and Label measures, so one report can show both. `YoY ToDate` needs `maxDateMeasure`. It uses the latest date in the whole model, not the last record of the current filter selection: otherwise an item without recent data would be compared with only part of last year.

`YoY` keeps the older single name, calculated according to `yoyMode`.

### 5. Re-extract Model & Rebuild Full Interactive Graph

```powershell
python harness\scripts\extract_model.py --export-tmdl output\tmdl_export
python harness\scripts\build_measure_graph.py --model-json output\semantic_model.json --out-dir output
```

---

## KPI Cards

`build_card.py` creates everything a card needs. For each main measure and each period:

| Group | Layer | Example |
| --- | --- | --- |
| Calculation | `period`, `diff`, `diff_pct` | Last year's value, difference, difference % |
| Display | `title` | `Last year to 11/10/2024:` (one per period, shared by all cards): left side of a row |
| Display | `main` | `1.4bn`, the main number with the same kind of units as its rows (one per main measure; a percentage is shown as it is) |
| Display | `compare` | `1.2bn`, the compared value: right side of a row |
| Display | `change` | `(+0.2bn \| 17.0% ▲)`, difference and rate: right behind the compared value |
| Display | `label` | `17% ▲`, or `–` when there is nothing to compare with. Text, not used on cards: ask for it with `--layers label` |
| Display | `color` | Good, bad or neutral color, always from the same difference as the label |

How the measures are organized, named and calculated: [`design/MEASURE_RULES.md`](design/MEASURE_RULES.md). `main`, `compare` and `change` return **numbers**. Units, sign, rate and arrow come from a dynamic format string (compatibility level 1601 or later), so decimal separators follow the language of the reader. For a measure that is itself a percentage (its format string contains `%`), the difference is in percentage points, e.g. `(+2.5 pp | 12.5% ▲)`.

Create the measures in the open report, then save with Ctrl+S (without `--apply` nothing is written):

```powershell
python harness\scripts\build_card.py --origin "Measure A=Label A" --origin "Measure B=Label B" --validate-dax --apply
```

Then add the card to a page. This needs a `.pbip` project whose report is in PBIR format. If the report is open in Power BI Desktop, the card appears there right away:

```powershell
python harness\scripts\build_card.py --origin "Measure A=Label A" --origin "Measure B=Label B" --model output\semantic_model.json --report "source\<report>.Report" --page "<page>"
```

`output\semantic_model.json` is refreshed at the start of every run against Power BI Desktop, so run `extract_model.py` after `--apply`. Set the place with `--x --y --width --height`. Running again for the same measures updates the card and keeps its place.

A new card takes the arrangement with the least empty space (rule L18): sub-measures to the right of the main number in one line of tiles, else in two equal lines (an even number of tiles, 4 or more), else below the main number. Choose yourself with `--sub-position right|below` and `--lines 1|2`; an existing card changes only when you pass one of them. Sub-measures on the right must stay complete (rule L16): the main number gets just the width it needs, the rows need `cardRowWidth` (390 px), so a tile needs about 585 px. If it is narrower, or too low for all rows, the script keeps them below and says why. A new card is only as wide as its content, unless you give `--width`. `--sub-position below` moves them back. Changing the position also sets the height, unless you give `--height`; move the visuals below the card afterwards if needed.

Settings in `harness.json`: `cardPeriods` (periods on the card), `cardColors` (`good`, `bad`, `neutral`), `lowerIsBetter` (measures where an increase is bad), and `cardRowWidth` (width in px of one whole sub-measure row on the right of the main number).

---

## Header, Font Sizes and Visual Sizes

`sync_layout.py` gives every page of a `.pbip` report (PBIR format) one font size per kind of text, little empty space inside charts, tables and cards, the same rounded corners (rule L12), and equal sizes for visuals whose edges almost line up. The old files are backed up first (see [Backup and Undo](#backup-and-undo)). If the report is open in Power BI Desktop, save it before running with `--apply`; the changes then appear there right away.

```powershell
python harness\scripts\sync_layout.py "source\<report>.Report"          # list the changes
python harness\scripts\sync_layout.py "source\<report>.Report" --apply  # write them
```

| Flag | Description |
| --- | --- |
| `--page "<page>"` | Only this page |
| `--snap <px>` | Align edges up to this far apart (default 4) |

`header_rows.py` gives every page the same header in two rows (rules L9 to L11, L13 and L15): logo, page title and page navigation (right corner) in the first; button filters, dropdowns and date filters (right corner) in the second. Every set of buttons shows its name above it (the title of the visual, or else its column name) and stands apart from the next set. Labels and boxes of all filters line up, and the empty space Power BI leaves around them is taken away (`header.filterInset`, in px). A click on a button filters by that button. With `header.selectAllButton` set to a text such as `"All"`, all buttons look selected while nothing is filtered: a click then takes that button out, and the extra button with that text switches all of them off and on. Missing titles are created; a missing logo or page navigation is copied from another page. All content moves down together and the page grows by the same distance. Set `dateColumn` so that every filter on the date table counts as a date filter. If the logo picture has empty margins, move it with `header.logoOffset` (`{"x": -4, "y": -1}`), then check a screenshot.

```powershell
python harness\scripts\header_rows.py "source\<report>.Report"          # preview
python harness\scripts\header_rows.py "source\<report>.Report" --apply
```

`--page "<page>"` limits it to one page. `--add-filters` also creates the filters of `header.filters` on pages that lack them; they are synced with the other pages, so the numbers on that page can change. Pages narrower than 800 px and hidden pages get no header.

`update_line.py` puts a line such as "Latest data: 12/24/2026 (2 days ago)" on the left of every page with data, in the middle of the gap between the filters and the first chart (rule D1). Run `header_rows.py` first. Declare the date columns of each source in `harness.json`; with several, the oldest last day is shown.

```json
"updateLine": {
  "corner": "left", "width": 320,
  "lines": [
    {"measure": "<Table>.<Measure>", "dates": ["<Table>[<Date column>]"]},
    {"measure": "<Table>.<Measure B>", "dates": ["<Table B>[<Date column>]"], "pages": ["<page>"]}
  ]
}
```

```powershell
python harness\scripts\update_line.py "source\<report>.Report"             # preview
python harness\scripts\update_line.py "source\<report>.Report" --measures  # create the measures, then save and run extract_model.py
python harness\scripts\update_line.py "source\<report>.Report" --apply     # add the line to the pages
```

`header_gap.py` keeps the title and filters clearly apart from the content (rule L8). `header_rows.py` already does this; use this script when only the gap has to change.

```powershell
python harness\scripts\header_gap.py "source\<report>.Report"          # preview
python harness\scripts\header_gap.py "source\<report>.Report" --apply
```

`fit_tables.py` keeps tables and matrices free of a horizontal scroll bar (rule L14). If the columns need more room than the frame has, it sets widths that add up to the frame and lets the headers wrap; tables that fit stay as they are. Widths are estimated, so check a screenshot. A matrix with a field across its columns is only reported.

```powershell
python harness\scripts\fit_tables.py "source\<report>.Report"          # preview
python harness\scripts\fit_tables.py "source\<report>.Report" --apply
python harness\scripts\fit_tables.py "source\<report>.Report" --fill --apply  # also widen the columns of tables that are mostly empty
```

`check_empty_space.py` finds charts and tables that leave more than `maxEmptySpace` of their frame empty (rule L17). How full a visual is depends on the data, so it measures pictures of the pages in the open Power BI Desktop, which stays in the background. It changes nothing and says for every visual what helps, such as how many px lower the frame can be:

```powershell
python harness\scripts\check_empty_space.py "source\<report>.Report" --page "<page>"
```

`pair_columns.py` handles tables and matrices (rule L7). A percentage calculated only from the measure right before it, such as its share of the total or its change (a measure that returns a date may help to choose the period), becomes narrow and left-aligned next to that measure, and shares its background color scale. It reads `output/semantic_model.json`, so run `extract_model.py` first.

```powershell
python harness\scripts\pair_columns.py "source\<report>.Report"          # list the columns
python harness\scripts\pair_columns.py "source\<report>.Report" --apply  # write them
```

```json
"header": {
  "x": 24, "y": 12, "height": 52, "filterHeight": 64, "buttonHeight": 92, "navigationTabWidth": 140,
  "logo": {"path": "assets/logo.png", "width": 126, "height": 49},
  "updateMeasures": ["<Table>.<Measure>"],
  "filters": [{"field": "<Table>.<Column>", "label": "<label>"}]
},
"fontSizes": {"chartTitle": 14, "cardValue": 24},
"chartSpace": {"barGap": null},
"titleFontFamily": "<font for titles and labels>",
"fontFamily": "<font for numbers and everything else>"
```

Subtitles of charts are turned off; `"chartSubtitles": true` keeps them. Corners follow the theme: `cornerRadius` has `panel` (charts, tables, cards; default `"theme"`), `control` (buttons, page navigation) and `input` (dropdowns); the last two default to `"auto"`, 60% and 40% of the panel. Give a number to set px yourself. `null` in `fontSizes`, `chartSpace` or `cornerRadius` leaves that property alone; `"compactCards": false` leaves cards alone.

Leave `logo` out when a page already has one, or when the page background contains it. All settings and defaults are in `scripts/project_config.py`.

---

## Report Design Rules

[`design/DESIGN_RULES.md`](design/DESIGN_RULES.md) covers how to present: theme, chart titles, layout and chart choice. Add the project's own rules in the file named by `designRules`; they win. The checker compares the fonts and sizes a visual really shows, including those from the theme, with these settings. Check a `.pbix` or a PBIR `.Report` folder against it (Python only, Power BI Desktop not needed):

```powershell
python harness\scripts\check_report_design.py "source\<report>.pbix"
```

`check_contrast.py` finds text that is hard to read on its background: a ratio below 4.5 (WCAG), or below 3 for large text. It knows the colors of the theme and those that measures and color scales can give. It changes nothing, and counts what it cannot judge, such as text on a picture; `--all` lists those.

```powershell
python harness\scripts\check_contrast.py "source\<report>.Report" --page "<page>"
```

---

## Backup and Undo

Every script that writes a report or theme first keeps the old files in `backups` of `outputDir`, and prints the command that brings them back. The latest 50 backups are kept, outside git. Measures created in an open Power BI Desktop are not covered.

```powershell
python harness\scripts\backup.py save "source\<report>.Report"  # before editing files by hand
python harness\scripts\backup.py list
python harness\scripts\backup.py diff                           # what changed since the latest backup
python harness\scripts\backup.py restore                        # preview; add --apply to write
```

`diff` and `restore` take the id from `list`; without one they use the latest backup that is not restored yet. If a file was changed again after the backup, nothing is restored unless you add `--force`. A restore can be undone too.

---

## Working on an Existing Report

`rename_field.py` renames a measure, column, hierarchy or table everywhere at once: model, formulas, relationships, visuals, filters, bookmarks and measures of the report. It needs a `.pbip` project with a PBIR report and a TMDL model.

```powershell
python harness\scripts\rename_field.py "source\<report>.Report" --rename "[Measure A]" "Measure B"          # preview
python harness\scripts\rename_field.py "source\<report>.Report" --rename "Table A[Column A]" "Column B" --rename "Table A" "Table B" --apply
```

Whole names only, so `[Measure A PY]` stays when `[Measure A]` changes. It writes nothing if a link would break, or if a name in a formula can mean two things. Titles, names in the data source and other reports on the same model stay as they are; settings in `harness.json` that use the old name are listed for you to change.

`tab_order.py` makes the Tab key follow the reading order: row by row, left to right, backgrounds last. The scripts that add a card, header or update line already do this for their page.

```powershell
python harness\scripts\tab_order.py "source\<report>.Report"  # preview; add --apply to write
```

`check_links.py` finds links that lead nowhere and parts that nothing uses. It reads a `.pbix` or a `.Report` folder and never deletes anything.

```powershell
python harness\scripts\check_links.py "source\<report>.Report" --all
```

| Code | Finds |
| --- | --- |
| R1 | Visuals or active filters that use a table, column or measure the model does not have |
| R2 | Buttons, tooltips or drillthrough to a page or bookmark that is gone |
| R3 | Bookmarks used by a button whose page or visuals are gone |
| S1, S2 | Leftovers that name missing fields, pages or visuals but break nothing |
| U1–U4 | Unused custom visuals; hidden visuals that no bookmark shows; formatting of removed fields; unused pictures |
| P1–P5 | Tooltip and drillthrough pages that are not hidden; a report that opens on a hidden page; empty pages; two visuals that show the same; "Show items with no data" |

R is `ERROR`, S and U are `WARN`. "Unused" only means nothing in this report uses it: ask before removing.

`time_visuals.py` measures the query of every visual in the open Power BI Desktop, slowest first, with an empty cache. The filters of the report and the drawing time are not included, so use it to compare visuals. `--detail` splits the time of each query into calculating formulas and reading data. `--dax` only prints the queries and needs no Power BI Desktop.

```powershell
python harness\scripts\time_visuals.py "source\<report>.Report" --page "<page>"
```

---

## Reading, Editing and Checking a Report

For a `.pbip` project with a PBIR report; `report_summary.py` also reads a `.pbix`.

```powershell
python harness\scripts\report_summary.py "source\<report>.Report" --page "<page>"    # what is on it, a line per visual
python harness\scripts\report_summary.py "source\<report>.Report" --field "Measure A" # where a field is used
python harness\scripts\report_summary.py "source\<report>.Report" --unused-columns   # name all reports of the model
python harness\scripts\what_changed.py "source\<report>.Report"                      # since the last commit, in words
python harness\scripts\what_changed.py "source\<report>.Report" --live               # is the open model the one in the files?
python harness\scripts\check_structure.py "source\<report>.Report"                   # new structure errors since the last commit
```

`check_structure.py` runs Microsoft's report validator, and checks the TMDL files itself: names that exist twice (T1), formulas and relationships that name something missing (T2), passwords written in a query (T3), descriptions on relationships (T4). It also lets the bundled modeling server read the model, which finds whatever else would keep Power BI from opening it (T5), and looks for missing or undeclared pictures and themes (FILE), page folders that Power BI skips and paths that are too long for Windows (NAME), and data or personal settings that ended up in git (DATA). The validator also objects to things that work in Desktop, so only problems that are new since the last commit count; `--all` shows the rest.

`python harness\scripts\check_all.py "source\<report>.Report"` runs every check that works on files at once, with a summary at the end; `--live` adds those that ask the open report.

### Editing with `report_tool.py`

It lets the tools below work on a copy of the project. Then it shows what changed, checks links and structure, and with `--apply` backs up and writes the result. Nothing is written if something would break.

```powershell
python harness\scripts\report_tool.py "source\<report>.Report" --apply edit copy-page "Page A" "Page B"
python harness\scripts\report_tool.py "source\<report>.Report" pbi visual add --page "Page A" --type line_chart -n chart1 --x 24 --y 200 --width 600 --height 300 then pbi visual bind chart1 --page "Page A" --category "Date[Day]" --value "Table A[Measure A]"
```

`then` joins steps that only make sense together. `<command> --help` shows the options.

| To do | Command |
| --- | --- |
| Copy or rename a page, copy a visual to another page | `edit copy-page`, `rename-page`, `copy-visual` |
| Show another measure or column in one visual, a page or the whole report; repair visuals whose measure is gone | `edit swap-field` |
| Give visuals the look of another one, line them up, space them evenly | `edit copy-format`, `align`, `distribute` |
| Bring a visual to the front or back; add a picture | `edit order`, `add-image` |
| Many steps at once from a file, one command per line | `steps <file.txt>` |
| Add, fill, move, resize or delete visuals, one or all of a type | `pbi visual add`, `bind`, `update`, `delete`, `bulk-bind`, `bulk-update`, `bulk-delete`, `where` |
| Calculations inside a visual | `pbi visual calc-add`, `calc-list`, `calc-delete` |
| Filters: fixed values, top N, last N days or months | `pbi filters add-categorical`, `add-topn`, `add-relative-date`, `remove` |
| Clear chosen values from filters and slicers | `pbir-utils clear-filters` |
| Bookmarks that show and hide visuals | `pbi bookmarks add`, `set-visibility`, `delete` |
| Colors that follow the data | `pbi format` |
| Add, hide, show or delete pages; their order; the first page | `pbi report add-page`, `set-visibility`, `delete-page`; `pbir-utils set-page-order`, `set-active-page` |
| Stop visuals from filtering each other | `pbir-utils disable-interactions` |
| Clean up: unused bookmarks, custom visuals and report measures, hidden visuals, empty pages, old search text | `pbir-utils sanitize --actions <action ...>` |
| The project's own rules | `pbir-utils validate` with a `pbir-rules.yaml` |
| Another theme file; name the file like the `name` in it | `pbir-utils set-theme --theme-file <file.json>` with a full path |
| Lists as CSV | `pbir-utils extract-metadata <file.csv>` with a full path |
| Roles of a visual type, names of formatting properties | `ms catalog describe <type>`, `ms formatting search <type> <text>` |
| How a table, slicer, card, bookmark, conditional format ... is written in the files | `report_tool.py guide` lists the topics, `report_tool.py guide <topic>` shows one (Microsoft's text, fetched once, checked by checksum) |
| See the layout without Power BI Desktop | `wireframe <file.html> --page "<page>"` |

The tools are [pbi-cli](https://github.com/MinaSaad1/pbi-cli) and [pbir-utils](https://github.com/akhilannan/pbir-utils) from PyPI and Microsoft's [report authoring CLI](https://www.npmjs.com/package/@microsoft/powerbi-report-authoring-cli) from npm, all under the MIT license, in fixed versions and in their own folders under `harness/tools`. They are installed, not copied into the harness. Commands that open servers or steer Power BI Desktop are left out: `desktop_bridge.py` does that without taking the screen. For models use `powerbi-modeling-mcp`. [SOURCES.md](SOURCES.md) lists, function by function, what was taken from where and what was not.

### Checks around Claude's Own Edits

`init_project.py` adds `harness/hooks/edit_check.py` to `.claude/settings.json` (from `templates/settings.json`), unless it is there already. It runs before and after every file that Claude Code edits by hand in a `.Report` or `.SemanticModel` folder. Before: the old file goes into one backup per session. After: Claude is told about structure errors that the session has added to that file. It never blocks an edit. Remove the two entries to switch it off.

### Numbers and Data

With the report open in Power BI Desktop:

```powershell
python harness\scripts\compare_values.py save "source\<report>.Report"     # before changing measures
python harness\scripts\compare_values.py check "source\<report>.Report" --expect "[Measure A]"
python harness\scripts\compare_values.py export "source\<report>.Report"   # numbers of every visual as CSV
python harness\scripts\compare_values.py known "source\<report>.Report" --file known.csv   # against numbers you trust
python harness\scripts\check_data.py "source\<report>.Report"
python harness\scripts\check_data.py "source\<report>.Report" --profile "<table>"
python harness\scripts\check_data.py "source\<report>.Report" --roles   # what every security role sees
```

`compare_values.py` keeps the total of every measure and the numbers in every visual, and later lists what differs. Measures after `--expect`, and those that use them, are meant to change; anything else gives exit code 1. The filters of the report are not applied, and a refresh in between changes numbers too. `known.csv` has the columns `measure`, `filter` (empty or DAX) and `value`.

`check_data.py` finds data that makes numbers wrong without an error: values that the other table of a relationship does not have (D1) or that are empty (D2), missing days in a date table (D3), empty tables (D4) and, with `--deep`, repeated rows (D5). `--profile` lists rows, and per column the different and empty values, the smallest and the largest.

---

## Model Checks and Measure Dictionary

These read a `.pbix` directly, without Power BI Desktop and on any platform. They never change the report.

```powershell
python harness\scripts\check_model.py "source\<report A>.pbix" "source\<report B>.pbix"
```

| Code | Finds |
| --- | --- |
| M1 | Visuals or filters that refer to a measure the model no longer has |
| M2 | Measures with identical formulas |
| M3 | `/` instead of `DIVIDE` |
| M4 | Variables declared but never used |
| M5, M6 | Year-over-year by subtracting 365 days, or calculated two different ways |
| M7 | Measures that nothing in this report uses. Other reports and Excel files are not seen: review before deleting |
| M8 | Measures without a description |
| M9, M10 | Auto date/time tables; bidirectional or many-to-many relationships |
| M11 | A date table with a fixed end date that has passed |
| M12 | Number measures without a format |
| M13, M14 | Inactive relationships that no formula turns on; relationships between columns of different types |
| M15–M18 | `IFERROR`; whole tables filtered in `CALCULATE`; measures that only repeat another one; `TODO` or test functions left behind |
| M19, M20 | Key columns that readers see and that add up; key columns with decimals |
| M21, M22 | Names that start or end with a space; months as text without a column to sort by |
| M23, M24 | Time comparisons without a marked date table; imported tables without a relationship |
| K1 | Card labels not calculated from the main measure and the compared value of their row |
| K2 | Label colors taken from something other than that difference |
| K3 | Change in % that is not divided by the compared value |
| K4 | A compared value that belongs to another measure |
| K5 | A main measure that depends on the label, color or text of its own row |
| K6–K9 | Numbers, arrows, colors or blanks of a row that contradict the main measure (K9, a reminder: two periods with the same compared value). Needs the report open in Power BI Desktop: `python harness\scripts\check_card_values.py <Name.Report>`. `build_card.py --report` runs it by itself |
| C1 | With two or more models: same measure name, different formula |

`ERROR` makes the exit code 1; `WARN` needs a look. `--all` lists every item.

```powershell
python harness\scripts\document_measures.py "source\<report>.pbix"
```

writes `output/measure_dictionary_<report>.md`: description, pages that use it, dependencies and DAX for each measure.

For a `.pbip` project, extract the model first, then name the report folder:

```powershell
python harness\scripts\extract_model.py --tmdl-folder "source\<report>.SemanticModel\definition"
python harness\scripts\check_model.py output\semantic_model.json --report "source\<report>.Report"
```

To get `semantic_model.json` from a `.pbix` without Power BI Desktop:

```powershell
python harness\scripts\extract_model.py --pbix "source\<report>.pbix"
```

---

## Auto-Reload Power BI Desktop (No "Apply external changes" Click)

| How the change is made | What Desktop does |
| --- | --- |
| Live MCP connection (`automate_measures.py --apply`, or the MCP server in `readwrite` mode) | Updates the open model directly; no files change on disk, so nothing to apply. Save with Ctrl+S. |
| Editing PBIP files on disk (`.Report`, `.SemanticModel`) | Shows the external-changes banner. The harness reloads for you, see below. |

Harness scripts that write a report, such as `sync_layout.py --apply` and `build_card.py --report`, apply their changes to the open report themselves. Set `autoReload` to `false` in `harness.json` to turn this off. For edits made any other way, use [`scripts/desktop_bridge.py`](scripts/desktop_bridge.py):

```powershell
python harness\scripts\desktop_bridge.py status                                    # open reports, and whether they have unsaved changes
python harness\scripts\desktop_bridge.py open "source\<report>.pbip"               # open it behind the other windows, and wait until it is ready
python harness\scripts\desktop_bridge.py reload "source\<report>.Report"           # apply what is on disk now
python harness\scripts\desktop_bridge.py refresh "source\<report>.Report"          # only when needed: press "Refresh now" if Desktop shows it, and wait
python harness\scripts\desktop_bridge.py watch "source\<report>.Report"            # apply every later edit, until Ctrl+C
python harness\scripts\desktop_bridge.py screenshot "source\<report>.Report" output\pages  # save each page as an image
```

It needs Windows, Python, a Power BI Desktop version with Desktop Bridge, and a report saved as `.pbip` (**File > Save as**); `.pbix` files are not supported. Nothing has to be installed.

- **Power BI Desktop never takes the screen.** People keep working while the harness runs, so every command leaves Desktop behind the other windows and does not touch the mouse or the focus. Open reports with `open`: a double-click, `Start-Process` or `start` brings Desktop to the front. If Windows cannot start Desktop in the background (the Microsoft Store version, for example), it can show for about a second before it is sent back. Do not control Desktop with mouse clicks, key presses or full-screen screenshots; use `screenshot` here. What only a person can do (Ctrl+S, signing in) is asked of them.
- A reload discards unsaved changes in Desktop, so nothing is reloaded while Desktop reports any. Measures created over a live connection count until you press Ctrl+S.
- Some Desktop builds (2.157.627.0, for example) always report unsaved changes. Add `--discard-unsaved` there, and only when all edits are made on disk.
- Files with invalid JSON are not reloaded until fixed.
- `screenshot` needs the Desktop window open, not minimized. Other windows may cover it. On a page taller than the window it shows only the top part.
- After editing `.SemanticModel` files, add `--model` to `reload`. `watch` does this by itself.
- No script refreshes data by itself. A "Refresh now" bar is no reason to refresh: do it (`refresh`) only when the newest data is needed, or after changing a calculated column, a calculated table or a source query, because those values are old until then. Layout, format and measure changes need no refresh. The mouse and the focus stay where they are; save with Ctrl+S afterwards. `autoRefresh: true` refreshes after every model reload.

[`tools/pbi-auto-reload`](tools/pbi-auto-reload) is the earlier watcher, built on Microsoft's `@microsoft/powerbi-desktop-bridge-cli`. It does the same as `watch` but needs Node.js 20+.

---

## Using `powerbi-modeling-mcp` Directly from an AI Agent

### Claude Code

`.mcp.json` registers the server for this project. Open the project in Claude Code, approve `powerbi-modeling-mcp` when asked, and check it with `/mcp`.

[`scripts/pbi_mcp_launcher.py`](scripts/pbi_mcp_launcher.py) starts the server (`python` must be on `PATH`):

| Platform | Server | Can open |
| --- | --- | --- |
| Windows | Bundled `.exe` | Power BI Desktop (live), TMDL folders |
| Linux / cloud | npm package, same version, via `npx` (needs Node.js) | TMDL folders such as an exported `output/tmdl_export` |

The server starts **read-only**. To let the agent create or change measures, set `PBI_MCP_MODE` before starting Claude Code:

```powershell
$env:PBI_MCP_MODE = "readwrite"
claude
```

`.mcp.json` passes `--accepteula`, which accepts Microsoft's license terms for the server.

### Other MCP clients (`mcp_config.json`)

If you also want your IDE / AI agent to call `powerbi-modeling-mcp` tools directly as a native MCP server:

```json
{
  "mcpServers": {
    "powerbi-modeling-mcp": {
      "command": "D:\\Project\\<project>\\harness\\tools\\powerbi-modeling-mcp\\powerbi-modeling-mcp.exe",
      "args": [
        "--start",
        "--readonly",
        "--accepteula"
      ]
    }
  }
}
```
