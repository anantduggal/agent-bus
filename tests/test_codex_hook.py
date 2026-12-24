"""A private Codex window polls a long-running tool while a message arrives."""
import contextlib
import io
import itertools
import json
import shlex
import sys
from unittest.mock import Mock, patch

from test_activity import CODEX, SessionBus


class CodexHook(SessionBus):
    def setUp(self):
        super().setUp()
        self.event("task_started", "work")
        self.bus["agent_dir"]("b")
        self.bus["defer_bell"] = Mock(return_value=4242)
        self.queue_cli = self.bus["ring_codex"]
        self.bus["ring_codex"] = Mock(return_value="")
        self.bus["codex_link"] = Mock(side_effect=FileNotFoundError)

    def hook(self, event="PreToolUse", call="one", session=CODEX):
        stdin = dict(hook_event_name=event, tool_use_id=call, session_id=session, turn_id="work",
                     tool_name="Bash", tool_input={"command": "not part of a bell"})
        with patch.object(sys, "stdin", io.StringIO(json.dumps(stdin))), contextlib.redirect_stderr(io.StringIO()):
            try:
                line = self.command("codex-hook")
            except SystemExit as e:
                self.fail(f"the registered hook did not run: {e}")
        if not line:
            return ""
        result = json.loads(line)["hookSpecificOutput"]
        self.assertEqual(result["hookEventName"], event)
        return result["additionalContext"]

    def send(self, *args):
        return self.command("send", "--from", "a", "--to", "b", *args, "private message")

    def test_generated_hooks_use_the_same_isolated_program(self):
        with contextlib.redirect_stderr(io.StringIO()):
            try:
                events = json.loads(self.command("codex-hooks"))["hooks"]
            except SystemExit:
                self.fail("no generated entries")
        self.assertEqual(set(events), {"PreToolUse", "PostToolUse"})
        for event, groups in events.items():
            entry, = groups[0]["hooks"]
            self.assertEqual(entry.get("async", False), event == "PreToolUse")
            self.assertEqual(shlex.split(entry["command"]), [self.bus["__file__"], "codex-hook"])

    def test_mail_during_a_command_reaches_the_background_hook_once(self):
        with patch("time.sleep") as sleep:
            sleep.side_effect = lambda seconds: self.send() if sleep.call_count == 1 else self.fail("missed the mail")
            line = self.hook()
        self.assertIn("1 unread for b from a", line)
        self.assertNotIn("private message", line)
        self.assertNotIn("not part", line)
        self.bus["ring_codex"].assert_not_called()
        self.assertEqual(self.hook("PostToolUse"), "")
        self.assertIn("private message", self.command("read", "--me", "b"))
        self.assertEqual(self.hook("PostToolUse"), "")

    def test_two_commands_and_no_waiter_after_completion(self):
        def complete(_):
            self.assertEqual(step.call_count, 1, "command completion must release its waiter")
            self.assertEqual(self.hook("PostToolUse"), "")
        with patch("time.sleep", side_effect=complete) as step:
            self.assertEqual(self.hook(), "")
            self.assertEqual(step.call_count, 1)
        with patch("time.sleep", side_effect=lambda _: self.send() if sent.call_count == 1 else self.fail("no context")) as sent:
            self.assertIn("unread for b", self.hook(call="two"))

    def test_turn_end_stops_the_waiter(self):
        def end(_):
            self.assertEqual(step.call_count, 1, "turn ended but the listener stayed")
            self.event("task_complete", "work")
        with patch("time.sleep", side_effect=end) as step:
            self.assertEqual(self.hook(), "")
        self.assertEqual(step.call_count, 1)
        self.send()
        self.bus["ring_codex"].assert_called_once()

    def test_a_listener_ends_when_codex_is_gone(self):
        """Codex was closed or crashed in the middle of a command: its log never tells of an end."""
        self.bus["writers"] = lambda path: []
        clock = itertools.count(0, 10)
        with patch("time.monotonic", side_effect=lambda: next(clock)), \
                patch("time.sleep", side_effect=lambda _: None if step.call_count < 20 else self.fail("it listens for nobody")) as step:
            self.assertEqual(self.hook(), "")

    def test_a_hook_that_is_ended_while_it_rings_for_others_has_claimed_nothing(self):
        """Codex gives a hook 30 seconds, and a ring for somebody else can take as long."""
        self.send()
        with patch.dict(self.bus, relay_bells=Mock(side_effect=KeyboardInterrupt)), self.assertRaises(KeyboardInterrupt):
            self.hook("PostToolUse")
        self.assertIn("1 unread for b", self.hook("PostToolUse", call="two"))

    def test_a_line_queued_before_the_hooks_were_there_comes_alone(self):
        self.send()
        with patch.dict(self.bus, codex_queue_has=lambda session, name: True):
            self.assertEqual(self.hook("PostToolUse"), "", "it comes at the end of the turn")

    def test_read_only_other_chat_and_quiet_send_get_no_context(self):
        self.send("--no-bell")
        with patch("time.sleep", side_effect=lambda _: self.event("turn_aborted", "work") if step.call_count == 1
                   else self.fail("turn aborted but the listener stayed")) as step:
            self.assertEqual(self.hook(), "")
        self.send()
        self.assertEqual(self.hook(session=CODEX.replace("2", "3")), "")

    def test_background_listener_cannot_cross_into_a_new_turn(self):
        def new_turn(_):
            self.assertEqual(step.call_count, 1, "missed the change of turn")
            self.event("task_complete", "work")
            self.event("task_started", "next")
        with patch("time.sleep", side_effect=new_turn) as step:
            self.assertEqual(self.hook(), "")

    def test_parallel_build_takes_over_when_short_command_finishes(self):
        with contextlib.ExitStack() as group:
            group.enter_context(self.bus["locked"](self.bus["hook_lock"]("b", CODEX)))
            def step(_):
                if slept.call_count == 1:
                    self.assertEqual(self.hook("PostToolUse", call="short"), "")
                    group.close()
                elif slept.call_count == 2:
                    self.send()
                else:
                    self.fail("the longer command lost its listener")
            with patch("time.sleep", side_effect=step) as slept:
                self.assertIn("1 unread for b", self.hook(call="build"))
        self.assertFalse(self.bus["hook_waiting"]("b", CODEX))

    def test_last_post_returns_the_line_before_the_model_answers(self):
        with self.bus["locked"](self.bus["hook_lock"]("b", CODEX)):
            self.send()
            self.assertIn("1 unread for b", self.hook("PostToolUse"))
        self.assertEqual(self.hook("PostToolUse", call="other"), "")

    def test_unseen_async_context_queues_once_after_turn_end(self):
        with patch("time.sleep", side_effect=lambda _: self.send()):
            self.assertIn("1 unread for b", self.hook())
        self.event("task_complete", "work")
        self.command("bell", "--to", "b")
        self.assertEqual(self.bus["ring_codex"].call_count, 1)

    def follow(self, complete, elapsed=1):
        worker = self.bus["defer_bell"].call_args
        self.assertIn("follow", worker.kwargs)
        def wake(_):
            self.assertEqual(sleep.call_count, 1, "observer stayed after the turn or read")
            clock.return_value = elapsed
            complete()
        with patch("time.sleep", side_effect=wake) as sleep, patch("time.monotonic", return_value=0) as clock:
            self.command("bell", "--to", "b", "--follow", worker.kwargs["follow"])

    def test_late_unseen_context_survives_a_long_build(self):
        with patch("time.sleep", side_effect=lambda _: self.send()):
            self.assertIn("1 unread for b", self.hook())
        self.follow(lambda: self.event("task_complete", "work"), 1201)
        self.bus["ring_codex"].assert_called_once()

    def test_read_before_observer_wakes_cancels_delivery(self):
        with patch("time.sleep", side_effect=lambda _: self.send()):
            self.assertIn("1 unread for b", self.hook())
        self.follow(lambda: self.command("read", "--me", "b"))
        self.bus["ring_codex"].assert_not_called()

    def test_private_window_without_daemon_claims_mail_before_command(self):
        self.command("codex-hooks", "--install")
        self.send()
        self.bus["ring_codex"].assert_not_called()
        self.assertIn("1 unread for b", self.hook())
        self.assertEqual(self.hook("PostToolUse"), "")

    def test_private_turn_without_tools_queues_at_completion(self):
        self.command("codex-hooks", "--install")
        self.send()
        self.bus["ring_codex"].assert_not_called()
        self.follow(lambda: self.event("task_complete", "work"))
        self.bus["ring_codex"].assert_called_once()

    def test_a_dead_observer_is_replaced_and_the_line_comes_once(self):
        """Its process was stopped, the turn ends, and nobody sends again. The background `wait` of a Claude Code session goes on."""
        self.bus["hooks_installed"] = lambda: True
        self.assertIn("end of its turn", self.send())
        self.dead.add(4242)
        self.event("task_complete", "work")
        self.bus["ring_codex"].assert_not_called()
        self.bus["defer_bell"] = Mock(return_value=4243)
        for _ in range(2):  # it looks again and again
            self.bus["tell_rest"]()
        self.bus["defer_bell"].assert_called_once()
        with patch("time.sleep"):
            self.bus["observe_bell"]("b", self.bus["defer_bell"].call_args.kwargs["follow"], False)
        self.bus["ring_codex"].assert_called_once()

    def test_idle_private_window_still_gets_a_queue_line(self):
        self.command("codex-hooks", "--install")
        self.event("task_complete", "work")
        self.send()
        self.bus["ring_codex"].assert_called_once()

    def test_urgent_typed_prompt_is_not_spoken_again_by_the_hook(self):
        with self.bus["config_change"]() as cfg:
            cfg["agents"]["b"]["pane"] = "w1:p2"
        self.bus["box_problem"] = lambda *_: ""
        with patch("subprocess.run", return_value=Mock(returncode=0)):
            self.assertIn("bell rung on w1:p2", self.send("--urgent"))
        self.assertEqual(self.hook("PostToolUse"), "")

    def test_private_process_exit_without_a_turn_end_releases_the_observer(self):
        self.command("codex-hooks", "--install")
        self.send()
        def close():
            self.bus["writers"] = lambda _: []
        self.follow(close, 1201)
        self.bus["ring_codex"].assert_called_once()

    def queued_before_command(self, taken=False):
        self.queue = []
        def call(method, **params):
            self.assertEqual(params["threadId"], CODEX)
            if method == "thread/read":
                return {"thread": {"id": CODEX, "status": {"type": "notLoaded"}}}
            if method == "thread/queue/add":
                self.queue.append(dict(params, id="waiting"))
                return {"queuedSubmission": self.queue[0]}
            if method == "thread/queue/list":
                return {"data": self.queue, "nextCursor": None}
            if method == "thread/queue/delete":
                self.assertEqual(params["queuedSubmissionId"], "waiting")
                self.queue.clear()
                return {"deleted": not taken}
            self.fail(method)
        self.bus["codex_link"] = lambda: contextlib.nullcontext(call)
        self.send()
        self.assertEqual(len(self.queue), 1)

    def test_mail_before_long_command_moves_from_queue_to_next_poll(self):
        self.queued_before_command()
        self.assertIn("1 unread for b", self.hook())
        self.assertEqual(self.queue, [])
        self.assertEqual(self.hook("PostToolUse"), "")

    def test_a_queue_claim_racing_the_hook_wins(self):
        self.queued_before_command(taken=True)
        self.assertEqual(self.hook(), "")
        self.assertEqual(self.queue, [])
        self.assertEqual(self.hook("PostToolUse"), "")

    def test_an_edited_queue_line_cannot_be_withdrawn_by_the_hook(self):
        self.queued_before_command()
        self.queue[0]["input"][0]["text"] = "my own new request"
        self.assertEqual(self.hook(), "")
        self.assertEqual(len(self.queue), 1)

    def cli_queues(self):
        self.bus["ring_codex"] = self.queue_cli
        with patch.dict(self.bus, active_turn=lambda session: ""), \
                patch("subprocess.run", return_value=Mock(returncode=0, stdout=f"Queued message ours for thread {CODEX}.")):
            self.send()

    def test_without_the_hooks_the_bus_keeps_no_receipt_of_a_queued_line(self):
        """Whoever has not installed them gets what they got before, in every turn that ends early, too."""
        self.cli_queues()
        self.assertEqual(self.bus["live_receipt"]("b", CODEX), {})

    def test_cli_uses_the_printed_item_id_even_among_identical_lines(self):
        self.command("codex-hooks", "--install")
        self.cli_queues()
        text = self.bus["bell_line"]("b", [{"from": "a"}])
        items = [dict(id=i, clientUserMessageId=i+"-client", input=[dict(type="text", text=text)]) for i in ("other", "ours")]
        def call(method, **params):
            if method == "thread/queue/list":
                return {"data": items}
            self.assertEqual(method, "thread/queue/delete")
            self.assertEqual(params["queuedSubmissionId"], "ours")
            items.pop()
            return {"deleted": True}
        self.bus["codex_link"] = lambda: contextlib.nullcontext(call)
        self.assertIn("1 unread for b", self.hook())
        self.assertEqual([row["id"] for row in items], ["other"])

    def test_seen_context_is_not_queued_at_turn_end(self):
        with patch("time.sleep", side_effect=lambda _: self.send()):
            line = self.hook()
        self.append("response_item", {"type": "message", "role": "developer", "content": [{"text": line}],
                    "internal_chat_message_metadata_passthrough": {"content_item_kinds": ["hooks.additional_context"]}})
        self.event("task_complete", "work")
        self.command("bell", "--to", "b")
        self.bus["ring_codex"].assert_not_called()

    def test_post_rings_for_a_sandboxed_sender(self):
        self.bus["ring_session"] = Mock(return_value=self.bus["BARRED"])
        self.bus["pinger_running"] = lambda: False
        with patch.dict(self.bus, post=Mock(return_value=""), someone_waits=lambda _: False,
                        sessions_here=lambda: ("", CODEX)):
            self.command("send", "--from", "b", "--to", "a", "hello")
        self.bus["ring_session"] = delivered = Mock(return_value="")
        self.hook("PostToolUse")
        self.hook("PostToolUse", call="other")
        self.assertEqual(delivered.call_count, 1)

    def test_post_leaves_another_senders_relay_to_its_sender(self):
        with patch.dict(self.bus, post=Mock(return_value=""), someone_waits=lambda _: False,
                        sessions_here=lambda: ("", CODEX.replace("2", "3")), ring_session=Mock(return_value=self.bus["BARRED"]),
                        pinger_running=lambda: False):
            self.command("send", "--from", "third", "--to", "a", "hello")
        self.bus["ring_session"] = delivered = Mock(return_value="")
        self.hook("PostToolUse")
        delivered.assert_not_called()
        self.bus["relay_bells"]()
        self.assertEqual(delivered.call_count, 1)

    def test_install_and_remove_leave_the_users_other_hook_and_never_trust(self):
        folder = self.root / ".codex"
        path = folder / "hooks.json"
        user = {"hooks": [{"type": "command", "command": "another-tool"}]}
        path.write_text(json.dumps({"hooks": {"PostToolUse": [user]}}))
        settings = folder / "config.toml"
        settings.write_text("# unchanged\n")
        try:
            for _ in range(2):
                self.command("codex-hooks", "--install")
        except SystemExit:
            self.fail("no installer")
        wanted = json.loads(self.command("codex-hooks"))["hooks"]
        wanted["PostToolUse"].insert(0, user)
        self.assertEqual(json.loads(path.read_text()), {"hooks": wanted})
        self.assertIn("Removed", self.command("codex-hooks", "--remove"))
        self.assertEqual(json.loads(path.read_text()), {"hooks": {"PostToolUse": [user]}})
        self.assertIn("If you moved agent-bus", self.command("codex-hooks", "--remove"))
        self.assertEqual(settings.read_text(), "# unchanged\n")

    def test_bad_hook_file_is_not_replaced(self):
        path = self.root / ".codex/hooks.json"
        for data in ("{", '{"hooks":{"PreToolUse":{}}}'):
            path.write_text(data)
            with self.assertRaises((SystemExit, self.bus["Damaged"])):
                self.command("codex-hooks", "--install")
            self.assertEqual(path.read_text(), data)

    def test_failed_install_leaves_only_the_original_file(self):
        folder = self.root / ".codex"
        path = folder / "hooks.json"
        path.write_text("{}")
        before = set(folder.iterdir())
        with patch("os.replace", side_effect=OSError("interrupted")), self.assertRaises(OSError):
            self.command("codex-hooks", "--install")
        self.assertEqual(path.read_text(), "{}")
        self.assertEqual(set(folder.iterdir()), before)

    def test_install_does_not_follow_a_link(self):
        path = self.root / ".codex/hooks.json"
        other = self.root / "other.json"
        other.write_text("{}")
        path.symlink_to(other)
        with self.assertRaises((SystemExit, self.bus["Unsafe"])):
            self.command("codex-hooks", "--install")
        self.assertTrue(path.is_symlink())
        self.assertEqual(other.read_text(), "{}")
