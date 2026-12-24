"""The answer to a dialog: Esc if the same dialog is still open, then the text into the session. Never a choice, never a yes."""
import json
import subprocess
import sys
import unittest

from harness import WAIT_S, agent, cases
from test_direct import ONE, Session
from test_questions import PERMISSION, QUESTION, Asking


# What Claude Code 2.1.355 notes in its chat when Esc closes a dialog, without the parts that nobody reads here
def result(call="t1", **more):
    return {"type": "user", **more, "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": call, "content": "some text"}]}}


def called(*calls):
    return {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": c, "name": "Bash", "input": {}} for c in calls]}}


REFUSED = result(toolDenialKind="user-rejected", toolDenialBeforeRun=True)
SKIPPED = result("t2", toolDenialKind="cancelled")  # it waited behind the one that was refused


class Dialogs(Asking):
    def setUp(self):
        super().setUp()
        self.claude = Session(self, ONE)
        self.state.update(chat=str(self.claude.chat), chat_rows=[called("t1", "t2"), REFUSED, SKIPPED])

    def sits_on(self, screen, waits_for, seq=7):
        about = json.loads(self.claude.about.read_text())
        self.claude.about.write_text(json.dumps({**about, "status": "waiting", "waitingFor": waits_for}))
        self.block(screen, seq, agent_session={"value": ONE})
        self.look()

    def keys(self):
        return [c[3:] for c in self.calls("herdr", "pane", "send-keys")]

    def answer_quickly(self, *how, qid="Q1"):
        """The same command, only with a shorter wait for the note in the chat."""
        return self.python(f"m.CLOSED_AFTER_ESC_S = 0.5; sys.argv = ['x', 'answer', '{qid}', '--from', 'boss', *{how}]\n"
                           "try: m.main()\nexcept SystemExit as e: print(e)")

    def test_a_question_is_answered(self):
        self.sits_on(QUESTION, "input needed")
        self.assertIn("agent-bus answer Q1 --from boss", self.inbox("boss")[-1]["text"])
        out = self.ok("answer", "Q1", "--from", "boss", "blue")
        self.assertIn("red or blue?", out)
        self.assertIn("read by a", out)
        self.assertEqual(self.keys(), [["w1:p1", "esc"]])
        self.assertIn("answer from boss to the question on your screen (Q1: Ask · Colour / Which colour do you want: red or blue?", self.claude.got[0])
        self.assertIn("): blue . agent-bus pressed Esc to tell you this. If your user has answered it there, their answer counts. If another", self.claude.got[0])
        self.assertEqual(self.state_of(), "answered")
        self.look()
        self.assertEqual(self.state_of(), "answered", "its dialog is gone because of the answer")
        self.ok("question", "Q1", "--used", "--from", "a")

    def test_never_a_yes_to_a_request_for_permission(self):
        for waits_for in ("permission prompt", "something new", None):
            with self.subTest(waits_for=waits_for):
                self.sits_on(PERMISSION, waits_for)
                r = self.run_bus("answer", "Q1", "--from", "boss", "yes")
                self.assertIn("never says yes", r.stderr)
                self.assertEqual((self.keys(), self.claude.got, self.state_of()), ([], [], "raised"))
        self.sits_on(PERMISSION, "permission prompt")
        self.assertIn("read by a", self.ok("answer", "Q1", "--close", "--from", "boss", "I run it, go on"))
        self.assertEqual(self.keys(), [["w1:p1", "esc"]])
        self.assertRegex(self.claude.got[0], r"answer from boss to the request for permission on your screen \(Q1: Bash command / .*touch made-file.*\): no, do not run it yourself\. "
                         r"I run it, go on \. agent-bus pressed Esc to tell you this\. If your user has decided there, their choice counts\. "
                         r"If another request of yours was refused at the same moment, that may have been this Esc: ask once more\.")
        self.assertNotIn("not by your user", self.claude.got[0], "the bus cannot know that")

    def test_close_is_only_for_permission(self):
        self.sits_on(QUESTION, "input needed")
        self.assertIn("is a question", self.run_bus("answer", "Q1", "--close", "--from", "boss", "blue").stderr)
        self.ok("ask", "--from", "b", "which?")
        self.assertIn("no dialog", self.run_bus("answer", "Q2", "--close", "--from", "boss", "blue").stderr)
        self.assertEqual((self.keys(), self.claude.got), ([], []))

    def test_nothing_goes_to_a_dialog_that_is_not_the_same(self):
        self.sits_on(QUESTION, "input needed")
        same = json.dumps(self.state)
        for change in ({"state_change_seq": 8}, {"agent_status": "working"}, {"agent_session": {"value": "other"}}, {"name": "b"}):
            with self.subTest(change=change):
                self.state = json.loads(same)
                self.state["agents"][0].update(change)
                self.save()
                self.assertIn("answer it in pane w1:p1", self.run_bus("answer", "Q1", "--from", "boss", "blue").stderr)
        for screen in (PERMISSION, "nothing known"):
            self.state = json.loads(same)
            self.state["screens"]["w1:p1"] = screen
            self.save()
            self.assertIn("answer it in pane w1:p1", self.run_bus("answer", "Q1", "--from", "boss", "blue").stderr)
        self.assertEqual((self.keys(), self.claude.got), ([], []))

    def test_nothing_is_said_when_esc_did_not_close_it(self):
        """The text says that the dialog was closed; a person may press Yes instead, and then the command would run twice."""
        for esc, said in ((0, "Claude Code did not note that this closed the dialog"), (1, "Herdr did not confirm the Esc. If the dialog is closed all the same, a may wait")):
            with self.subTest(said=said):
                self.sits_on(PERMISSION, "permission prompt")
                self.state["esc"] = esc
                self.save()
                self.assertIn(said, self.answer_quickly("--close", "I run it"))
                self.assertEqual((self.claude.got, self.inbox("a"), self.state_of()), ([], [], "raised"))
        self.assertEqual(len(self.keys()), 2, "one Esc for each command, never a second try")

    def esc_without_proof(self, rows, after):
        """A person may choose at the same moment. Their choice counts, and the agent must get no text."""
        # The second question follows an open first one in the same session.
        for qid, screen, waits_for, how in (("Q1", PERMISSION, "permission prompt", ["--close", "I run it"]), ("Q2", QUESTION, "input needed", ["blue"])):
            with self.subTest(waits_for=waits_for):
                self.claude.add(REFUSED)  # an older one does not count
                self.sits_on(screen, waits_for)
                self.state.update(chat_rows=rows, after_esc=after)
                self.save()
                self.assertIn("A person may have been faster, and then their choice counts", self.answer_quickly(*how, qid=qid))
                self.assertEqual((self.claude.got, self.inbox("a"), self.state_of(qid)), ([], [], "raised"))

    def test_no_key_when_a_person_was_faster(self):
        self.sits_on(PERMISSION, "permission prompt")
        r = self.python("look = m.open_dialog; looks = [look, lambda q: (None, 'that dialog is not open any more')]; m.open_dialog = lambda q: looks.pop(0)(q)\n"
                        "sys.argv = ['x', 'answer', 'Q1', '--close', '--from', 'boss', 'I run it']\ntry: m.main()\nexcept SystemExit as e: print(e)")
        self.assertIn("look at pane w1:p1: that dialog is not open any more", r)
        self.assertEqual((self.keys(), self.claude.got, self.inbox("a")), ([], [], []))

    def test_two_answers_at_once_press_one_key(self):
        self.sits_on(QUESTION, "input needed")
        self.state["takes"] = {"pane send-keys": 1}
        both = [self.world.popen([sys.executable, "-B", str(self.tool), "answer", "Q1", "--from", "boss", c], env=self.env, stdout=subprocess.PIPE,
                                 stderr=subprocess.PIPE, text=True) for c in ("blue", "red")]
        for p in both:
            p.communicate(timeout=WAIT_S)
        self.assertEqual(sorted(p.returncode for p in both), [0, 1])
        self.assertEqual((len(self.keys()), len(self.claude.got)), (1, 1))

    def test_an_interrupted_answer_does_not_block_for_ever(self):
        self.sits_on(QUESTION, "input needed")
        everything = json.loads(self.local().read_text())
        question = everything[str(self.root.resolve())]["Q1"]
        for ago, code in ((5, 1), (61, 0), (-999, 0)):
            question["closing"] = self.now - ago
            self.local().write_text(json.dumps(everything))
            self.assertEqual(self.run_bus("answer", "Q1", "--from", "boss", "blue").returncode, code)
            self.sits_on(QUESTION, "input needed")

    def closing(self, ago):
        everything = json.loads(self.local().read_text())
        everything[str(self.root.resolve())]["Q1"].update(closing=self.now - ago, answering="boss")
        self.local().write_text(json.dumps(everything))
        self.state["agents"][0]["agent_status"] = "idle"
        self.save()

    def test_an_answer_that_was_stopped_half_way_is_told(self):
        """After Esc the agent waits, and nobody else would know that the text never went out."""
        self.sits_on(QUESTION, "input needed")
        self.closing(5)
        self.look(3)
        self.assertEqual(self.state_of(), "raised", "its answer is still on the way")
        self.closing(61)
        self.look(3)
        self.assertEqual(self.state_of(), "closed")
        told = [r["text"] for r in self.inbox("boss") if "answer to Q1 was interrupted" in r["text"]]
        self.assertEqual(len(told), 1)
        self.assertIn("agent-bus send --to a", told[0])

    def test_the_pinger_does_not_close_what_was_answered_meanwhile(self):
        self.sits_on(QUESTION, "input needed")
        self.state["agents"][0]["agent_status"] = "idle"
        self.save()
        self.python("""w = m.StuckWatch('g'); old = m.targets
def answered(*args):
    with m.local_change('questions.json') as qs: m.question_change(qs, 'Q1', state='answered', dialog=None)
    return old(*args)
w.before['a'] = None; m.targets = answered; w.look()""")
        self.assertEqual(self.state_of(), "answered")

    def test_only_who_was_asked_closes_a_dialog(self):
        self.sits_on(QUESTION, "input needed")
        self.assertIn("Q1 was asked of boss", self.run_bus("answer", "Q1", "--from", "b", "blue").stderr)
        self.assertEqual((self.keys(), self.claude.got), ([], []))

    def test_a_call_that_was_at_work_before_must_be_settled_too(self):
        """It may be the one that a person allowed, and its result may come later than the note about the next dialog."""
        old = {**called("t0"), "message": {**called("t0")["message"], "id": "m0"}}  # never settled, from a session that broke off
        self.claude.add(old)
        self.claude.add({**called("t1"), "message": {**called("t1")["message"], "id": "m1"}})
        self.sits_on(PERMISSION, "permission prompt")
        self.state["chat_rows"] = [SKIPPED, {**result("t2"), **{k: v for k, v in REFUSED.items() if k != "message"}}]
        self.save()
        self.assertIn("A person may have been faster", self.answer_quickly("--close", "I run it"))
        self.assertEqual(self.claude.got, [])
        self.state["agents"][0]["agent_status"], self.state["chat_rows"] = "blocked", [REFUSED, SKIPPED]
        self.save()
        self.assertIn("dialog closed", self.answer_quickly("--close", "I run it"))

    def test_copies_of_calls_and_results_do_not_count(self):
        """Claude Code also writes rows with copies for itself, such as right after Esc when mail waits in the session."""
        copy = {"type": "api-request-blob"}
        self.claude.add({**called("t0"), **copy})
        self.sits_on(QUESTION, "input needed")
        self.state["chat_rows"] = [called("t1"), REFUSED, {**result("t1"), **copy}, {**called("t9"), **copy}]
        self.save()
        self.assertIn("dialog closed", self.answer_quickly("blue"))

    def test_no_key_without_a_chat_to_see_it_in(self):
        self.sits_on(QUESTION, "input needed")
        self.claude.chat.unlink()
        self.assertIn("its chat cannot be read", self.answer_quickly("blue"))
        self.assertEqual((self.keys(), self.claude.got), ([], []))

    def test_never_where_a_person_chats(self):
        self.sits_on(QUESTION, "input needed")
        self.ok("join", "boss", "--quiet-pane", "w1:p1")
        self.assertIn("a person chats", self.run_bus("answer", "Q1", "--from", "boss", "blue").stderr)
        self.assertEqual((self.keys(), self.claude.got), ([], []))

    def test_asked_again_and_not_used(self):
        self.sits_on(QUESTION, "input needed")
        self.ok("answer", "Q1", "--from", "boss", "blue")
        self.sits_on(QUESTION, "input needed", seq=9)
        self.assertIn("asked again, Q1 was answered but not marked as used", self.inbox("boss")[-1]["text"])
        self.age(301)
        self.look()
        told = [r["text"] for r in self.inbox("boss") if "has not said that it used the answer to Q1" in r["text"]]
        self.assertEqual(len(told), 1)
        self.age(901)
        self.look()
        self.assertEqual(len([r for r in self.inbox("boss") if "has not said that it used the answer to Q1" in r["text"]]), 1, "once is enough")


stopped = result(toolDenialKind="user-rejected")  # their Yes, and our Esc stopped the command at work
chosen, next_one = result(), result("t2", toolDenialKind="user-rejected", toolDenialBeforeRun=True)
still_open = {"agents": [{**agent("a", "w1:p1", "blocked"), "state_change_seq": 7, "agent_session": {"value": ONE}}]}
cases(Dialogs, "esc_without_proof", Dialogs.esc_without_proof, {
    "older_refusal": ([], {}),
    "still_open": ([], still_open),
    "stopped": ([stopped], {}),
    "ran": ([{**REFUSED, "toolDenialBeforeRun": False}], {}),
    "chosen": ([chosen], {}),
    "rule": ([{**REFUSED, "toolDenialKind": "permission-rule"}], {}),
    "sidechain": ([{**REFUSED, "isSidechain": True}], {}),
    "copied": ([{"type": "assistant", "message": {"content": json.dumps(REFUSED)}}, 7, None], {}),
    "chosen_then_refused": ([chosen, next_one], {}),
    "refused_then_stopped": ([next_one, stopped], {}),
    "unsettled": ([called("t1", "t2"), next_one], {}),
    "partial": (["{half a row", REFUSED], {}),
    "too_deep": (["[" * 99999, REFUSED], {}),
})


if __name__ == "__main__":
    unittest.main()
