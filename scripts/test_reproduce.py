"""Regression tests for the public rejection oracle; no EDA or model needed."""
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from reproduce import REJECTIONS, valid_rejection


class RejectionOracleTests(unittest.TestCase):
    def test_intended_reason_required(self):
        with TemporaryDirectory() as folder:
            target = Path(folder) / "output"
            for name, fragments in REJECTIONS.items():
                good = "设计失败：" + "；".join(fragments)
                with self.subTest(name=name):
                    self.assertTrue(valid_rejection(name, subprocess.CompletedProcess([], 1, "", good), target))
                    self.assertFalse(valid_rejection(name, subprocess.CompletedProcess([], 2, "", good), target))
                    self.assertFalse(valid_rejection(name, subprocess.CompletedProcess([], 1, "", "设计失败：JSON格式错误"), target))
                    self.assertFalse(valid_rejection(name, subprocess.CompletedProcess([], 1, "", "Traceback (most recent call last):\n"+good), target))
                    self.assertFalse(valid_rejection(name, subprocess.CompletedProcess([], 1, "", "RuntimeError: crashed"), target))
                    target.mkdir()
                    (target / "design.json").write_text("{}", encoding="utf-8")
                    self.assertFalse(valid_rejection(name, subprocess.CompletedProcess([], 1, "", good), target))
                    (target / "design.json").unlink()
                    target.rmdir()


if __name__ == "__main__":
    unittest.main()
