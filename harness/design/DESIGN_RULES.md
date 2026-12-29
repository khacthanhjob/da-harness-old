# Design Rules for Power BI Reports

General rules for every dashboard: how it is presented, not what it says. Items with a code (T1, L1...) are checked by `harness/scripts/check_report_design.py`; look at the others yourself.

## 0. The Project Decides the Content

- Do not add metrics, comparison periods, targets, good/bad thresholds or conclusions that the user has not named. If something is missing, ask.
- Only use measures that are in the model or that the user asked for. Examples in the harness documents are not suggestions for metrics.
- Choices of a project are in its `harness.json`: `theme`, `language`, `periods`, `cardPeriods`, `lowerIsBetter`... Its own rules are in the file that `designRules` points to; where that file differs from this one, it wins.

## 1. Theme

- Use the theme set in `theme`. If none is set, keep the theme the report has; do not make up a new one.
- Colors and fonts come from the theme. Do not type color codes into single visuals, except for colors with a fixed meaning (good/bad, brand).
- One thing keeps one color on every page.
- Color is never the only sign: up and down also need a +/− sign or an arrow.

## 2. Chart Titles

- **T1.** Every chart, table and map has its title switched on and written by hand. Never empty, never the name that Power BI makes up.
- **T2.** The title is enough to understand a screenshot of that chart alone: **[Metric] by [dimension] [scope/comparison] (unit)**. The script warns about titles shorter than 4 words (change it in `minTitleWords`).
- **T3.** No two charts on a page have the same title.
- **T4.** No repeated words ("by by"). The script does not find other spelling mistakes, so read the titles again.
- **T5.** No subtitle below a chart title: the title says enough. Power BI likes to make up subtitles and some themes switch them on, so `sync_layout.py` switches them off in every chart (change it in `chartSubtitles`).
- Write in the language set in `language`. Capital letter at the start, no internal abbreviations, one term for one thing.
- A chart with a comparison says which period it compares with, and whether that is the full period or only up to the last day with data.
- A KPI card shows the name of the metric, its unit and the comparison period (if it compares).
- Cards with sub-metrics are made with `harness/scripts/build_card.py`. Titles, ▲▼ labels and colors come from measures; do not add color rules to single cards by hand. How these measures are organized: `MEASURE_RULES.md`.

| Not good enough | Good |
| --- | --- |
| [Dimension] | [Metric] by [dimension] ([unit]) |
| [Metric] | [Metric] by [time unit] ([unit]) |
| [Metric] comparison | [Metric] by [time unit], [this period] against [comparison period] ([unit]) |

## 3. Layout

Read from top to bottom, from the overview to the details. Leave out any area that does not serve the question of the page; do not add content to fill the frame:

```text
┌──────────────────────────────────────────────┐
│ Page title                           Filters │
├──────────────────────────────────────────────┤
│ Overview                                     │  The main answer
├──────────────────────────────────────────────┤
│ Analysis                                     │  Why?
├──────────────────────────────────────────────┤
│ Details                                      │  What exactly?
└──────────────────────────────────────────────┘
```

- **L1.** No visual reaches outside the page.
- **L2.** Charts do not overlap. Where bookmarks switch between them on purpose, ignore the warning.
- **L3.** Left and top edges line up. A difference of 1–4 px is a mistake, not a choice.
- **L4.** At most 8 charts, tables and maps on a page (change it in `maxChartsPerPage`). With more, split the page or use drillthrough.
- **L5.** Every page is exactly 1920 px wide (change it in `pageWidth`). The height is not fixed: it follows the content, the bottom edge of the last visual plus a margin of 24 px. When there is too little room, make the page higher; do not squeeze charts. Does not apply to tooltip pages (narrower than 800 px).
- **L6.** Neighboring charts, tables and cards are always at least 16 px apart, across and down (change it in `visualGap`). Use one distance in the whole report.
- **L7.** In tables and matrices, a **companion** column of the measure right before it (share, % change of that same measure, also against last year to date) stands close to that measure: the measure is aligned right, the companion column is aligned left and narrowed to 64 px (change it in `companionColumnWidth`), and the column header is aligned like the numbers. Example: `528M` `80.9%` `-23.3%`. A percentage that brings in data of its own, such as a pass rate = number passed ÷ the measure before it, is a metric of its own, not a companion column.
  - A ratio of two different metrics is a metric of its own, not a companion column: keep the distance and alignment of the other columns.
  - **One background color per metric:** a measure and its companion columns share one band of color, because they are about one metric. Another metric gets another color, above all when it stands next to it. Companion cells without a value are not colored.
  - Put a companion column right after its measure, with no other column in between. Fix and check with `pair_columns.py`.
- **L8.** The title and filters are **32 px** above the first chart or card (change it in `headerGap`), twice the distance between charts, so that the eye separates the controls from the numbers at once. Measured from the bottom edge of the filters; the data update line may be in this space. Adjust it with `header_gap.py`: the whole content moves down together and the page gets higher, no chart is squeezed.
- **L9.** The filter row runs from left to right in this order: **buttons**, then **dropdowns**, and last the **date filter in the right corner**, at the margin of the page. Two groups are further apart than two filters of one group. Every filter on the date table (date range, month, year) is a date filter.
- **L10.** The top of the page has **two rows**. Row one: logo, page title, page navigation in the right corner. Row two: filters. Do not put filters in row one. A report with only one page has no page navigation.
  - Logo, page title and page navigation are **centered on one horizontal line**; the logo lines up on the left with the first card. Align by the **picture and text one sees**, not by the frames: logo pictures often have an empty border, made up for with `header.logoOffset`.
  - After building or changing the header, take a screenshot of the page (`desktop_bridge.py screenshot`) and look at the logo, text and filters yourself; the script can only check the place of the frames.
- **L11.** With several button groups, one sees at once which button belongs to which group:
  - every group has a **label above it**, in the same text style as the label of a dropdown, that says what the group filters by;
  - within a group the buttons are 8 px apart, **two groups are 32 px apart**;
  - all groups use one button style. Do not tell them apart by background color, because color shows which button is selected.
- **L12.** All objects of one kind have **equally rounded corners**. Frames are rounded **like the theme**, small objects less (change it in `cornerRadius`):

  | Kind | Objects | Rounding | Example when the theme has 10 px |
  | --- | --- | --- | --- |
  | Frame (`panel`) | Charts, tables, matrices, maps, cards | Like charts in the theme | 10 px |
  | Control (`control`) | Filter buttons, buttons, page navigation | 60% of the frame | 6 px |
  | Input (`input`) | Dropdowns | 40% of the frame | 4 px |

  - With the same number of px, a small object looks rounder than a large one; with less rounding the whole page looks equally soft. All four corners are rounded the same.
  - Use the style **Rounded rectangle (px)**, not **(%)**: with %, cards of different heights get different corners.
  - Logos, pictures, lines and buttons with a shape of their own (circle, arrow) stay as they are. The input boxes of date filters are always square: Power BI has no setting for them yet.
  - `sync_layout.py` applies this to the whole report; run it again after creating a card.
- **L13.** The filter row is **compact and lined up**:
  - all labels are on one line, all boxes and buttons start on one line; a label is right above its box;
  - align by the **boxes one sees**, not by the frames of the visuals: the first box lines up with the left edge of the cards, the last date box with the right edge. Power BI leaves a few px around the boxes, made up for with `header.filterInset`;
  - two dropdowns are 16 px apart, the same distance as between charts;
  - use the label that belongs to the slicer (**Slicer header**), not the title of the visual: the title does not line up with the box, and themes often add empty space below it.
  - `header_rows.py` does all of this. Still take a screenshot and look at it: date boxes are as wide as their text, so another font may need another `filterInset`.
- **L14.** Tables and matrices **do not scroll sideways**: the reader sees all columns within the frame. In this order:
  1. divide the column widths again to fit the frame and let column headers wrap (`fit_tables.py` does it). Numbers must not wrap;
  2. remove columns that are rarely used, or widen the table to the full width of the page;
  3. put a field with many values, above all dates, in the **rows**, not spread over columns. Scrolling down is fine.

  The script estimates from headers and font size and does not read the numbers; take a screenshot afterwards and look at it.
- **L15.** Filter buttons: **one click filters by that button at once**, another click removes the filter. Without a filter no button is highlighted; a highlighted button always is the active filter.
  - For a report that needs all buttons highlighted when nothing is filtered, set `header.selectAllButton` to the text of the select-all button, such as `"All"`. The price: seeing one button alone takes two clicks, All to switch everything off, then the button. So only switch it on when asked to.
- **L16.** The sub-metrics of a card are to the **right** of the main number where there is room, so that the card is low and has little empty space; otherwise they are **below**. They only go to the right if **no information is lost**:

  ```text
  ┌──────────────────────────────────────────────────────┐
  │ Metric A      LM:   1.2bn (+0.2bn | 17% ▲)           │
  │ 1.4bn         LY:   1.6bn (-0.2bn | 13% ▼)           │
  └──────────────────────────────────────────────────────┘
  ```

  - **Enough room:** the rows are at least **390 px** wide (change it in `cardRowWidth`), and the main number has room for 10 characters and for the name of the metric. Together a tile needs about **585 px**, so one row over the full page holds 3 tiles; with more, use 2 rows (L18). High enough for all rows: 20 px plus 22 px for each.
  - **No gap between the main number and the rows:** Power BI splits the tile in half. `build_card.py` gives the main number just enough room (**Callout size**, usually 25–30%), leaves the rest to the rows, and centers the rows vertically.
  - **The card is as wide as its content:** a tile is at most 1.35 times as wide as it needs to be. With few tiles, narrow the card and put another visual next to it; do not stretch the card over the page. New cards get this width by themselves. A height of 76 px is enough for 2 rows.
  - **The content stays the same:** still every row, each with its period, value, change with arrow, and color. Do not drop a row or a part, abbreviate, or reduce the font size to make it fit.
  - **Without enough room, leave them below.** `build_card.py --sub-position right` does this by itself and gives the reason.
  - Cards in one row are all arranged the same way.
  - After a change, take a screenshot of the page and look at the period with the longest numbers: no "...", the main number neither shrunk nor cut off. The script only calculates with the size of the tiles and does not read the numbers. If the rows of a report are longer, increase `cardRowWidth`.
- **L17.** Charts and tables **fill their frame**: at most **25%** of the width or height is empty (change it in `maxEmptySpace`). How much is empty depends on the data, so measure it on the real page with `check_empty_space.py`; do not guess. How to fix it, in this order:
  1. **A frame that fits its content:** for a table with few rows or a chart with few columns, reduce the height or width of the frame, leaving about 24 px so that a table shows no scroll bar.
  2. **Use the room this frees:** move the visuals below up, or add a visual to line up with a high visual next to it. Do not just move the empty space from the frame to the page.
  3. **A table narrower than its frame:** widen the columns with `fit_tables.py --fill`, at most 1.8 times, so that the numbers do not drift apart; companion columns stay as they are (L7). If there is still room left, narrow the frame.
  4. **Line charts:** let the value axis choose its own start instead of forcing 0, so that the line uses the full height. Column and bar charts still start at 0.

  Do not fill empty space with larger text, decoration or a chart that answers no question. Do not shrink a frame until text is cut off or scrolling is needed. For pie charts only the height counts. Leave room if the data will soon have more rows or groups.
- **L18.** A group of cards **takes the arrangement with the least empty space**. With 4 tiles or more, when one row has no room for sub-metrics on the right, use **2 parallel rows with the same number of tiles**:

  ```text
  ┌──────────────────────────┐ ┌──────────────────────────┐ ┌─────────────┐
  │ Metric A   LM: ...       │ │ Metric B   LM: ...       │ │ Another     │
  │ 1.4bn      LY: ...       │ │ 1.6M       LY: ...       │ │ visual, in  │
  └──────────────────────────┘ └──────────────────────────┘ │ line with   │
  ┌──────────────────────────┐ ┌──────────────────────────┐ │ the top of  │
  │ Metric C   LM: ...       │ │ Metric D   LM: ...       │ │ the group   │
  │ 65.6%      LY: ...       │ │ 302,363    LY: ...       │ │ of cards    │
  └──────────────────────────┘ └──────────────────────────┘ └─────────────┘
  ```

  - **Order of choice:** one row, sub-metrics on the right → two equal rows, on the right → one row, below → two equal rows, below. Take the first one that has enough room by L16. On a page of 1920 px: 1–3 tiles in one row, 4 tiles as 2 × 2, 6 tiles as 2 × 3.
  - **Equal:** both rows have the same number of tiles, and all tiles have the same size. An odd number of tiles (5, 7) is not split into 2 rows; better add or remove a metric.
  - **One visual for the whole group:** both rows are in one card with a grid layout, so that they always line up; do not put two cards together.
  - **Use the room that is left:** a group of 2 × 2 is not stretched over the page. Put an important chart next to it, in line with the top edge of the group; the right edge of the group lines up with the chart right below it.
  - `build_card.py` chooses by itself for a new card; force another way with `--sub-position` and `--lines`. An existing card stays as it is until the script runs with one of these two options.
- The page margin is 24 px. For a page higher than the screen, set **View > Page view > Fit to width**, so that it scrolls down and the text is not shrunk.
- KPIs in one row have the same size. Filters are in the same place on every page.
- Every page answers one main question; the most important chart is the largest and stands at the top left.

### Page Header

All pages have the same header, in the same place and size:

```text
┌────────┬────────────────────────────┬────────────────────────┐
│  Logo  │ Page title                 │ Page 1  Page 2  Page 3 │
├────────┴───┬────────────┬───────────┴────────────┬───────────┤
│ Buttons    │ Dropdown   │                        │ Dates     │
├────────────┴────────────┴────────────────────────┴───────────┤
│ Latest data: dd/MM/yyyy                                      │
└──────────────────────────────────────────────────────────────┘
```

- Create and sync it with `harness/scripts/header_rows.py`, set up under `header` in `harness.json`. Do not drag things on single pages by hand.
- **D1.** Every page with data has a **data update line** at the top, aligned left with the page margin, in the space between the title and filters and the first chart (move it to the right with `corner`), in the same place on every page: `Latest data: 24/12/2026 (2 days ago)`. Set it up in `updateLine`, create it with `update_line.py`.
  - It shows the last day **with data**, not the time of the Refresh, with the number of days since then, so that late data is seen at once.
  - Every page uses the date of the data source on that page. A page with several sources uses the oldest one.
  - Take the last day of **all** data: `CALCULATE(MAX(...), REMOVEFILTERS())`. If only the filter on the date table is removed, the line changes with the other filters.
  - Do not take the largest date of the date table: it usually has days that are still to come.
- The filters in the header sync their selection between pages (**View > Sync slicers**).
- Background pictures do not have page titles or chart frames drawn into them, so that everything can be synced.

### Fonts and Font Sizes

- **F1.** Every kind of text has one size in the whole report, as in the table below (change it under `fontSizes` in `harness.json`).
- **F2.** The same filter has the same place and size on every page.
- **F3.** The whole report uses at most two fonts: the **title font** for text that names things (`titleFontFamily`) and the **content font** for numbers and all other text (`fontFamily`). If they are not set, the theme decides, but they still have to be consistent.

| Kind of text | Name in `fontSizes` | Size (pt) | Font | Bold |
| --- | --- | --- | --- | --- |
| Page title | `pageTitle` | 24 | Title | Yes |
| Main number of a card | `cardValue` | 24; the most important card 32 | Content | Yes |
| Filter label | `filterLabel` | 13 | Title | Yes |
| Filter value | `filterValue` | 12 | Content | No |
| Title of a chart or table | `chartTitle` | 12 | Title | Yes |
| Name of a metric in a card | `cardLabel` | 12 | Title | No |
| Rows of a card | `cardText` | 11 | Content | Only the change |
| Axes, legend, data labels, chart subtitle (if used) | `chartText`, `chartSubtitle` | 11 | Content | No |
| Text in tables | `tableText` | 11 | Content | Column headers and the total row |
| Data update line | `updateText` | 10 | Content | No |

- Table titles and chart titles have the same size. Themes often have two different sizes; the checking script also reads the theme, so it will tell.
- Show rank with size and weight as in the table, not with a third font, italics, underlining or all capitals.
- If text does not fit, widen the visual, shorten the text or abbreviate the number; do not reduce the size in one visual.
- The main numbers of cards in one row have the same size. `sync_layout.py` does not change `cardValue` by itself, unless it is set in `harness.json`.
- Set fonts and sizes in the theme first, then run `sync_layout.py` to remove single settings that still differ.

### Empty Space Inside Visuals

The space **between** visuals always stays (L6); the empty space **inside** visuals is reduced as far as possible to make room for the data. `sync_layout.py` applies this to the whole report, `build_card.py` to new cards.

| Empty space | Value | Change it in |
| --- | --- | --- |
| Inner margin of charts and tables | Top and bottom 8 px; sides 12 px | `chartSpace`: `top`, `bottom`, `side` |
| Around the chart title and its line | 4 px | `chartSpace`: `titleGap` |
| Above the plot area | 6 px | `chartSpace`: `plotGap` |
| Gap between columns or bars | 25% | `chartSpace`: `barGap` |
| Inner margin of cards; between the main number and the rows | 10 and 14 px; 4 px | `compactCards` |

- Cards are as high as their content: about 96 px plus 22 px for each row (default font size); with sub-metrics on the right (L16), 76 px for 2 rows and 86 px for 3 rows. A group of cards in 2 rows (L18): twice that plus 12 px, so 164 px for 2 rows. If an older card has empty space at the bottom, reduce its height and move the visuals below up.
- Remove axis titles when the chart title already says it, and the legend when there is only one series. When every point has a data label, hide the value axis.
- Empty space because of little data or a frame that is too large: see L17.
- Do not go so far that text is cut off with "..." or labels overlap; then widen the visual.

## 4. Accessibility

- **A1.** Every chart has alternative text (**Format > General > Alt text**), one sentence on what the chart tells. It is all that users of a screen reader hear.

## 5. Choosing a Chart Type

| To show | Use | Avoid |
| --- | --- | --- |
| A trend over time | Line | Pie |
| Comparison, ranking | Horizontal bars, sorted from high to low | Treemap when exact comparison matters |
| Shares, at most 5 parts | Donut or 100% bar | Pie with more than 5 parts |
| Actual against plan | Columns with a target line | Two separate charts |
| The relation of two metrics | Scatter | Two Y axes |
| Looking up numbers | Table, matrix | A chart with labels on every point |

- The value axis of column and bar charts starts at 0.
- Numbers are abbreviated the same way within a page (all in millions or all in billions), with at most 1–2 decimals.

## 6. Checks before Handing Over

**Do not refresh data without need.** Only refresh when:

- the latest data is needed, or
- a calculated column, a calculated table or a source query was just changed, because their numbers are old until the refresh.

After changing layout, formatting or measures, do not refresh, even when Power BI Desktop shows the **Refresh now** bar: a refresh takes time, puts load on the data source and leaves unsaved changes. When it really is needed, run `python harness\scripts\desktop_bridge.py refresh "source\<report>.Report"` and wait until it is done before checking numbers and taking screenshots.

```powershell
python harness\scripts\check_report_design.py "source\<report name>.pbix"
```

The script reads `.pbix` files and `.Report` folders (PBIR format); it only reads and does not change the report. Fix every `ERROR`; look at every `WARN`.
