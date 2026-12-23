"""Keep the hosted Mac run separate while testing the same package on both platforms."""
import re
import unittest
from pathlib import Path

WORKFLOWS = Path(__file__).resolve().parents[1] / ".github" / "workflows"


class Workflows(unittest.TestCase):
    def test_linux_on_pull_requests_and_main_mac_nightly_and_by_hand(self):
        linux = (WORKFLOWS / "test.yml").read_text()
        self.assertNotIn("macos-", linux)
        mac = (WORKFLOWS / "test-macos.yml").read_text()

        def triggers(text):
            return text.split("\non:\n", 1)[1].split("\npermissions:", 1)[0].strip()

        self.assertEqual(triggers(linux), "push:\n    branches: [main]\n  pull_request:\n  workflow_dispatch:")
        self.assertRegex(triggers(mac), r'^schedule:\n    - cron: "[0-9]+ [0-9]+ \* \* \*"\n  workflow_dispatch:$')
        self.assertNotIn("pull_request", mac)
        for text, platform in ((linux, "ubuntu-24.04"), (mac, "macos-latest")):
            self.assertEqual(re.findall(r"^ +os: \[([^\]]+)\]", text, re.M), [platform])
            self.assertIn("permissions:\n  contents: read", text)
        self.assertEqual(linux.split("\njobs:\n")[1].replace("ubuntu-24.04", "macos-latest"), mac.split("\njobs:\n")[1])
        self.assertIn('python: ["3.9", "3.15"]', mac)
        self.assertIn("run: python tests/run.py", mac)
        self.assertIn('"$RUNNER_TEMP/venv/bin/agent-bus" help', mac)

    def test_only_newer_pull_request_runs_cancel_earlier_checks(self):
        linux = (WORKFLOWS / "test.yml").read_text()
        concurrency = linux.split("\nconcurrency:\n", 1)[1].split("\n\n", 1)[0]
        self.assertEqual(
            concurrency,
            "  group: tests-${{ github.event_name == 'pull_request' && github.ref || github.sha }}\n"
            "  cancel-in-progress: ${{ github.event_name == 'pull_request' }}",
        )
