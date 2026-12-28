import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import extract_model  # noqa: E402

MEASURES = [{"name": f"Measure {i}", "tableName": "KPI"} for i in range(450)]
COLUMNS = [{"name": f"Column {i}", "tableName": "TableA"} for i in range(320)]


class FakeClient:
    """Like the real server: a list stops at 200 items unless maxResults says otherwise."""

    def __init__(self, **_):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass

    def call_tool(self, tool, arguments):
        request = arguments["request"]
        items = {"measure_operations": MEASURES, "column_operations": COLUMNS}.get(tool, [])
        if request["operation"] == "List":
            return {"data": items[:request.get("filter", {}).get("maxResults", 200)]}
        if request["operation"] == "Get" and "references" in request:
            return {"results": [{"data": ref} for ref in request["references"]]}
        return {}


class ExtractTest(unittest.TestCase):
    def test_large_model_is_read_completely(self):
        with tempfile.TemporaryDirectory() as tmp, \
                patch.object(extract_model, "PowerBIMCPClient", FakeClient), \
                patch.object(extract_model, "connect_to_model", return_value={}):
            model = extract_model.extract_full_model("", Path(tmp) / "model.json")
        self.assertEqual((len(model["measures"]), len(model["columns"])), (450, 320))


if __name__ == "__main__":
    unittest.main()
