# da-harness

| Folder | Contents |
| --- | --- |
| [`harness/`](harness/README.md) | The reusable part: measure automation, model graph, design rules and checks, Power BI MCP server, Desktop auto-reload |
| [`examples/bao-cao-mau/`](examples/bao-cao-mau/README.md) | Sample project: settings and generated output of a larger report, without its data |
| [`examples/design-mau/`](examples/design-mau/README.md) | Design sample: one Power BI file with made-up data, where harness changes are tried first |

## Use It in Another Project

```powershell
python harness\init_project.py "D:\Project\<project>" --report-name "<report name>"
```

See [`harness/README.md`](harness/README.md) for settings and commands.
