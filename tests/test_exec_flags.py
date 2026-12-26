"""``codex exec`` gets its dedicated flags instead of deprecated ``-c`` settings."""

import unittest
from unittest.mock import patch

from codexapter.harness import exec_flags

OVERRIDES = ['model_provider="p"', 'model_reasoning_effort="low"', 'web_search="disabled"', "agents.enabled=false"]


def flags(extra, version=(0, 180, 0)):
    with patch("codexapter.harness.detect_version", return_value=version):
        return exec_flags(["codex"], OVERRIDES, extra)


class ExecFlagTests(unittest.TestCase):
    def test_exec_uses_flags(self):
        kept, extra = flags(["exec", "--json", "hi"])
        self.assertEqual(kept, ['model_provider="p"'])
        self.assertEqual(
            extra, ["exec", "--effort", "low", "--web-search", "disabled", "--no-subagents", "--json", "hi"]
        )

    def test_resume_keeps_the_setting_it_has_no_flag_for(self):
        kept, extra = flags(["exec", "resume", "--last"])
        self.assertEqual(kept, ['model_provider="p"', "agents.enabled=false"])
        self.assertEqual(extra[:4], ["exec", "resume", "--effort", "low"])
        kept, extra = flags(["exec", "--sandbox", "read-only", "resume", "--last"])
        self.assertIn("agents.enabled=false", kept)
        self.assertNotIn("--no-subagents", extra)

    def test_review_keeps_the_web_search_setting(self):
        kept, extra = flags(["exec", "review", "--uncommitted"])
        self.assertEqual(kept, ['model_provider="p"', 'web_search="disabled"', "agents.enabled=false"])
        self.assertEqual(extra, ["exec", "review", "--effort", "low", "--uncommitted"])

    def test_a_typed_flag_wins(self):
        kept, extra = flags(["exec", "--effort=high", "--subagents", "hi"])
        self.assertEqual(kept, ['model_provider="p"'])
        self.assertEqual(extra, ["exec", "--web-search", "disabled", "--effort=high", "--subagents", "hi"])

    def test_interactive_and_older_releases_are_unchanged(self):
        self.assertEqual(flags(["hi"]), (OVERRIDES, ["hi"]))
        self.assertEqual(flags(["exec", "hi"], (0, 167, 0)), (OVERRIDES, ["exec", "hi"]))
        self.assertEqual(flags(["exec", "hi"], None), (OVERRIDES, ["exec", "hi"]))


if __name__ == "__main__":
    unittest.main()
