"""Run every test, each in its own process and throwaway bus, a few at a time. `--mutants` then removes each ping and
doorbell condition in turn and checks that a test notices. Usage: python3 tests/run.py [--mutants] [--workers N]"""
import argparse
import os
import subprocess
import sys
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCE = (HERE.parent / "agent-bus").read_text()

# (what is removed, old text, new text, tests that must notice)
MUTANTS = [
    ("main task", "if not task:\n            return", "if False:\n            return", ["test_all_hold_one_bell"]),
    ("blocked skipped", 't["status"] in ("open", "doing")), None)', 't["status"] in LIVE), None)', ["test_blocked_task"]),
    ("task age", 'if now_s - seconds(task["updated"]) < PING_TASK_AGE_S:', "if False:", ["test_fresh_task"]),
    ("ping false", 'if agent.get("ping") is False:', "if False:", ["test_set_never_to_be_pinged"]),
    ("registered orchestrator", 'if any(r.get("own") == "self" for r in mine):', "if False:", ["test_registered_orchestrator"]),
    ("registry unreadable", "if rows is None:\n            return", "rows = rows or []\n        if False:\n            return", ["test_registry_unreadable"]),
    ("idle state", 'if seen.get("agent_status") not in ("idle", "done"):\n            return None', 'if False:\n            return None', ["test_states"]),
    ("done is idle", 'not in ("idle", "done"):', 'not in ("idle",):', ["test_done_state_counts_as_idle"]),
    ("other agent", 'if other := other_agent(name, seen):', "if False:", ["test_other_agent_in_pane"]),
    ("other agent, bell", "if other := other_agent(name, agents.get(pane, {})):", "if False:", ["test_other_agent_in_the_pane_holds"]),
    ("idle long enough", 'now_s - mem["idle_since"] < PING_IDLE_S', "False", ["test_not_idle_long_enough", "test_worked_since_last_pass"]),
    ("state_change_seq", 'seen.get("state_change_seq")]', "5]", ["test_worked_since_last_pass"]),
    ("subagents", 'return f"waiting on {subs} subagents" if subs else ""', 'return ""', ["test_subagents"]),
    ("focused", 'if fresh[pane].get("focused"):', "if False:", ["test_focused"]),
    ("bell interval", 'if now_s - float(read_file(agent_path(name) / "last_bell") or 0) < bell_interval(agent):', "if False:", ["test_recent_bell"]),
    ("back-off", 'if about["count"] and now_s', 'if False and now_s', ["test_backoff_then_creator_once"]),
    ("stop at 3", 'if about["count"] >= len(PING_BACKOFF_S):', "if False:", ["test_backoff_then_creator_once"]),
    ("tell once", 'if about["told"]:', "if False:", ["test_backoff_then_creator_once"]),
    ("no second message", "if not any(r[\"from\"] == PINGER", "if True or not any(r[\"from\"] == PINGER", ["test_backoff_then_creator_once"]),
    ("creator bell", 'deliver(who, PINGER, text, topic=task["id"], bell=False)', 'deliver(who, PINGER, text, topic=task["id"])', ["test_creator_bell_never_rings"]),
    ("dry run", "if self.dry:\n            return f\"WOULD PING", "if False:\n            return f\"WOULD PING", ["test_dry_run_touches_nothing"]),
    ("one pinger", "fcntl.LOCK_EX | fcntl.LOCK_NB", "fcntl.LOCK_SH | fcntl.LOCK_NB", ["test_watch_lock_heartbeat_and_bad_pass"]),
    ("box check", "problem = box_problem(name, pane)\n        if problem:", "if False:", ["test_draft_and_unreadable_box", "test_pane_read_fails"]),
    ("doorbell box check", "    if problem:\n        if not defer:", "    if False:\n        if not defer:", ["test_draft_holds", "test_menu_holds"]),
    ("Claude frame", 'rows[at - 1].startswith("─") and rows[at + 1].startswith("─")', "True", ["test_drafts_with_blank_lines_hold"]),
    ("row starts with the mark", "or not rows[at].startswith(mark):", "or False:", ["test_drafts_with_blank_lines_hold"]),
    ("Codex placeholder", '(typed or ANSI.sub("", after).strip(" \\xa0\\r"))', "True", ["test_drafts_with_blank_lines_hold"]),
    ("count goes along", "{held}\\n", "0\\n", ["test_closed_pane_stops_trying_even_with_a_pinger"]),
    ("late handover", "if problem == NO_HERDR and relay:", "if problem == NO_HERDR and relay and not held:", ["test_pinger_started_late_takes_over_a_retried_bell"]),
    ("created by two at once", "CREATE_TRIES = 20", "CREATE_TRIES = 0", ["test_file_created_by_two_at_once_is_opened_again"]),
    ("left edge", '.rstrip(" \\xa0\\r") for row in raw]', '.strip(" \\xa0\\r") for row in raw]', ["test_drafts_with_blank_lines_hold"]),
    ("watching pinger only", 'if read_file(ROOT / "ping.lock") != str(beat["pid"]):', "if False:", ["test_one_shot_ping_does_not_pass_for_a_dead_pinger"]),
    ("bells pile up", "if due_time(waiting) + 60 < time.time():", "if True:", ["test_waiting_bells_do_not_pile_up"]),
    ("pane gone", '"its pane is gone" if "pane_not_found" in got.stdout + got.stderr else NO_HERDR', "NO_HERDR", ["test_closed_pane_stops_trying_even_with_a_pinger"]),
    ("dead pinger", "return False  # the lock was free", "pass  # the lock was free", ["test_dead_pinger_is_not_trusted_and_a_new_one_rings"]),
    ("own slot", '("pending_urgent" if urgent else "pending_bell")', '"pending_bell"', ["test_urgent_does_not_wait_for_a_normal_bell"]),
    ("process gone", "if waiting.exists() and time.time() > due_time(waiting) + 30:", "if False:", ["test_pinger_rings_for_a_bell_whose_process_is_gone"]),
    ("open dialog", 'if info.get("agent_status") == "blocked":', "if False:", ["test_open_dialog_holds"]),
    ("Codex mark", ', "codex": "›"}', "}", ["test_real_codex_screens"]),
    ("other agents focused", 'if info.get("focused") else ""', 'if False else ""', ["test_other_agents_ring_unless_focused"]),
    ("bell lock", 'with locked(agent_dir(name) / "bell.lock"):', "with contextlib.nullcontext():", ["test_two_senders_at_once_ring_once"]),
    ("relay", "log(attempt(relay_bells))", "pass", ["test_sender_without_herdr_leaves_the_bell_to_the_pinger"]),
    ("moved during pass", "if self.stretch(pane, fresh) != stretch or", "if False or", ["test_moved_during_the_pass"]),
    ("count per task", "if live.get(i) == m[\"updated\"]}", "if task and False}" if False else "if False}", ["test_a_detour_does_not_restart_the_count"]),
    ("swarm blind", 'or any(not r.get("pane") for r in mine):', "or False:", ["test_swarm_could_not_see_the_agent"]),
    ("already the owner", 'if owner != before["owner"] and', "if args.owner and", ["test_owner_is_told_only_when_it_changes"]),
    ("utf-8", 'open(path.name, mode, encoding="utf-8",', "open(path.name, mode,", ["test_files_are_utf8_whatever_the_locale"]),
    ("misspelled reader", "return me if agent_path(me).is_dir() else known_agent(me)", "return me", ["test_misspelled_reader_is_told"]),
    ("deleted inbox", "if cursor(name) >= n:", "if False:", ["test_mail_after_a_deleted_inbox_is_shown"]),
    ("command in the folder", 'os.environ.get("AGENT_BUS_SWARM")', 'os.environ.get("AGENT_BUS_SWARM") or config().get("swarm")', ["test_without_a_swarm_command"]),
    ("owner name", "agent_path(name)  # refuse", "pass  # refuse", ["test_unusable_names_are_refused_before_anything_is_saved"]),
    ("pipe", "not stat.S_ISREG(info.st_mode) or", "", ["test_pipes_and_hard_links_are_refused"]),
    ("hard link", "or info.st_nlink > 1", "", ["test_pipes_and_hard_links_are_refused"]),
    ("empties too early", "flags & ~os.O_TRUNC |", "flags |", ["test_pipes_and_hard_links_are_refused"]),
    ("joining name", "if not BELL_NAME.fullmatch(word):", "if False:", ["test_join_refuses_what_would_confuse"]),
    ("same folder on a Mac", "        if same:", "        if False:", ["test_join_refuses_what_would_confuse"]),
    ("pane id", "not PANE_ID.fullmatch(args.pane)", "False", ["test_join_refuses_what_would_confuse"]),
    ("config shape", "if not isinstance(cfg, dict) or", "if False and", ["test_config_without_agents"]),
    ("bus file name", 'if name.lower().endswith((".json", ".lock", ".tmp")):', "if False:", ["test_join_refuses_what_would_confuse"]),
    ("twin group", "        if twin:", "        if False:", ["test_join_refuses_what_would_confuse"]),
    ("groups by hand", "if not isinstance(groups, dict) or", "if False and", ["test_join_with_a_config_written_by_hand"]),
    ("agent by hand", "if not isinstance(agents.get(name, {}), dict):", "if False:", ["test_join_with_a_config_written_by_hand"]),
    ("private files", "os.O_NONBLOCK, 0o600", "os.O_NONBLOCK, 0o666", ["test_only_the_owner_can_read_new_files"]),
    ("pane taken", "        if other:", "        if False:", ["test_join_refuses_what_would_confuse"]),
    ("name is a group", 'if name.lower() in {"all", PINGER, *(g.lower() for g in groups)}:', "if False:", ["test_join_refuses_what_would_confuse"]),
    ("group is a name", 'if args.group and args.group.lower() in', 'if False and args.group.lower() in', ["test_join_refuses_what_would_confuse"]),
    ("config lock", 'with locked(ROOT / "config.lock"):', "with contextlib.nullcontext():", ["test_join_waits_for_another_change"]),
    ("file link", "| os.O_NOFOLLOW | os.O_NONBLOCK", "| os.O_NONBLOCK", ["test_links_and_odd_names_never_lead_outside"]),
    ("session in a shell line", "--follow {shlex.quote(sid)}", "--follow {sid}", ["test_live_graph_runs_nothing_free_form"]),
    ("tab label", "{args.name if BELL_NAME.fullmatch(args.name) else 'agent'}", "{args.name}", ["test_live_graph_runs_nothing_free_form"]),
    ("folder link", "os.O_DIRECTORY | os.O_NOFOLLOW", "os.O_DIRECTORY", ["test_links_and_odd_names_never_lead_outside"]),
    ("sender name", "agent_path(me)  # refuse", "pass  # refuse", ["test_unusable_names_are_refused_before_anything_is_saved"]),
    ("agent name", 'if not re.fullmatch(', "if False and not re.fullmatch(", ["test_links_and_odd_names_never_lead_outside"]),
    ("pane id only", 'if info.get("pane_id") != pane:', "if False:", ["test_only_a_pane_id_gets_a_bell"]),
    ("cursor read late", "# The write comes last: whatever", "f.write(json.dumps(row) + \"\\n\")  # The write comes last: whatever", ["test_failed_means_not_sent"]),
    ("bell sender", "for n in names if BELL_NAME.fullmatch(n)", "for n in names", ["test_bell_holds_nothing_free_form"]),
    ("bell length", "known[:3]", "known", ["test_bell_holds_nothing_free_form"]),
    ("bell recipient", "if not BELL_NAME.fullmatch(name):", "if False:", ["test_bell_holds_nothing_free_form"]),
    ("clean json", "return clean(json.load(f))", "return json.load(f)", ["test_nothing_printed_carries_control_characters"]),
    ("clean mail", "clean(json.loads(row)) for row", "json.loads(row) for row", ["test_nothing_printed_carries_control_characters"]),
    ("clean folder", "clean(path.parent.name)", "path.parent.name", ["test_nothing_printed_carries_control_characters"]),
    ("each recipient", "        except Exception as e:\n            failed", "        except ZeroDivisionError as e:\n            failed", ["test_one_bad_recipient_does_not_stop_the_others"]),
    ("failure exit", "    if failed:\n        sys.exit(1)", "", ["test_one_bad_recipient_does_not_stop_the_others"]),
    ("group typo", "[known_agent(name) for name in targets(", "[name for name in targets(", ["test_misspelled_name_in_a_group_stops_the_send"]),
    ("broken config", "except json.JSONDecodeError as e:", "except ZeroDivisionError as e:", ["test_broken_config_is_one_plain_line"]),
    ("no access", "if isinstance(e, PermissionError):", "if False:", ["test_folder_without_access_is_one_plain_line"]),
    ("new install", "    ROOT.mkdir(parents=True, exist_ok=True)\n    with locked(ROOT / \"board.lock\")", "    with locked(ROOT / \"board.lock\")", ["test_first_use_without_a_folder"]),
]


def names(suite):
    for t in suite:
        yield from names(t) if isinstance(t, unittest.TestSuite) else [t.id()]


def run(test, tool=None):
    env = {**os.environ, **({"AGENT_BUS_TOOL": str(tool)} if tool else {})}
    t0 = time.time()
    r = subprocess.run([sys.executable, "-B", "-m", "unittest", test], cwd=HERE, env=env, capture_output=True, text=True, timeout=120)
    return test, r.returncode, r.stderr, time.time() - t0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mutants", action="store_true")
    ap.add_argument("--workers", type=int, default=2)
    a = ap.parse_args()
    tests = sorted(names(unittest.defaultTestLoader.discover(str(HERE))))
    bad, t0 = 0, time.time()
    with ThreadPoolExecutor(a.workers) as pool:
        for test, code, err, secs in pool.map(run, tests):
            print(f"{'ok  ' if code == 0 else 'FAIL'} {secs:5.1f} s {test}")
            if code:
                bad += 1
                print(err)
        print(f"{len(tests)} tests, {bad} failed, {time.time() - t0:.0f} s")
        if a.mutants:
            with tempfile.TemporaryDirectory(prefix="agent-bus-mutants-") as d:
                jobs = []
                for i, (what, old, new, must) in enumerate(MUTANTS):
                    assert SOURCE.count(old) == 1, (what, SOURCE.count(old))
                    tool = Path(d) / f"m{i}"
                    tool.write_text(SOURCE.replace(old, new))
                    for t in must:
                        full = next(x for x in tests if x.endswith("." + t))
                        jobs.append((what, t, pool.submit(run, full, tool)))
                missed = 0
                for what, t, job in jobs:
                    _, code, err, _ = job.result()
                    caught = code != 0 and "AssertionError" in err
                    missed += not caught
                    print(f"{'caught' if caught else 'MISSED'} without '{what}': {t}" + ("" if caught else f"\n{err[-600:]}"))
                print(f"{len(MUTANTS)} conditions removed, {len(jobs)} checks, {missed} missed")
                bad += missed
    sys.exit(bool(bad))


if __name__ == "__main__":
    main()
