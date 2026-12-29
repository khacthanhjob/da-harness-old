# Design Rules of the Sample Report

An addition to `harness/design/DESIGN_RULES.md`. Where the two differ, this file wins.

- Theme: `design/thanh-theme.json`. **The file is not in the repo yet**; get it from the source project, then run `apply_theme_overrides.py`.
- Cards have no line (Divider) between the main metric and its sub-metrics (`design/theme_overrides.json`).
- The report itself is in Vietnamese, so its chart titles are too. For "same period last year", always use the spelling "cùng kỳ", not "cùng kì".
- "Same period last year (full)" uses the `YoY Full` measures, "same period last year to date" uses `YoY ToDate`. Growth in a year that is not over uses `YoY ToDate`.
- The KPI row is at the top, below the title bar; then trends and comparisons; detail tables come last.

| Not good enough | Good |
| --- | --- |
| Province | Net revenue by province (million VND) |
| Industry | Share of revenue by industry (%) |
| Current revenue against last year | Revenue by month, this year against last year (billion VND) |
