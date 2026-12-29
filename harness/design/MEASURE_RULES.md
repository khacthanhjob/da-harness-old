# Rules for the Sub-Measures of Cards

They apply to the measures of KPI cards and to every label measure that goes with them. Items with a code (K1, K2...) are checked by `check_model.py` and `check_card_values.py`. Which metrics, and which periods they are compared with, is for the project to choose (`cardPeriods`, `lowerIsBetter`...); this file only says how they are organized.

## 1. Structure of a Card

Every tile of a card has one main metric and its rows, by default below it. In a tile that is wide enough they can go to the right of the main number, with the same content in every row (condition: L16 in `DESIGN_RULES.md`). A row has four parts:

```text
┌─────────────────────────────────┐
│ Metric A                        │  Display name
│ 1,234                           │  Main measure
│ LM:   1.2bn (+0.2bn | 17% ▲)    │  Row 1
│ LY:   1.6bn (-0.2bn | 13% ▼)    │  Row 2
└─────────────────────────────────┘
  └ period └ value └ change, colored
```

| Part | Measure layer | Returns |
| --- | --- | --- |
| Title | `title` | Text that names the period: "Year 2024:" |
| Value | `period` | A number, in the same format as the main measure |
| Main number on the card | `main` | A number, equal to the main measure, with a dynamic format: "1.4bn". Percentage metrics do not need this layer |
| Value on the card | `compare` | A number with a dynamic format: "1.2bn" |
| Change | `change` | A number (the difference) with a dynamic format: "(+0.2bn \| 17.0% ▲)" |
| Color | `color` | A color code |

**Two sides.** On the left there is only the name of the period. The compared value and the change stand **next to each other** on the right, because the reader takes in both numbers at once. Do not attach the value to the name of the period. The fields (Reference labels):

| Field | Measure | Shows |
| --- | --- | --- |
| Title | `title` | "Year 2024:" |
| Value | `compare`, neutral color | "1.2bn" |
| Detail | `change`, text color from `color`, background 100% transparent | "(+0.2bn \| 17.0% ▲)", right after the value |

- Layout: Style **Tabular**, Arrangement **Rows**, Value area 15%. Power BI splits the rest **evenly** between the name of the period and the change, so the larger the Value area, the sooner the change is cut off with "...". If it still is cut off, widen the tile or put fewer tiles in a row: a tile needs about 360 px, or 585 px with the rows to the right of the main number. Display units are None; Show blank as is "–" for Value and one space for Detail.
- The +/- sign is on the change. The rate does not repeat the sign, the arrow already shows the direction. Rates of 1000% or more are shown as ">999%".
- `main`, `compare` and `change` abbreviate numbers in the same way (change it in `numberFormats` in `measure_templates.json`), so the main number and its rows always match. Do not put the main measure on the card directly with Display units Auto: Power BI may then use another unit or spelling than the rows.
- `label` is a text label, only for places that do not accept a dynamic format.
- `diff` (difference) and `diff_pct` (difference in %) are steps in between; do not put them on a card directly.

## 2. Chain of Dependencies

```text
Measure A ──► period ──► diff ──► diff_pct ──► change (with diff, compare)
                           └────────────────► color
              period ──► compare
Measure A ──► main (display only, no other measure uses it)
title (shared by all cards with the same period)
```

- Every main metric has a set of its own for **every** comparison period. Do not borrow labels, colors or values from another metric or period.
- Label and color come from the same `diff` measure, so an arrow can never say up while the color says down.
- Later measures call earlier ones and do not copy their formulas. To change how the comparison period is calculated, only change `period`.
- When the main metric is filtered to one group, create a main measure for that group, then create the whole set from it.

## 3. Names and Folders

Choose one style with `style` and use it for the whole model. If the model already has such measures, follow the style that most of them use.

| Layer | `modern` | Folder | `prefix` | Folder |
| --- | --- | --- | --- | --- |
| `period` | `Measure A PY` | `PY` | `# PY Measure A` | `PY` |
| `diff` | `Measure A Diff PY` | `DiffPY` | `# Diff PY Measure A` | `PY Diff` |
| `diff_pct` | `Measure A Diff % PY` | `Diff % PY` | `# Diff % PY Measure A` | `PY Diff %` |
| `label` | `# Label Measure A Diff % PY` | `Label Diff %PY` | `# Label Diff PY Measure A` | `PY Label` |
| `main` | `# Main Measure A` | `Card Main` | `# Main Measure A` | `Card Main` |
| `compare` | `# Compare Measure A PY` | `Compare PY` | `# Compare PY Measure A` | `PY Compare` |
| `change` | `# Change Measure A PY` | `Change PY` | `# Change PY Measure A` | `PY Change` |
| `color` | `# Color Measure A Diff PY` | `Color PY` | `# Color Diff PY Measure A` | `PY Color` |
| `title` | `# Title PY` | `Card Title` | `# Title PY` | `Card Title` |

- A name says three things: layer, period and main metric (`main` has no period). The metric is written exactly like the main measure.
- Only measures that return text are called "Label". Measures that return a number are not, even when they are only for display.
- `period`, `diff` and `diff_pct` are in the table of the main measure. The display layers are in `labelTable`; if it is not set, they are in the same table too.

## 4. Numbers on a Card Are Numbers, Not Text

- `FORMAT()` turns a number into text: the decimal separator is fixed and does not follow the language of the reader, and it cannot be sorted or calculated with. That is why `main`, `compare` and `change` **return numbers**; unit, sign, rate and arrow are in the **dynamic format** (Format: Dynamic).
- Abbreviate numbers with commas **before** the decimal point: `#,0,,,.0"bn"`. Written as `#,0.0,,,`, the number is not abbreviated on a card.
- Rates and percentage points have to go into the format string as text. Use `FORMAT(…, …, USERCULTURE())` for them, so that the decimal separator follows the language of the reader; do not fix it to `"en-US"`.
- Do not switch on Display units in a field with a dynamic format, or the number is abbreviated twice.

**What the change says:**

- **K1.** The label is calculated from the main metric and the compared value of its own row.
- **K2.** So is the color: it comes from the difference between the two numbers shown on the row, not from the sign of the metric itself or of the earlier value.
- **K3.** The percentage of change is divided by the **compared value**, not by the current one: `DIVIDE(diff, ABS(comparison period))`. `ABS` keeps the sign right when the comparison period is negative.
- For a metric that is a percentage, the difference is in **percentage points**: from 20% to 22% is "(+2.0 pp | 10.0% ▲)", not "+2%".
- Without a comparison period, the value is "–" and the change is empty, not "0% ▲". Without a change there is no arrow.
- An arrow always goes with the color. A metric for which up is bad is named in `lowerIsBetter`: the arrow stays, only the color changes.
- The title matches how the value is calculated: the full period, or only up to the last day with data. A title with a year or month takes it from the date table, not from the number of the month minus 1 (January would become month 0).

## 5. Kinds of Rows

| Kind | Value | Label and color | How to create it |
| --- | --- | --- | --- |
| Against an earlier period | `period` | Yes | `build_card.py` |
| Against a target | Target measure | Yes, from the difference to the target | By hand, following sections 2–4 |
| Share, ratio | `DIVIDE(part, total, 0)`, % format | No | By hand |

Rows against an earlier period are always created with the script, never by hand:

```powershell
python harness\scripts\build_card.py --origin "Measure A=Metric A" --validate-dax --apply
```

## 6. Checking the Meaning after Building a Card

After building or changing a card, **always** check whether its rows contradict the main measure. A card is only handed over without any of K1–K8; look at K9 and decide.

| Code | Contradiction |
| --- | --- |
| K1–K3 | Wrong formula of the label, the color or the division (section 4) |
| K4 | The compared value of the row belongs to another metric |
| K5 | The main measure depends on the label, color or text of its rows. A main measure never uses a sub-measure |
| K6 | The change does not match the main number and the compared value, such as a value of last month with a change against last year, or different units |
| K7 | The arrow points the wrong way; up and down have the same color; the color contradicts `lowerIsBetter` |
| K8 | A change without a compared value, or the other way round |
| K9 | (Warning) Two rows name different periods but have the same compared value; with a whole year selected, for example, the row "last month" shows the number of last year. The name of the period has to follow the calculation, or the row stays empty |

K1–K5 look at the formulas. K6–K9 calculate real numbers for five date ranges (a month in progress, a whole month, year to date, 7 days, a month of last year), because mistakes often only show in one kind of period. `build_card.py --report` runs this after adding a card; to run it by hand, with the report open:

```powershell
python harness\scripts\check_card_values.py "source\<report name>.Report"
```

The script only reads and does not apply the filters of the report. Still look yourself: does the name of the metric fit the measure, and does the period named on the row fit the calculation? K6 only knows that both sides match; it does not read the text "Year 2024".

With only a `.pbix`, without opening Power BI Desktop (K1–K5):

```powershell
python harness\scripts\check_model.py "source\<report name>.pbix"
```

For a `.pbip` report, see Model Checks in `harness/README.md`.
