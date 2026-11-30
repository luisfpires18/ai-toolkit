"""The version in code, the changelog and the CLI contract agree."""
import importlib.util
import io
import re
import unittest
from contextlib import redirect_stderr
from pathlib import Path

import asset

TOOLKIT = Path(asset.__file__).resolve().parent
CLI_SPEC = importlib.util.spec_from_file_location("asset_cli", TOOLKIT / "cli.py")
cli = importlib.util.module_from_spec(CLI_SPEC)
CLI_SPEC.loader.exec_module(cli)


class VersionTest(unittest.TestCase):
    def test_version_equals_the_newest_changelog_entry(self):
        entries = re.findall(r"^## (\d+\.\d+\.\d+) - \d{4}-\d{2}-\d{2}$", (TOOLKIT / "CHANGELOG.md").read_text(), re.M)
        self.assertTrue(entries, "CHANGELOG.md has no '## X.Y.Z - date' entry")
        self.assertEqual(asset.__version__, entries[0])


class CliContractTest(unittest.TestCase):
    def test_unknown_flag_exits_2_with_argparse_error(self):
        for argv in (["provenance", "--bogus"], ["source", "x", "--yse"], ["engine", "smoke", "--nope"]):
            err = io.StringIO()
            with redirect_stderr(err), self.assertRaises(SystemExit) as raised:
                cli.main(argv)
            self.assertEqual(raised.exception.code, 2, argv)
            self.assertIn("unrecognized arguments", err.getvalue())

    def test_api_md_lists_every_command_and_flag_of_the_parser(self):
        api = (TOOLKIT / "API.md").read_text()
        section = api.split("## CLI")[1].split("\n## ")[0]
        lines = [l for l in section.splitlines() if l.startswith("- `")]
        subparsers = next(a for a in cli.parser()._actions if a.dest == "command").choices
        for name, sub in subparsers.items():
            flags = {o for a in sub._actions for o in a.option_strings if o != "-h" and o != "--help"}
            if name == "engine":
                sub = next(a for a in sub._actions if a.dest == "action").choices["smoke"]
                name, flags = "engine smoke", {o for a in sub._actions for o in a.option_strings if o != "-h"}
            mine = [l for l in lines if l.startswith(f"- `{name} ")]
            self.assertTrue(mine, f"API.md has no line for '{name}'")
            for flag in flags - {"--help"}:
                self.assertTrue(any(flag in l for l in mine), f"API.md omits {flag} of '{name}'")


if __name__ == "__main__":
    unittest.main()
