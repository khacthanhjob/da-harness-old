import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
from pbi_mcp_client import PowerBIMCPClient  # noqa: E402


def text(value):
    return {"type": "text", "text": value}


def resource(value):
    return {"type": "resource", "resource": {"uri": "trace://1/events.json", "text": value}}


class AnswerTest(unittest.TestCase):
    def answer(self, *content, error=False):
        client = PowerBIMCPClient.__new__(PowerBIMCPClient)  # without starting the server
        client._request = lambda method, params: {"content": list(content), "isError": error}
        return client.call_tool("tool")

    def test_text_and_embedded_file(self):
        self.assertEqual(self.answer(text('{"a": 1}')), {"a": 1})
        self.assertEqual(self.answer(resource('{"events": [1]}')), {"events": [1]})
        self.assertEqual(self.answer(resource("Group\r\nGroup A")), "Group\r\nGroup A")
        self.assertEqual(self.answer(text('{"a": 1}'), resource("more")), {"a": 1})  # as before
        self.assertEqual(self.answer(), "")

    def test_error(self):
        with self.assertRaises(RuntimeError):
            self.answer(text("wrong"), error=True)


if __name__ == "__main__":
    unittest.main()
