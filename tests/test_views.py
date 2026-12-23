import json
import unittest

from harness import Bus, agent


class Views(Bus):
    def setUp(self):
        super().setUp()
        self.ok("task", "add", "--owner", "a", "--pri", "P1", "--from", "boss", "--no-bell", 'later "quoted" [x]')
        self.ok("task", "add", "--owner", "a", "--pri", "P0", "--from", "boss", "--no-bell", "waiting one")
        self.ok("task", "add", "--owner", "a", "--pri", "P2", "--from", "boss", "--no-bell", "lowest")
        self.ok("task", "update", "T2", "--status", "blocked", "--from", "a")
        self.ok("send", "--to", "a", "--from", "b", "--no-bell", "--topic", "Z", "hi")
        self.state["swarm"] = [{"rows": [{"name": "boss", "own": "self", "pane": "w1:p9", "pct": 30, "ours": 1.5},
                                         {"name": "a", "own": "owned", "pane": "w1:p1", "pct": 12, "ours": 0.25, "tool": "Bash x"}]}]
        self.state["agents"] = [agent("a", "w1:p1", "working"), agent("b", "w1:p2"), agent("boss", "w1:p9")]
        self.save()

    def test_now(self):
        before = self.files()
        d = {r["name"]: r for r in json.loads(self.ok("now", "--json"))["agents"]}
        self.assertEqual(d["a"]["main"]["id"], "T1", "blocked T2 must be skipped")
        self.assertEqual((d["a"]["state"], d["a"]["context_pct"], d["a"]["usd"], d["a"]["unread"], d["a"]["doing"]), ("working", 12, 0.25, 4, "Bash x"))
        self.assertEqual((d["b"]["state"], d["b"]["main"], d["b"]["unread"]), ("idle", None, 0))
        self.assertEqual(d["boss"]["state"], "idle", "an orchestrator with no bus pane is found through the swarm command")
        out = self.ok("now", "--group", "g")
        self.assertIn("T1 P1 open", out)
        self.assertNotIn("boss", out)
        self.assertIn("pinger: NOT RUNNING", out)
        self.assertEqual(self.files(), before, "now must not write")

    def test_now_without_helpers(self):
        self.state.update(herdr_exit=1, swarm_exit=1)
        self.save()
        out = self.ok("now")
        self.assertIn("herdr did not answer", out)
        self.assertIn("swarm command did not answer", out)

    def test_cost_column_only_where_something_is_billed(self):
        self.assertIn("COST", self.ok("now"))
        for row in self.state["swarm"][0]["rows"]:
            row["ours"] = 0.0
        self.save()
        out = self.ok("now")
        self.assertNotIn("COST", out)
        self.assertNotIn("$", out)

    def test_graph(self):
        before = self.files()
        out = self.ok("graph")
        self.assertRegex(out, r"a ──+1──+▶ boss   last \[T2\]\n +b ──+1──+▶ a      last")
        self.assertRegex(out, r"  b ──+1──+▶ a      last \[Z\]")
        self.assertRegex(out, r"▶ T1 P1 open")
        self.assertRegex(out, r"  T2 P0 blocked")
        m = self.ok("graph", "--mermaid")
        self.assertTrue(m.startswith("flowchart LR"))
        self.assertIn('later  quoted   x', m)
        self.assertEqual(self.files(), before, "graph must not write")
        self.ok("look", "a")
        self.assertEqual(self.files(), before, "look must not write")
        for bad in ("-1", "inf", "nan"):
            self.assertNotIn("Traceback", self.run_bus("graph", "--since", bad).stderr)
            self.assertEqual(self.run_bus("graph", "--since", bad).returncode, 2)
        self.assertNotEqual(self.run_bus("graph", "--group", "nope").returncode, 0)

    def test_look(self):
        self.assertIn("session tree for sid-a", self.ok("look", "a"))
        self.assertEqual(self.calls("zoe"), [["zoe", "inspect", "--provider", "claude", "sid-a"]])
        self.assertIn("sid-boss", self.ok("look", "boss"))
        self.ok("look", "a", "--open")
        self.assertIn("--no-focus", self.calls("herdr", "tab", "create")[0])
        self.assertEqual(self.calls("herdr", "pane", "run"), [["herdr", "pane", "run", "w9:p9", "zoe --provider claude --follow sid-a"]])

    def test_live_graph_runs_nothing_free_form(self):
        name = "x'; echo y"
        self.cfg["agents"][name] = {"pane": "w1:p1"}
        self.state["agents"][0].update(name=name, agent_session={"agent": "claude", "kind": "id", "value": "sid; echo z"})
        self.save()
        self.ok("look", name, "--open")
        self.assertEqual(self.calls("herdr", "pane", "run")[0][-1], "zoe --provider claude --follow 'sid; echo z'")
        self.assertIn("zoe agent", self.calls("herdr", "tab", "create")[0])

    def test_look_failures_are_plain(self):
        (self.dir / "bin/zoe").unlink()
        self.state["agents"] = [agent("a", "w1:p1"), {**agent("b", "w1:p2"), "agent_session": None}]
        self.save()
        for name, text in (("boss", "no running agent"), ("zz", "unknown agent")):
            self.look_fails(text, name)
        self.look_fails("needs zoetrope", "a", "--open")
        self.assertEqual(self.calls("herdr", "tab", "create"), [])
        self.state["read_exit"] = 1
        self.save()
        self.look_fails("could not read the screen of a", "a")
        del self.state["read_exit"]
        self.state["read_hangs"] = 20
        self.save()
        whole = self.tool.read_text()
        self.assertEqual(whole.count("timeout: int = 10)"), 1)
        self.tool.write_text(whole.replace("timeout: int = 10)", "timeout: int = 1)"))
        self.look_fails("could not read the screen of a", "a")

    def test_look_does_not_show_another_agent_in_the_pane(self):
        self.state["agents"] = [agent("b", "w1:p1")]
        self.save()
        for zoe in (True, False):
            if not zoe:
                (self.dir / "bin/zoe").unlink()
            for more in ((), ("--open",)):
                with self.subTest(zoe=zoe, more=more):
                    self.look_fails("a cannot be shown: its pane now runs b", "a", *more)
        self.assertEqual([self.calls("zoe"), self.calls("herdr", "pane", "read"), self.calls("herdr", "tab", "create")], [[], [], []])

    def test_look_needs_a_session_for_its_tree(self):
        self.state["agents"] = [{**agent("b", "w1:p2"), "agent_session": None}]
        self.save()
        self.look_fails("no Claude or Codex session", "b")

    def test_look_without_zoetrope_shows_the_screen(self):
        (self.dir / "bin/zoe").unlink()
        self.state["agents"] = [{**agent("b", "w1:p2"), "agent_session": None}]
        self.state["screens"] = {"w1:p2": "\n  API Error: \x1b[31mConnection refused  \n\n> try again\n"}
        self.save()
        self.assertEqual(self.ok("look", "b").splitlines(), ["The screen of b now:", "  API Error:  [31mConnection refused", "> try again"])

    def look_fails(self, text, *args):
        r = self.run_bus("look", *args)
        self.assertEqual(r.returncode, 1)
        self.assertIn(text, r.stderr)
        self.assertNotIn("Traceback", r.stderr)

    def test_help(self):
        out = self.ok("help")
        for word in ("EVERY TURN", "WHICH COMMAND", "TRAPS"):
            self.assertIn(word, out)
        for cmd in ("send", "broadcast", "read", "peek", "who", "board", "task", "subscribe", "unsubscribe", "publish", "now", "look", "graph", "ping"):
            self.assertIn(f"agent-bus {cmd}", self.ok("help", cmd))
            self.assertIn(f"agent-bus {cmd}", self.ok("-h"))


if __name__ == "__main__":
    unittest.main()
