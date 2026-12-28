import json
from pathlib import Path
import subprocess
import sys
import unittest

PROBE = Path(__file__).resolve().parents[1] / "examples" / "m0_probe.py"


class ProbeTests(unittest.TestCase):
    def run_probe(self, mode, data=b""):
        result = subprocess.run(
            [sys.executable, PROBE, mode], input=data, capture_output=True,
            timeout=5, check=True,
        )
        self.assertEqual(result.stderr, b"")
        return result.stdout

    def test_context_only_matches_explicit_preflight(self):
        # Reduced official UserPromptSubmit example, not a real session.
        event = {
            "hook_event_name": "UserPromptSubmit",
            "prompt": "Write a function to calculate the factorial of a number",
        }
        advice = self.run_probe("preflight").decode().strip()
        self.assertTrue(advice)
        output = self.run_probe("hook", json.dumps(event).encode())
        self.assertNotIn(event["prompt"].encode(), output)
        self.assertEqual(json.loads(output), {"hookSpecificOutput": {
            "hookEventName": "UserPromptSubmit",
            "additionalContext": advice,
        }})

    def test_invalid_and_unrelated_inputs_pass_silently(self):
        for data in (
            b"\xff", b"{", b"[]", b"[" * 2000, b" " * 65537 + b"{}",
            b'{"hook_event_name":"Stop","prompt":"private"}',
            b'{"hook_event_name":"UserPromptSubmit","prompt":null}',
        ):
            with self.subTest(size=len(data)):
                self.assertEqual(self.run_probe("hook", data), b"")
