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

Its 13 skills are instructions for the commands above. `power-bi-custom-visuals` and `power-bi-themes` are about design.

## pbir-utils (MIT)

| Functions | Result |
| --- | --- |
| `sanitize` (all actions), `validate`, `extract-metadata`, `disable-interactions`, `remove-measures`, `measure-dependencies`, `update-filters`, `sort-filters`, `configure-filter-pane`, `clear-filters`, `set-display-option`, `set-page-order`, `set-active-page`, `set-theme`, `reset-colors` | used |
| `batch-update` | had: `rename_field.py`, which also changes the model |
| `visualize` | used as `wireframe`, which writes a file and opens no window |
| `ui`, `serve` | no: a web page to click in; the same functions are commands |

## Microsoft: skills-for-fabric and its report authoring CLI (MIT)

| Commands of the CLI | Result |
| --- | --- |
| `validate` | used in `check_structure.py` |
| `catalog`, `formatting`, `expr`, `text`, `preview-*` | used as `ms` |

| Skills | Result |
| --- | --- |
| `powerbi-report-cli`: authoring, how visuals and settings are written | used: `report_tool.py guide`, 38 files on 22 topics |
| `powerbi-report-cli`: authoring, preview and screenshots | had: `desktop_bridge.py`, without taking the screen |
| `powerbi-report-cli`: authoring, version control | had: `backup.py`, `what_changed.py`, git |
| `powerbi-report-cli`: authoring, color strategy, changing a theme, finding custom visuals; design | no: design belongs to the project |
| `powerbi-report-cli`: planning | no: what a report shows is for the user to say |
| `powerbi-report-cli`: management; `semantic-model-authoring`: deploying, permissions, service | no: work in the Power BI service |
| `semantic-model-authoring`: creating and changing a model | had: MCP, `automate_measures.py`, `rename_field.py` |
| `semantic-model-authoring`: reviewing a model, standards, DAX | had: `check_model.py`; the rest is design, naming or for models that are not imported |
| `semantic-model-authoring`: testing a model, roles included | own: `compare_values.py`, `check_data.py`, `check_structure.py` |
| `semantic-model-authoring`: finding what is slow | own: `time_visuals.py --detail` |
| `semantic-model-authoring`: files of a project, TMDL | own: `check_structure.py`, NAME, DATA, T1 to T5 |
| `semantic-model-authoring`: preparing a model for Copilot | no: not part of building a dashboard; M8 points out missing descriptions |
| `activator-cli`, `azmon-mirroredcatalogs-operations-cli`, `context-authoring-cli`, `databasehub-cli`, `databricks-migration`, `dataflows-cli`, `deployment-pipelines-authoring-cli`, `e2e-medallion-architecture`, `eventhouse-cli`, `eventschemaset-cli`, `eventstream-cli`, `fabric-map-cli`, `fabric-policies-cli`, `fabriciq`, `git-integration-operations-cli`, `hdinsight-migration`, `onelake-catalog-cli`, `ontology-cli`, `pipeline-migration`, `plan-cli`, `project-osmos`, `search-consumption-cli`, `spark-cli`, `sqldb-cli`, `sqldw-cli`, `synapse-migration`, `variable-library-cli` and the estimate of the capacity needed | no: storing, moving, watching or searching data in Fabric, not building a dashboard |

## horizun-pbi-mcp (Apache-2.0)

All 140 tools, without `pbi_` in front. No code was copied.

| Tools | Result |
| --- | --- |
| `health_check`, `capabilities`, `find_tool`, `start_here`, `session_info`, `list_desktop_models`, `select_model`, `test_connection` | had: `desktop_bridge.py status`; every script connects by itself |
| `prepare_project`, `open_pbip_project`, `inspect_pbix` | had: scripts take the report as an argument, `.pbix` included |
| `convert_pbix_to_pbip`, `list_convertible_pbix`, `export_pbix`, `create_pbip_project` | no: Power BI Desktop saves as either, by hand |
| `open_in_desktop`, `close_desktop`, `open_and_refresh`, `refresh_model`, `validate_desktop_render` | had: `desktop_bridge.py` open, refresh, screenshot |
| `validate_pbip_project`, `validate_tmdl` | own: `check_structure.py`, T1 to T5 |
| `list_report_resources` | own: `check_structure.py`, FILE |
| `prepare_delivery`, `finalize_delivery`, `audit_project` | own: `check_all.py` |
| `audit_model`, `analyze_model_quality`, `list_audit_rules` | own: `check_model.py`, M12 to M24 |
| `audit_report_only` | own: `check_links.py`, P1 to P5 |
| `plan_audit_fixes`, `apply_audit_fixes`, `list_autofix_rules`, `repair_broken_references` | own: `edit swap-field`; used: `pbir-utils sanitize` |
| `validate_measures` | had: `automate_measures.py` tries formulas before creating them; MCP Validate |
| `run_dax` | had: MCP |
| `diagnose_data`, `profile_data` | own: `check_data.py`, `--profile` |
| `compare_live_to_pbip` | own: `what_changed.py --live` |
| `measure_dependencies`, `column_dependencies`, `search_model` | own: `report_summary.py --field`; had: `build_measure_graph.py` |
| `model_summary`, `list_tables`, `list_measures`, `list_relationships`, `list_hierarchies`, `list_partitions`, `list_perspectives`, `list_roles`, `get_object`, `get_power_query` | had: `extract_model.py`, MCP |
| `create_measure`, `update_measure`, `delete_measure`, `create_calculated_column`, `create_calculated_table`, `create_hierarchy`, `create_relationship`, `set_relationship_direction`, `set_column_visibility`, `hide_columns`, `set_storage_mode`, `update_power_query`, `add_table_from_file`, `add_table_from_source` | had: MCP |
| `rename_measure` | had: `rename_field.py` |
| `disable_auto_date_time` | had: M9 points it out; one setting in Power BI Desktop |
| `document_model`, `generate_technical_documentation` | had: `document_measures.py`, `build_measure_graph.py` |
| `document_report_layout`, `list_report_pages`, `list_visuals`, `get_visual`, `list_bookmarks` | own: `report_summary.py` |
| `backup_pbip_project`, `list_pending_journals`, `inspect_journal`, `recover_from_journal`, `purge_backups` | had: `backup.py`, which keeps the last 50 |
| `plan_change`, `apply_plan` | own: `report_tool.py` shows the result before `--apply` |
| `create_page_from_spec`, `apply_page_spec`, `validate_page_spec`, `preview_page_spec`, `diff_page_spec`, `preview_spec_html` | own: `report_tool.py steps`; used: `wireframe` |
| `generate_page_spec`, `validate_generated_page` | no: belongs to its own page format |
| `create_visual`, `delete_visual`, `set_visual_title`, `set_visual_filter`, `update_visual_position`, `set_conditional_format`, `set_color_from_field`, `create_bookmark`, `delete_bookmark`, `delete_page`, `add_custom_visual`, `report_capabilities` | used: `pbi visual`, `filters`, `format`, `bookmarks`, `report`; `ms catalog` |
| `rename_page`, `duplicate_page`, `duplicate_visual`, `replace_visual_field`, `copy_visual_format`, `align_visuals`, `distribute_visuals`, `set_visual_z_order`, `add_image_resource` | own: `edit` |
| `reorder_pages`, `apply_theme`, `list_themes` | used: `pbir-utils set-page-order`, `set-theme`; `pbi report get-theme` |
| `arrange_visuals`, `normalize_page_layout`, `normalize_report`, `reflow_pages`, `detect_layout_issues` | had: `sync_layout.py`, `check_report_design.py`, by the project's own rules |
| `export_report_content` | own: `compare_values.py export` |
| `export_excel`, `export_page_html`, `generate_pdf_report` | no: Power BI exports these itself; CSV with `compare_values.py export` |
| `check_contract`, `define_port_contract` | no: about files of other programs. Expected numbers: `compare_values.py known` |
| `create_html_visual` | no: design |
| `list_design_systems`, `apply_design_system`, `list_page_presets`, `page_building_blocks`, `compose_page`, `build_dashboard`, `build_evm_page`, `build_executive_page`, `generate_report_page`, `propose_dashboard`, `define_brief`, `get_brief` | no: they decide what a report shows and how it looks |
| `sharepoint_download_folder`, `sharepoint_list_folder` | no: not part of building a dashboard |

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

Its 5 skills explain these rules and how to run them in a pipeline; `check_all.py` returns an exit code for that.

## power-bi-agentic-development (GPL-3.0)

Ideas only; no code or text was copied.

| Skills and hooks | Result |
| --- | --- |
| Hooks that check after every edit | own: `hooks/edit_check.py` |
| Hooks that block npm, pip or commands | no: Claude Code's own permissions do this |
| `pbip`, `tmdl`, `pbir-format` | own: `check_structure.py`, `hooks/edit_check.py`; how the files are written: `report_tool.py guide` |
| `pbir-cli`, `create-pbi-report` | had: the same work with `report_tool.py`; their `pbir` program is not needed as well |
| `connect-pbid` | had: `desktop_bridge.py`, MCP; slow queries: `time_visuals.py --detail` |
| `dax` | had: `time_visuals.py --detail`, `compare_values.py` to prove that a rewrite gives the same numbers |
| `review-report` | own: `check_all.py`. Usage and access are only known in the service |
| `semantic-model`, `organize-semantic-model` | had: MCP, `check_model.py`; naming and folders belong to the project |
| `lineage-analysis` | own: `report_summary.py` with several reports, for files on disk |
| `refresh-semantic-model`, `power-query` | had: `desktop_bridge.py refresh`, MCP; the rest runs in the service |
| `bpa-rules` | own: see the next table |
| `te-cli`, `te2-cli`, `te-docs`, `c-sharp-scripting` | no: Tabular Editor is another program to install; MCP does the edits |
| `deneb-visuals`, `powerbi-custom-visuals`, `script-visuals`, `svg-visuals`, `pbi-report-design`, `modifying-theme-json` | no: design |
| `creating-good-dashboards`, `querying-fabric` | no: for dashboards in Claude, not in Power BI |
| `paginated-report`, `executing-spark`, `using-duckdb`, `fabric-cli`, `fabric-capacity`, `audit-tenant-settings` | no: not part of building a dashboard |
| `help-me-get-started`, `improve-my-agent-setup` | no: about setting up the assistant |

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

## Tried with an Open Report

On 2026-12-29, on the design sample in Power BI Desktop. The files of the sample were the same byte for byte after every trial.

| What | Result |
| --- | --- |
| `compare_values.py` | `save`, `check`, `export` and `known` work. With one measure doubled, `check` found it and everything that uses it; `--expect` accepted exactly those |
| `check_data.py` | Works, also with `--deep` and `--profile`. `--roles` read the names from the files, so it missed roles that were only in the open model; it now asks the model. Tried with three temporary roles that saw a part, nothing and everything: each was reported correctly |
| `what_changed.py --live` | Works: no difference at first, then the one changed formula. It compares measures and calculated columns only, so it does not notice a new role |
| `check_all.py --live` | Works, but takes a few minutes and prints nothing until the end |
| `time_visuals.py` | Works. With `--runs 1` every visual took 0 ms, because the slow first query of the connection was taken off; fixed |
| Reload after `report_tool.py --apply` and `backup.py restore` | Works. With unsaved changes in Desktop nothing is reloaded, as intended |
| `desktop_bridge.py screenshot` | Works. Right after a reload the pictures were half drawn; it now waits until the page is finished |
| `check_structure.py` on Windows | T5 finds a property that Microsoft's `powerbi-modeling-mcp.exe` does not know; NAME and DATA find a wrong page folder and waiting query changes (tried on a broken copy). A wrong page folder was reported twice; fixed |
| `report_tool.py --apply edit rename-page`, then restore | Works, with the reload both times. Name the backup to restore: without an id, a refused change makes `restore` pick an older backup |
| `report_tool.py guide` on Windows | Lists the topics; `slicers` (two parts) and `table` were fetched with the right checksums and are read from disk after that. A changed file is refused |
| MCP: query metrics | Works; used by `time_visuals.py --detail` |
| MCP: transactions | Begin, create a measure, roll back: the measure is gone |
| MCP: refresh of one table | `RefreshWithXMLA` was accepted without an error |
| MCP: traces | Start, Fetch and Stop work. `Fetch` returns its events as an embedded file, which `pbi_mcp_client.py` now reads. A query with metrics leaves a trace of its own open, so stop that one first |
