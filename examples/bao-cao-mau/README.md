# Sample project

What the harness reads from and writes about a larger report. The reports themselves are not in the repo, because they hold real data. Names of people, customers and data sources in `output/` are made up.

- `harness.json`: settings for the report `Báo cáo bán hàng`.
- `design/`: this report's own design rules and theme overrides. The harness itself has none.
- `source/`: put your own `.pbix` here to try the scripts that need one. Git ignores it.
- `output/`: model metadata, TMDL export, graphs, measure plans and measure dictionary, all without data.

Run commands from this folder so that `harness.json` is found:

```powershell
cd examples\bao-cao-mau
python ..\..\harness\scripts\automate_measures.py --model-json output\semantic_model.json --list-origins
```

For a report to open in Power BI Desktop, use [`design-mau`](../design-mau/README.md); its data is made up.
