"""A Codex server and its UI can change state between any two requests."""
import contextlib
import io
import json
import stat
from unittest.mock import MagicMock, Mock, patch

from test_activity import CODEX, SessionBus


class LiveCodex(SessionBus):
    def setUp(self):
        super().setUp()
        self.state = "active"
        self.starts, self.queue, self.seen = [], [], []
        self.ticks = []
        self.refusals = []
        self.requests = 0
        self.original_link = self.bus["codex_link"]
        self.original_defer = self.bus["defer_bell"]
        self.policy = self.bus["STEER_ORDINARY"]
        self.bus["STEER_ORDINARY"] = True  # Exercise the immediate mode under either shipping default.
        self.bus["codex_link"] = lambda: contextlib.nullcontext(self.request)
        self.bus["ring_codex"] = lambda *args: self.fail("fell back to the end-of-turn queue")
        self.bus["defer_bell"] = lambda *args, **kwargs: self.fail("unexpected deferred bell")
        self.use(patch("time.sleep", self.tick))

    def tick(self, seconds):
        self.assertTrue(self.ticks, "a queued prompt was left waiting")
        self.ticks.pop(0)()

    def consume(self):
        self.seen.append(self.queue.pop(0)["input"][0]["text"])

    def request(self, method, **params):
        self.requests += 1
        self.assertLess(self.requests, 100, "repeated the same submission")
        self.assertEqual(params["threadId"], CODEX)
        if method == "thread/read":
            return {"thread": {"id": CODEX, "status": {"type": self.state}}}
        if method == "turn/start":
            self.starts.append(params)
            if self.refusals:
                raise self.bus["CodexRefusal"](self.refusals.pop(0))
            self.seen.append(params["input"][0]["text"])
            return {"turn": {"id": "live"}}
        if method == "thread/queue/add":
            item = {"id": "our-bell", "input": params["input"], "clientUserMessageId": params["clientUserMessageId"]}
            self.queue.append(item)
            return {"queuedSubmission": item}
        if method == "thread/queue/list":
            return {"data": list(self.queue), "nextCursor": None}
        if method == "thread/queue/delete":
            self.assertEqual(params["queuedSubmissionId"], "our-bell")
            if not self.queue:
                return {"deleted": False}
            self.queue.pop(0)
            return {"deleted": True}
        self.fail(method)

    def send(self, *flags):
        return self.command("send", "--to", "b", "--from", "a", "private mail", *flags)

    def test_urgent_goes_into_the_turn_even_if_ordinary_mail_waits(self):
        self.bus["STEER_ORDINARY"] = False
        self.assertIn("queued", self.send())
        self.assertEqual((len(self.queue), self.seen), (1, []))
        self.assertIn("into its Codex turn", self.send("--urgent"))
        self.assertEqual((len(self.seen), self.queue), (1, []))
        self.assertIn("2 unread", self.seen[0])

    def test_urgent_needs_neither_a_pane_nor_a_typing_interval(self):
        self.bus["STEER_ORDINARY"] = False
        self.assertIn("into its Codex turn", self.send("--urgent"))
        self.command("read", "--me", "b")
        self.assertIn("into its Codex turn", self.send("--urgent"))
        self.assertEqual(len(self.starts), 2)

    def test_private_urgent_reaches_the_pane_before_the_queue(self):
        with self.bus["config_change"]() as cfg:
            cfg["agents"]["b"]["pane"] = "w1:p2"
        self.state = "notLoaded"
        self.event("task_started", "private")
        self.bus["ring_pane"] = pane = Mock(return_value=("", "bell rung"))
        self.send("--urgent")
        self.assertEqual((pane.call_count, len(self.queue), len(self.starts)), (1, 0, 0))
        self.assertEqual(pane.call_args.args[:2], ("b", "w1:p2"))

    def test_urgent_uses_the_daemon_before_typing_in_a_pane(self):
        with self.bus["config_change"]() as cfg:
            cfg["agents"]["b"]["pane"] = "w1:p2"
        self.bus["ring_pane"] = lambda *args: self.fail("typed in the pane")
        self.assertIn("into its Codex turn", self.send("--urgent"))
        self.assertEqual(len(self.starts), 1)

    def test_guarded_urgent_pane_keeps_draft_and_approval(self):
        with self.bus["config_change"]() as cfg:
            cfg["agents"]["b"]["pane"] = "w1:p2"
            cfg["agents"]["b"]["urgent_s"] = 0
        self.state = "notLoaded"
        self.bus["defer_bell"] = Mock(return_value=1)
        for reason in ("text in its input box", "a dialog is open"):
            with self.subTest(reason=reason):
                self.bus["box_problem"] = check = Mock(return_value=reason)
                self.bus["ring_codex"] = queue = Mock(return_value="")
                self.send("--urgent")
                self.assertEqual((check.call_count, queue.call_count, len(self.queue)), (1, 1, 0))
                self.command("read", "--me", "b")

    def test_urgent_pane_honors_the_typing_interval(self):
        self.state = "notLoaded"
        with self.bus["config_change"]() as cfg:
            cfg["agents"]["b"]["pane"] = "w1:p2"
            cfg["agents"]["b"]["urgent_s"] = 60
        self.bus["write_file"](self.bus["agent_dir"]("b") / "last_bell", str(self.bus["time"].time()))
        self.bus["defer_bell"] = later = Mock(return_value=1)
        self.bus["ring_pane"] = pane = Mock(return_value=("", "bell rung"))
        self.send("--urgent")
        self.assertEqual((later.call_count, pane.call_count, len(self.queue)), (1, 0, 0))

    def test_ordinary_mail_steers_the_running_turn(self):
        self.bus["STEER_ORDINARY"] = self.policy
        self.send()
        self.assertEqual(len(self.starts), 1)
        self.assertEqual(set(self.starts[0]), {"threadId", "input"})
        self.assertIn("1 unread for b from a", self.seen[0])
        self.assertNotIn("private mail", self.seen[0])
        self.assertFalse(self.queue)

    def test_read_ends_the_burst_without_a_timer(self):
        with self.bus["config_change"]() as cfg:
            cfg["agents"]["b"]["bell_s"] = 120
        self.send()
        self.send()
        self.assertEqual(len(self.seen), 1)
        self.assertEqual(self.command("read", "--me", "b").count("private mail"), 2)
        self.send()
        self.assertEqual(len(self.seen), 2)

    def test_idle_ui_takes_the_prompt(self):
        self.state = "idle"
        self.ticks = [self.consume]
        self.send()
        self.assertEqual((len(self.seen), self.starts, self.queue), (1, [], []))

    def test_a_turn_can_start_after_an_idle_recheck(self):
        self.state = "idle"
        self.ticks = [lambda: None, lambda: setattr(self, "state", "active")]
        self.send()
        self.assertEqual((len(self.seen), len(self.starts), self.queue), (1, 1, []))

    def test_closed_window_keeps_the_bell_until_read(self):
        self.state = "idle"
        self.bus["writers"] = lambda path: []
        self.ticks = [lambda: setattr(self, "state", "notLoaded")]
        self.assertIn("when it resumes", self.send())
        self.assertEqual((len(self.queue), self.seen), (1, []))
        self.command("read", "--me", "b")
        self.assertFalse(self.queue)

    def test_another_codex_process_holds_the_running_chat(self):
        self.state = "notLoaded"
        self.event("task_started", "private")
        self.assertEqual(self.states()["b"], "working")
        result = self.send()
        self.assertEqual((len(self.queue), self.starts), (1, []))
        self.assertIn("when its turn ends", result)
        self.assertNotIn("resumes", result)

    def test_hidden_writer_does_not_prove_a_window_closed(self):
        self.state = "notLoaded"
        self.bus["writers"] = Mock(side_effect=PermissionError)
        result = self.send()
        self.assertEqual((len(self.queue), self.starts), (1, []))
        self.assertIn("queued", result)
        self.assertNotRegex(result, "resumes|when its turn ends|closed")

    def test_no_resubmit_when_the_server_drops_the_reply(self):
        def lost(method, **params):
            result = self.request(method, **params)
            if method == "turn/start":
                raise ConnectionResetError
            return result
        self.bus["codex_link"] = lambda: contextlib.nullcontext(lost)
        self.assertIn("unconfirmed", self.send())
        self.assertEqual(len(self.seen), 1)
        self.assertFalse(self.queue)
        self.assertIn("unconfirmed", self.send())
        self.assertEqual(len(self.starts), 1)

    def test_a_claim_between_list_and_delete_never_steers(self):
        self.state = "idle"
        self.ticks = [lambda: setattr(self, "state", "active")]

        def claim(method, **params):
            if method == "thread/queue/delete":
                self.consume()
            return self.request(method, **params)
        self.bus["codex_link"] = lambda: contextlib.nullcontext(claim)
        self.send()
        self.assertEqual((len(self.seen), self.starts, self.queue), (1, [], []))

    def test_review_compaction_and_drain(self):
        for error in ({"message": "ActiveTurnNotSteerable { turn_kind: Review }"},
                      {"message": "ActiveTurnNotSteerable { turn_kind: Compact }"},
                      {"message": "Server is draining", "data": {"reason": "serverShuttingDown"}}):
            with self.subTest(error=error):
                self.refusals = [error]
                self.ticks = [lambda: None, self.consume]
                self.send()
                self.assertFalse(self.queue)
                self.assertFalse(self.ticks)
                self.assertEqual(len(self.starts), len(self.seen))
                self.command("read", "--me", "b")
        self.assertEqual(len(self.seen), 3)

    def test_ordinary_turn_follows_review_without_idle_observation(self):
        self.refusals = [{"message": "ActiveTurnNotSteerable { turn_kind: Review }"}]
        self.event("task_started", "review")
        self.ticks = [lambda: self.event("task_started", "work")]
        self.send()
        self.assertEqual((len(self.starts), len(self.seen), self.queue), (2, 1, []))

    def pending_observer(self):
        self.state = "idle"
        self.bus["defer_bell"] = self.original_defer
        with patch("time.monotonic", side_effect=[0, 5]), patch.dict(self.bus, herdr_agents=lambda: {}), \
                patch("subprocess.Popen", return_value=Mock(pid=1)) as scheduled:
            self.send()
        self.assertEqual(scheduled.call_count, 1)
        self.bus["defer_bell"] = lambda *a, **kw: self.fail("an observer started another process")
        return scheduled.call_args.args[0][2:]

    def test_idle_queue_uses_one_background_bell_until_taken(self):
        command = self.pending_observer()
        self.ticks = [lambda: None, self.consume]
        self.command(*command)
        self.assertEqual((len(self.seen), len(self.queue)), (1, 0))

    def test_idle_observer_exits_leaving_the_exact_line_for_resume(self):
        command = self.pending_observer()
        original = self.queue[0]
        self.ticks = [lambda: None]
        with patch("time.monotonic", side_effect=[0, self.bus["LOOK_AGAIN_S"], self.bus["LOOK_AGAIN_S"]]):
            self.command(*command)
        self.assertIs(self.queue[0], original)
        self.consume()
        self.assertEqual((len(self.seen), self.queue), (1, []))

    def test_observer_releases_the_lock_and_stops_after_read(self):
        command = self.pending_observer()
        def read():
            with self.bus["locked"](self.root / "b/bell.lock", how=self.bus["fcntl"].LOCK_EX | self.bus["fcntl"].LOCK_NB):
                self.command("read", "--me", "b")
        self.ticks = [lambda: None, read]
        self.command(*command)
        self.assertEqual((self.starts, self.queue), ([], []))

    def test_observer_does_not_claim_a_new_senders_bell(self):
        command = self.pending_observer()
        self.command("read", "--me", "b")
        self.state = "notLoaded"
        self.send()
        self.state = "active"
        self.ticks = [lambda: None]
        self.command(*command)
        self.assertEqual((self.starts, len(self.queue)), ([], 1))

    def test_observer_moves_the_line_into_a_new_turn(self):
        command = self.pending_observer()
        self.ticks = [lambda: None, lambda: setattr(self, "state", "active")]
        self.command(*command)
        self.assertEqual((len(self.starts), len(self.seen), self.queue), (1, 1, []))

    def test_following_urgent_line_gets_its_own_observer(self):
        command = self.pending_observer()
        self.state = "active"
        self.ticks = [lambda: None]
        self.command(*command)
        self.assertEqual(len(self.seen), 1)
        self.state = "idle"
        self.bus["defer_bell"] = later = Mock(return_value=1)
        with patch("time.monotonic", side_effect=[0, 5]):
            self.send("--urgent")
        self.assertEqual(later.call_count, 1)
        self.assertNotIn(later.call_args.kwargs["follow"], command)

    def test_later_check_keeps_track_of_the_same_item(self):
        deferred = []
        self.bus["defer_bell"] = lambda *args, **kwargs: deferred.append(args)
        self.state = "idle"
        with patch("time.monotonic", side_effect=[0, 5]):
            self.send()
        self.assertEqual(len(deferred), 1)
        self.assertEqual(len(self.queue), 1)
        self.state = "active"
        self.command("bell", "--to", "b")
        self.assertEqual((len(self.starts), len(self.seen), self.queue), (1, 1, []))

    def test_keep_and_all_do_not_cancel_a_bell(self):
        self.state = "notLoaded"
        self.send()
        for option in ("--keep", "--all"):
            self.command("read", "--me", "b", option)
            self.assertEqual(len(self.queue), 1)
        self.command("read", "--me", "b")
        self.assertFalse(self.queue)

    def test_no_other_prompt_is_removed(self):
        self.state = "notLoaded"
        self.send()
        self.queue[0]["input"][0]["text"] = "a user's own task"
        self.command("read", "--me", "b")
        self.assertEqual(len(self.queue), 1)

    def test_an_identical_line_from_another_client_is_left_alone(self):
        self.state = "notLoaded"
        self.send()
        self.queue[0]["clientUserMessageId"] = "other"
        self.command("read", "--me", "b")
        self.assertEqual(len(self.queue), 1)

    def test_server_item_id_must_match_too(self):
        self.state = "notLoaded"
        self.send()
        self.queue[0]["id"] = "changed"
        self.command("read", "--me", "b")
        self.assertEqual(len(self.queue), 1)

    def test_item_on_a_later_page(self):
        self.state = "notLoaded"
        self.send()

        def paged(method, **params):
            if method == "thread/queue/list" and params["cursor"] is None:
                return {"data": [{"clientUserMessageId": "other"}], "nextCursor": "second"}
            return self.request(method, **params)
        self.bus["codex_link"] = lambda: contextlib.nullcontext(paged)
        self.command("read", "--me", "b")
        self.assertFalse(self.queue)

    def test_a_pane_alone_cannot_add_or_withdraw_a_queued_bell(self):
        self.state = "notLoaded"
        self.send()
        self.assertEqual(len(self.queue), 1)
        self.command("join", "b", "--pane", "w1:p1")
        with self.bus["local_change"]("local.json") as local:
            del local["codex"]["b"]
        row = dict(name="b", pane_id="w1:p1", agent="codex", agent_session={"value": CODEX})
        self.bus["ask_herdr"] = lambda *args: Mock(stdout=json.dumps({"result": {"agents": [row]}}))
        self.bus["ring_pane"] = pane = Mock(return_value=("", "bell rung"))
        before = self.requests
        self.command("read", "--me", "b")
        with patch.dict(self.bus, last_bell=lambda name: 0):
            self.send("--urgent")
        pane.assert_called_once()
        self.assertEqual((self.requests, len(self.queue)), (before, 1))

    def test_read_in_a_sandbox_then_outside(self):
        self.state = "notLoaded"
        self.send()
        with patch.dict(self.bus, codex_link=Mock(side_effect=PermissionError)):
            self.command("read", "--me", "b")
        self.assertEqual(len(self.queue), 1)
        self.command("read", "--me", "b")
        self.assertFalse(self.queue)

    def test_a_server_without_queue_operations(self):
        self.state = "idle"

        def older(method, **params):
            if method.startswith("thread/queue/"):
                raise self.bus["CodexRefusal"]({"code": -32601})
            return self.request(method, **params)
        self.bus["codex_link"] = lambda: contextlib.nullcontext(older)
        self.send()
        self.assertEqual((len(self.starts), len(self.seen)), (1, 1))

    def test_older_server_with_explicit_steering(self):
        self.event("task_started", "working")
        self.refusals = [{"code": -32601}]

        def older(method, **params):
            if method == "turn/steer":
                self.assertEqual(params["expectedTurnId"], "working")
                self.assertEqual(params["threadId"], CODEX)
                self.seen.append(params["input"][0]["text"])
                return {"turnId": "working"}
            return self.request(method, **params)
        self.bus["codex_link"] = lambda: contextlib.nullcontext(older)
        self.send()
        self.assertEqual((len(self.seen), self.queue), (1, []))

    def test_quiet_mail_never_opens_the_socket(self):
        def unexpected():
            self.fail("opened a Codex connection for quiet mail")
        self.bus["codex_link"] = unexpected
        self.command("send", "--to", "b", "--from", "a", "--no-bell", "quiet")
        self.command("bell", "--to", "b")
        self.assertEqual(self.seen, [])

    def test_shared_daemon_does_not_type_over_a_draft_or_approval(self):
        with self.bus["config_change"]() as cfg:
            cfg["agents"]["b"]["pane"] = "w1:p2"
        self.bus["ring_pane"] = lambda *args: self.fail("typed in the pane")
        self.send()
        self.assertEqual(len(self.seen), 1)

    def test_queue_add_may_have_succeeded_before_connection_lost(self):
        def lost(method, **params):
            result = self.request(method, **params)
            if method == "thread/queue/add":
                raise ConnectionResetError
            return result
        deferred = []
        self.state = "idle"
        self.bus["codex_link"] = lambda: contextlib.nullcontext(lost)
        self.bus["defer_bell"] = lambda *args, **kwargs: deferred.append(args)
        self.send()
        self.assertEqual((len(self.queue), len(deferred)), (1, 1))
        self.state = "active"
        self.command("bell", "--to", "b")
        self.assertEqual((len(self.seen), self.queue), (1, []))

    def test_no_daemon_in_a_long_home_uses_the_existing_cli(self):
        self.bus["codex_link"] = self.original_link
        self.bus["CODEX_SOCKET"] = self.root / ("x" * 150) / "missing.sock"
        self.bus["ring_codex"] = Mock(return_value="")
        self.bus["defer_bell"] = Mock(return_value=1)
        self.assertIn("bell queued in its Codex session", self.send())
        self.bus["ring_codex"].assert_called_once()

    def test_daemon_refuses_both_requests_while_restarting(self):
        refusal = {"data": {"reason": "serverShuttingDown"}}
        self.refusals = [refusal]

        def draining(method, **params):
            if method == "thread/queue/add":
                raise self.bus["CodexRefusal"](refusal)
            return self.request(method, **params)
        self.bus["defer_bell"] = Mock(return_value=1)
        with patch.dict(self.bus, codex_link=lambda: contextlib.nullcontext(draining)):
            self.send()
        self.bus["defer_bell"].assert_called_once()
        self.command("bell", "--to", "b")
        self.assertEqual((len(self.seen), self.queue), (1, []))

    def test_read_while_queued_prevents_a_later_start(self):
        self.state = "idle"
        self.ticks = [lambda: self.bus["set_cursor"]("b", 1)]
        self.send()
        self.assertEqual((self.queue, self.starts), ([], []))

    def test_an_inaccessible_socket_leaves_the_bell_to_the_relay(self):
        self.bus["codex_link"] = Mock(side_effect=PermissionError)
        self.bus["pinger_running"] = lambda: True
        self.assertIn("the pinger rings the bell", self.send())
        self.assertTrue((self.root / "b/bell_wanted").is_file())
        self.assertFalse(self.starts)


class Wire(SessionBus):
    """Exercise the actual transport with scripted input. No Codex process or socket required."""

    def frame(self, body, flags=129):
        size = len(body)
        if size < 126:
            count = bytes([size])
        elif size < 65536:
            count = b"\x7e" + size.to_bytes(2, "big")
        else:
            count = b"\x7f" + size.to_bytes(8, "big")
        return bytes([flags]) + count + body

    def transport(self, incoming, accept=b"s3pPLMBiTxaQ9kYGzzhZRbK+xOo="):
        # RFC 6455 section 1.3 example handshake.
        self.use(patch("secrets.token_bytes", side_effect=lambda n: b"the sample nonce" if n == 16 else b"mask"))
        line = self.use_socket = MagicMock()
        line.__enter__.return_value = line
        line.makefile.return_value = io.BytesIO(
            b"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
            b"Sec-WebSocket-Accept: " + accept + b"\r\n\r\n" + incoming)
        self.use(patch("socket.socket", return_value=line))
        path = Mock()
        path.stat.return_value.st_mode = stat.S_IFSOCK
        self.use(patch.dict(self.bus, CODEX_SOCKET=path))
        return self.bus["codex_link"]()

    def sent(self):
        return [args[0][0] for args in self.use_socket.sendall.call_args_list]

    def decoded(self, frame):
        self.assertEqual(frame[0], 129)
        self.assertTrue(frame[1] & 128)
        start = 4 if frame[1] == 254 else 2
        mask = frame[start:start + 4]
        return json.loads(bytes(b ^ mask[i % 4] for i, b in enumerate(frame[start + 4:])))

    def test_wire_ignores_notifications_and_answers_ping_in_a_fragment(self):
        incoming = (self.frame(b'{"id":1,"result":{}}') +
                    self.frame(b'{"method":"notice","id":2,"params":{}}') +
                    self.frame(b'{"method":"event","params":"' + b"x" * 66000 + b'"}') +
                    self.frame(b'{"id":2,', 1) + self.frame(b"hello", 137) +
                    self.frame(b'"result":{"turn":{"id":"accepted"}}}', 128))
        with self.transport(incoming) as call:
            self.assertEqual(call("turn/start", threadId=CODEX, input=["x" * 250])["turn"]["id"], "accepted")
        upgrade, initialize, ready, start, pong = self.sent()
        self.assertIn(b"Upgrade: websocket", upgrade)
        self.assertTrue(self.decoded(initialize)["params"]["capabilities"]["experimentalApi"])
        self.assertEqual(self.decoded(ready), {"method": "initialized"})
        self.assertEqual(self.decoded(start)["params"]["threadId"], CODEX)
        self.assertEqual(pong[0], 138)
        self.use_socket.__exit__.assert_called_once()

    def test_invalid_handshake_writes_no_request(self):
        with self.assertRaises(OSError), self.transport(b"", b"wrong"):
            self.fail("accepted wrong handshake")
        self.assertEqual(len(self.sent()), 1)

    def test_refusal_is_different_from_a_truncated_response(self):
        with self.assertRaises(self.bus["CodexRefusal"]), self.transport(self.frame(b'{"id":1,"error":{"code":-32601}}')):
            self.fail("accepted refusal")
        with self.assertRaises(OSError), self.transport(self.frame(b'{"id":1,"result":{}}')[:-1]):
            self.fail("accepted truncated response")
