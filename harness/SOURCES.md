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
| `table`, `column`, `measure`, `relationship`, `hierarchy`, `partition`, `expression`, `calc-group`, `calendar`, `perspective`, `security-role`, `advanced culture`, `model`, `transaction` | had: MCP. Renaming: `rename_field.py`, which also changes the report |
| `database` export and import TMDL, `diff-tmdl` | had: MCP; comparing: `what_changed.py`, `--live` |
| `dax` execute, validate, clear-cache; `trace` | had: MCP, `time_visuals.py` |
| `connect`, `connections`, `repl`, `setup` | had: every script connects by itself |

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
| Testing row-level security | no: needs accounts and roles of the project; run a query as a role through MCP |
| Reviewing a model, finding slow queries | had: `check_model.py`, `time_visuals.py`; rules M12 to M18 added |
| Report design: archetypes, tones, colors, typography | no: design belongs to the project |
| Fabric, Spark, lakehouse, pipelines, deployment, migration | no: not part of building a dashboard |

## horizun-pbi-mcp (Apache-2.0)

| Functions | Result |
| --- | --- |
| Duplicate page and visual, replace field, repair broken references, copy format, align, distribute, z-order, image resource | own: `edit` |
| Create, move, title, filter, color and delete visuals, pages, bookmarks; custom visuals; themes | used from pbi-cli and pbir-utils |
| Page from a specification, apply plan, preview | own: `steps` with preview |
| Diagnose and profile data | own: `check_data.py`, `--profile` |
| Audit of model and report | own: M12 to M18, P1 to P5; the rest existed |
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
| Unused custom visuals | had: U1 |
| "Show items with no data", visible tooltip and drillthrough pages, page the report opens on | own: P1, P2, P5 |
| Number of pages, visuals, fields, Top N and advanced filters; theme colors | used: `pbir-utils validate`, limits in the project's `pbir-rules.yaml` |
| Page height, overlaps, chart shape, alt text, shadows, axis titles | no: design, in the project's own rules |
| Own rules in JSON | no: `pbir-rules.yaml` does the same without .NET |
| Workspaces, pipelines, lakehouses | no: not part of building a dashboard |

## power-bi-agentic-development (GPL-3.0)

Ideas only; no code or text was copied.

| Functions | Result |
| --- | --- |
| Checks after every edit, validation of TMDL and PBIR | own: `hooks/edit_check.py`, `check_structure.py` |
| Which reports use a field | own: `report_summary.py` with several reports |
| Best practice rules: formulas, relationships, formats, unused columns, auto date/time | own or had: M2 to M18, `report_summary.py --unused-columns` |
| Rules on naming, folders, table size, Power Query joins | no: many false alarms, or a matter of taste of the project |
| Hooks that block npm, pip or commands | no: Claude Code's own permissions do this |
| Deneb, SVG, R and Python visuals, themes, report design | no: design |
| Tabular Editor scripts | no: another program to install; MCP does the edits |
| Tenant settings, capacity, Spark, paginated reports | no: not part of building a dashboard |
