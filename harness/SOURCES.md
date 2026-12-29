# What Comes from Other Projects

Reviewed function by function. **Used** = their tool runs behind `report_tool.py`; **own** = written here after the same idea; **had** = the harness or `powerbi-modeling-mcp` (MCP) already did it; **no** = left out, with the reason.

## pbi-cli (MIT)

| Functions | Result |
| --- | --- |
| `visual` add, bind, update, delete, get, list, where, bulk-*, calc-*, set-container, import-custom, list-custom, remove-custom | used |
| `filters`, `bookmarks`, `format` | used |
| `report` info, add-page, delete-page, get-page, list-pages, set-background, set-visibility, get-theme, diff-theme, validate | used |
| `report` set-theme | no: its result does not pass the check; `pbir-utils set-theme` does |
| `report` create, convert, preview, reload | no: `init_project.py` and Power BI Desktop create projects, `desktop_bridge.py` reloads without taking the screen |
| `table`, `column`, `measure`, `relationship`, `hierarchy`, `partition`, `expression`, `calc-group`, `calendar`, `perspective`, `security-role`, `advanced culture`, `model` | had: MCP, see below. Renaming: `rename_field.py`, which also changes the report |
| `database` export and import TMDL, `diff-tmdl` | had: MCP; comparing: `what_changed.py`, `--live` |
| `dax` execute, validate, clear-cache; `trace`; `transaction`; `table refresh`, `partition refresh` | had: MCP, `time_visuals.py`. These need an open model |
| `connect`, `connections`, `repl`, `setup` | had: every script connects by itself |

What MCP does instead was tried with version 1.0.1 on the TMDL files of the design sample, without Power BI Desktop. Creating or changing worked for tables, field parameters, date tables, columns, measures (also moving and renaming), relationships (also switching on and off), hierarchies, partitions, parameters, calculation groups, calendars, perspectives, roles with their filters, and cultures; exporting worked as TMDL and TMSL. Queries, traces, transactions and refresh need an open model and were not tried there.

## pbir-utils (MIT)

| Functions | Result |
| --- | --- |
| `sanitize` (all actions), `validate`, `extract-metadata`, `disable-interactions`, `remove-measures`, `measure-dependencies`, `update-filters`, `sort-filters`, `configure-filter-pane`, `clear-filters`, `set-display-option`, `set-page-order`, `set-active-page`, `set-theme`, `reset-colors` | used |
| `batch-update` | had: `rename_field.py`, which also changes the model |
| `visualize` | used as `wireframe`, which writes a file and opens no window |
| `ui`, `serve` | no: a web page to click in; the same functions are commands |

## Microsoft: skills-for-fabric and its report authoring CLI (MIT)

| Functions | Result |
| --- | --- |
| `validate` | used in `check_structure.py` |
| `catalog`, `formatting`, `expr`, `text`, `preview-*` | used as `ms` |
| Testing a model: structure, data, results, regression, usability | own: `check_structure.py`, `check_data.py`, `compare_values.py`, `check_model.py` |
| Testing row-level security | own: `check_data.py --roles` |
| Reviewing a model, finding slow queries | had: `check_model.py`, `time_visuals.py`; rules M12 to M24 added |
| Report design: archetypes, tones, colors, typography | no: design belongs to the project |
| Fabric, Spark, lakehouse, pipelines, deployment, migration | no: not part of building a dashboard |

## horizun-pbi-mcp (Apache-2.0)

| Functions | Result |
| --- | --- |
| Duplicate page and visual, replace field, repair broken references, copy format, align, distribute, z-order, image resource | own: `edit` |
| Create, move, title, filter, color and delete visuals, pages, bookmarks; custom visuals; themes | used from pbi-cli and pbir-utils |
| Page from a specification, apply plan, preview | own: `steps` with preview |
| Diagnose and profile data | own: `check_data.py`, `--profile` |
| Audit of model and report | own: M12 to M24, P1 to P5; the rest existed |
| Compare the open model with the files | own: `what_changed.py --live` |
| Export the content of a report | own: `compare_values.py export` (CSV) |
| Contract with expected numbers | own: `compare_values.py known` |
| Backups, journal, recovery | had: `backup.py` |
| Document the model, dependencies, search | had: `document_measures.py`, `build_measure_graph.py`; `report_summary.py --field` |
| Measures, columns, tables, relationships, Power Query, storage mode, roles, refresh | had: MCP |
| Open, close and check Power BI Desktop | had: `desktop_bridge.py` |
| Design systems, ready-made pages, briefs, dashboard proposals, HTML visuals | no: they decide what a report shows and how it looks |
| PDF, Excel and `.pbix` files, converting `.pbix` | no: Power BI Desktop does it, by hand |
| SharePoint | no: not part of building a dashboard |

## PBI-Inspector (MIT)

| Rules | Result |
| --- | --- |
| `REMOVE_UNUSED_CUSTOM_VISUALS` | had: U1 |
| `AVOID_SHOW_ITEMS_WITH_NO_DATA`, `HIDE_TOOLTIP_DRILLTROUGH_PAGES` | own: P5, P1 |
| `REDUCE_PAGES`, `REDUCE_VISUALS_ON_PAGE`, `REDUCE_OBJECTS_WITHIN_VISUALS`, `REDUCE_TOPN_FILTERS`, `REDUCE_ADVANCED_FILTERS`, `ENSURE_THEME_COLOURS` | used: `pbir-utils validate`, limits in the project's `pbir-rules.yaml` |
| `ENSURE_PAGES_DO_NOT_SCROLL_VERTICALLY` | no: page size is design, checked against the project's settings (L1, L5) |
| `ENSURE_ALTTEXT` | no: switched off there as well; what to write is design |
| Examples: page the report opens on | own: P2 |
| Examples: overlaps, visuals with the same name | had: L2, L6, T3 |
| Examples: chart shape, axis titles, shadows, settings that a theme could hold | no: design |
| Own rules in JSON | no: `pbir-rules.yaml` does the same without .NET |
| Workspaces, pipelines, lakehouses | no: not part of building a dashboard |

## power-bi-agentic-development (GPL-3.0)

Ideas only; no code or text was copied.

| Functions | Result |
| --- | --- |
| Checks after every edit, validation of TMDL and PBIR | own: `hooks/edit_check.py`, `check_structure.py` |
| Which reports use a field | own: `report_summary.py` with several reports |
| Best practice rules for models | see the next table |
| Hooks that block npm, pip or commands | no: Claude Code's own permissions do this |
| Deneb, SVG, R and Python visuals, themes, report design | no: design |
| Tabular Editor scripts | no: another program to install; MCP does the edits |
| Tenant settings, capacity, Spark, paginated reports | no: not part of building a dashboard |

## Best Practice Rules for Models

The rule sets in that project hold 125 rules, 71 of them from Microsoft's Analysis Services repository. Many say the same.

| Rules | Result |
| --- | --- |
| Same definition twice; `DIVIDE`; auto date/time; bidirectional and many-to-many relationships (eight rules); measures without a description | had: M2, M3, M8, M9, M10 |
| Unused measures; unused columns | had: M7; own: `report_summary.py --unused-columns` |
| Number measures without a format | own: M12 |
| Relationships that are never switched on; relationship columns of different types | own: M13, M14 |
| `IFERROR`; whole tables as a filter; measures that only repeat another one; `TODO`, `EVALUATEANDLOG` | own: M15 to M18 |
| Key columns that are visible or summed; floating point columns | own: M19, M20, only for keys, where it does harm |
| Names that start or end with a space | own: M21 |
| Months as text without a sort order | own: M22 |
| A date table, marked as one | own: M23, once time formulas are used |
| Tables without relationships | own: M24 |
| Referential integrity; duplicates | own: `check_data.py` D1, D5 |
| Objects without a formula or source column; invalid characters | had: Power BI does not open such a model; structure: `check_structure.py` |
| Roles without filters or members | own: `check_data.py --roles` shows a role that sees everything. Members are only known in the service |
| `1-(x/y)`, `INTERSECT`, `FILTER` with `ALL`, fixed values, qualified names in formulas | no: the result is the same, or they are on purpose |
| Formats of percentages, whole numbers, dates, flags and columns | no: how numbers look is design |
| Upper case, underscores, special characters, equal names on both sides, partition names, reserved words | no: naming belongs to the project |
| Display folders, descriptions of tables and columns, data categories | no: a matter of taste of the project |
| Number of columns, calculated columns and calculated tables; long texts; splitting date and time; partitions; snowflake; pivoted months; redundant columns; attribute hierarchies | no: only matter for very large models, and need sizes. `time_visuals.py` shows what is slow |
| DirectQuery, aggregations, provider partitions, data sources, dynamic row-level security | no: for models that are not imported |
| Merging, removing duplicates and buffering in Power Query (12 rules) | no: usual and correct steps; only slow at refresh |
| Empty perspectives and calculation groups | no: they do nothing, and Power BI Desktop shows them |
