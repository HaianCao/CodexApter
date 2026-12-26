import contextlib
import io
import unittest
from unittest.mock import patch

from codexapter.cli import main
from codexapter.config import Config, ModelAlias, Provider


class CliTests(unittest.TestCase):
    def test_help_uses_new_command_name(self):
        output = io.StringIO()
        with (
            patch("sys.argv", ["codex-ca", "--help"]),
            contextlib.redirect_stdout(output),
            self.assertRaises(SystemExit),
        ):
            main()
        self.assertIn("usage: codex-ca", output.getvalue())

    def _config(self):
        return Config(providers={"demo": Provider("demo", "Demo", "https://example.test/v1")})

    def test_doctor_returns_nonzero_for_failed_check(self):
        config = self._config()
        with (
            patch("codexapter.cli.load", return_value=config),
            patch("codexapter.cli.doctor", return_value=[("Responses", "FAIL: HTTP 404")]),
        ):
            self.assertEqual(main(["doctor", "-p", "demo", "-m", "test-model"]), 1)

    def test_doctor_returns_zero_for_warnings_without_failure(self):
        config = self._config()
        with (
            patch("codexapter.cli.load", return_value=config),
            patch("codexapter.cli.doctor", return_value=[("Model discovery", "WARN: unavailable")]),
        ):
            self.assertEqual(main(["doctor", "-p", "demo", "-m", "test-model"]), 0)

    def test_models_list_asks_the_provider_and_names_aliases(self):
        config = self._config()
        config.defaults.provider = "demo"
        config.models["fast"] = ModelAlias("fast", "demo", "vendor/small")
        for arguments in (["models", "list"], ["models", "list", "-p", "demo"]):
            output = io.StringIO()
            with (
                patch("codexapter.cli.load", return_value=config),
                patch("codexapter.cli.fetch_models", return_value=["vendor/large", "vendor/small"]),
                contextlib.redirect_stdout(output),
            ):
                self.assertEqual(main(arguments), 0)
            self.assertEqual(output.getvalue().splitlines(), ["vendor/large", "vendor/small", "fast\tvendor/small"])

    def test_doctor_contacts_nobody_without_permission(self):
        with (
            patch("codexapter.cli.load", return_value=self._config()),
            patch("codexapter.diagnostics.fetch_models", side_effect=AssertionError),
            patch("codexapter.diagnostics._open", side_effect=AssertionError),
        ):
            self.assertEqual(main(["doctor", "-p", "demo", "-m", "test-model"]), 0)


if __name__ == "__main__":
    unittest.main()
