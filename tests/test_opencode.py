import json
from pathlib import Path
import unittest

from examples.opencode_probe import difference, snapshot


class SnapshotTests(unittest.TestCase):
    def setUp(self):
        self.sample = json.loads(Path(__file__).with_name("opencode_usage.json").read_text())

    def test_real_snapshot_residual(self):
        self.assertEqual(len(self.sample["messages"]), 52)
        self.assertEqual(difference(self.sample), [490, 11, 0, 0, 0])

    def test_replay_strips_text_and_deduplicates(self):
        def tokens(row):
            a, b, c, d, e = row
            return dict(input=a, output=b, reasoning=c, cache=dict(read=d, write=e))

        root = Path.cwd()
        messages = [dict(type="assistant", id=str(i), finish="stop", content="private",
                         tokens=tokens(row)) for i, row in enumerate(self.sample["messages"])]
        export = dict(info=dict(id="local", location=dict(directory=str(root)),
                                tokens=tokens(self.sample["session"])), messages=messages * 2)
        self.assertEqual(snapshot(export, "local", root), self.sample)
        with self.assertRaises(ValueError):
            snapshot(export, "local", root.parent)
        with self.assertRaises(ValueError):
            snapshot(export, "other", root)
        export["messages"].append(dict(messages[0], tokens=tokens(self.sample["session"])))
        with self.assertRaises(ValueError):
            snapshot(export, "local", root)
        messages[0]["tokens"]["input"] = None
        with self.assertRaises(ValueError):
            snapshot(export, "local", root)
