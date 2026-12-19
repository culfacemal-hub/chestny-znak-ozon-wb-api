import json
import os
import subprocess
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from chestny_znak import codes, datamatrix, suz  # noqa: E402

CODE = "0104601234567893215Abc!De\x1d91EE10\x1d92" + "A" * 44


class Codes(unittest.TestCase):
    def test_parse(self):
        p = codes.parse(CODE.replace("\x1d", "<GS>"))
        self.assertEqual(p["gtin"], "04601234567893")
        self.assertEqual(p["serial"], "5Abc!De")
        self.assertEqual(p["key91"], "EE10")
        self.assertEqual(p["cis"], "01046012345678932" + "15Abc!De")

    def test_lost_gs(self):
        p = codes.parse(CODE.replace("\x1d", ""), serial_len=7)
        self.assertEqual(p["serial"], "5Abc!De")
        self.assertEqual(p["key91"], "EE10")

    def test_gtin(self):
        self.assertTrue(codes.gtin_valid("4601234567893"))
        self.assertFalse(codes.gtin_valid("04601234567890"))
        with self.assertRaises(ValueError):
            codes.parse("0104601234567890215Abc")


class Matrix(unittest.TestCase):
    def test_square_and_pdf(self):
        m = datamatrix.matrix(CODE)
        self.assertEqual(len(m), len(m[0]))
        self.assertTrue(datamatrix.pdf([CODE, CODE]).startswith(b"%PDF"))
        self.assertIn("<svg", datamatrix.svg(CODE))


class Suz(unittest.TestCase):
    def test_order_body(self):
        body = json.loads(suz.order_body("bio", [{"gtin": "04601234567893", "quantity": 5}], 1))
        self.assertEqual(body["attributes"]["releaseMethodType"], "PRODUCTION")
        with self.assertRaises(ValueError):
            suz.order_body("bio", [{"gtin": "1", "quantity": 1}], 1, release_method="CROSSBORDER")


class Mcp(unittest.TestCase):
    def test_stdio(self):
        msgs = [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
                {"jsonrpc": "2.0", "method": "notifications/initialized"},
                {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
                {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                 "params": {"name": "marking_faq", "arguments": {"question": "почему simpleSignIn 403"}}}]
        out = subprocess.run([sys.executable, os.path.join(ROOT, "mcp", "chestny_znak_mcp.py")],
                             input="\n".join(json.dumps(m) for m in msgs), capture_output=True, text=True, check=True)
        replies = [json.loads(line) for line in out.stdout.splitlines()]
        self.assertEqual(len(replies), 3)
        self.assertEqual(len(replies[1]["result"]["tools"]), 4)
        self.assertIn("403", replies[2]["result"]["content"][0]["text"])


if __name__ == "__main__":
    unittest.main()
