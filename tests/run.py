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
    ("state_change_seq", 'return [pane, (seen.get("agent_session") or {}).get("value"), seen.get("state_change_seq")]', "return [pane, (seen.get('agent_session') or {}).get('value'), 5]", ["test_worked_since_last_pass"]),
    ("subagents", 'return f"waiting on {subs} subagents" if subs else ""', 'return ""', ["test_subagents"]),
    ("focused", 'if fresh[pane].get("focused"):', "if False:", ["test_focused"]),
    ("stamp is no file", "    except Unsafe:\n        raise\n    except ValueError:\n        return 0.0", "    except ValueError:\n        return 0.0", ["test_a_stamp_that_is_no_file_does_not_let_every_bell_ring"]),
    ("stamp from the future", "return at if at <= time.time() else 0.0", "return at", ["test_a_damaged_or_future_stamp_does_not_stop_the_bells"]),
    ("bell interval", 'if now_s - last_bell(name) < bell_interval(agent):', "if False:", ["test_recent_bell"]),
    ("back-off", 'if about["count"] and now_s', 'if False and now_s', ["test_backoff_then_creator_once"]),
    ("stop at 3", 'if about["count"] >= len(PING_BACKOFF_S):', "if False:", ["test_backoff_then_creator_once"]),
    ("tell once", 'if about["told"]:', "if False:", ["test_backoff_then_creator_once"]),
    ("no second message", "if not any(r[\"from\"] == PINGER", "if True or not any(r[\"from\"] == PINGER", ["test_backoff_then_creator_once"]),
    ("creator bell", 'deliver(who, PINGER, text, topic=task["id"], bell=False)', 'deliver(who, PINGER, text, topic=task["id"])', ["test_creator_bell_never_rings"]),
    ("dry run", "if self.dry:\n            return f\"WOULD PING", "if False:\n            return f\"WOULD PING", ["test_dry_run_touches_nothing"]),
    ("one pinger", "fcntl.LOCK_EX | fcntl.LOCK_NB)\n            break", "fcntl.LOCK_SH | fcntl.LOCK_NB)\n            break", ["test_watch_lock_heartbeat_and_bad_pass"]),
    ("box check", "problem = box_problem(name, pane)\n        if problem:", "if False:", ["test_draft_and_unreadable_box", "test_pane_read_fails"]),
    ("doorbell box check", "    if problem:\n        if not defer:", "    if False:\n        if not defer:", ["test_draft_holds", "test_menu_holds"]),
    ("Claude frame", 'rows[at - 1].startswith("─") and rows[at + 1].startswith("─")', "True", ["test_drafts_with_blank_lines_hold"]),
    ("row starts with the mark", "or not rows[at].startswith(mark):", "or False:", ["test_drafts_with_blank_lines_hold"]),
    ("Codex placeholder", '(typed or ANSI.sub("", after).strip(" \\xa0\\r"))', "True", ["test_drafts_with_blank_lines_hold"]),
    ("count goes along", "{held}\\n", "0\\n", ["test_closed_pane_stops_trying_even_with_a_pinger"]),
    ("late handover", "if problem in (NO_HERDR, BARRED) and relay:", "if problem in (NO_HERDR, BARRED) and relay and not held:", ["test_pinger_started_late_takes_over_a_retried_bell"]),
    ("created by two at once", "CREATE_TRIES = 20", "CREATE_TRIES = 0", ["test_file_created_by_two_at_once_is_opened_again"]),
    ("left edge", '.rstrip(" \\xa0\\r") for row in raw]', '.strip(" \\xa0\\r") for row in raw]', ["test_drafts_with_blank_lines_hold"]),
    ("watching pinger only", 'if read_file(ROOT / "ping.lock") != str(beat["pid"]):', "if False:", ["test_one_shot_ping_does_not_pass_for_a_dead_pinger"]),
    ("bells pile up", "if not time.time() - 60 <= due_time(waiting) <= time.time() + due + 5:", "if True:", ["test_waiting_bells_do_not_pile_up"]),
    ("pane gone", '"its pane is gone" if "pane_not_found" in got.stdout + got.stderr else NO_HERDR', "NO_HERDR", ["test_closed_pane_stops_trying_even_with_a_pinger"]),
    ("dead pinger", "return False  # the lock was free", "pass  # the lock was free", ["test_dead_pinger_is_not_trusted_and_a_new_one_rings"]),
    ("own slot", '"pending_urgent" if urgent else "pending_bell")', '"pending_bell")', ["test_urgent_does_not_wait_for_a_normal_bell"]),
    ("process gone", "if waiting.exists() and time.time() > due_time(waiting) + 30:", "if False:", ["test_pinger_rings_for_a_bell_whose_process_is_gone"]),
    ("open dialog", 'if info.get("agent_status") == "blocked":', "if False:", ["test_open_dialog_holds"]),
    ("Codex mark", ', "codex": "›"}', "}", ["test_real_codex_screens"]),
    ("other agents focused", 'if info.get("focused") else ""', 'if False else ""', ["test_other_agents_ring_unless_focused"]),
    ("bell lock", 'with locked(agent_dir(name) / "bell.lock"):  # two', "with contextlib.nullcontext():  # two", ["test_two_senders_at_once_ring_once"]),
    ("relay", "log(attempt(relay_bells))", "pass", ["test_sender_without_herdr_leaves_the_bell_to_the_pinger"]),
    ("moved during pass", "if self.stretch(pane, fresh) != stretch or", "if False or", ["test_moved_during_the_pass"]),
    ("count per task", "if live.get(i) == m[\"updated\"]}", "if task and False}" if False else "if False}", ["test_a_detour_does_not_restart_the_count"]),
    ("swarm blind", 'or any(not r.get("pane") for r in mine):', "or False:", ["test_swarm_could_not_see_the_agent"]),
    ("already the owner", 'if owner != before["owner"]:\n        parts', "if args.owner:\n        parts", ["test_owner_is_told_only_when_it_changes"]),
    ("title in a notice", 'else new + again)', 'else new + again + task["title"])', ["test_task_notices_hold_nothing_from_the_board"]),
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
    ("pane id", "not PANE_ID.fullmatch(pane)", "False", ["test_join_refuses_what_would_confuse"]),
    ("config shape", "if not isinstance(cfg, dict) or", "if False and", ["test_config_without_agents"]),
    ("bus file name", 'if name.lower().endswith((".json", ".lock", ".tmp")):', "if False:", ["test_join_refuses_what_would_confuse"]),
    ("twin group", "        if twin:", "        if False:", ["test_join_refuses_what_would_confuse"]),
    ("groups by hand", "if not isinstance(groups, dict) or", "if False and", ["test_join_with_a_config_written_by_hand"]),
    ("agent by hand", "if not isinstance(agents.get(name, {}), dict):", "if False:", ["test_join_with_a_config_written_by_hand"]),
    ("private files", "os.O_NONBLOCK, 0o600", "os.O_NONBLOCK, 0o666", ["test_only_the_owner_can_read_new_files"]),
    ('queued is not read', 'state = "waiting"\n                elif', 'return "read"\n                elif', ["test_queued_is_not_read"]),
    ('queue row without text', 'mark in str(row.get("content", mark))', 'mark in str(row.get("content", ""))', ["test_queue_rows_without_their_text"]),
    ('tool results', 'elif mark in shown_text(row):', 'elif mark in line:', ["test_the_mark_in_a_tool_result_is_not_the_message"]),
    ('older unread stays', 'if at > cursor(name):  # a', 'if set_cursor(name, p["n"]) is None and False:  # a',
     ["test_an_older_unread_message_stays_unread"]),
    ('reads catch up', 'while any(p["seen"] and p["n"]', 'if any(p["seen"] and p["n"]', ["test_read_messages_catch_up"]),
    ('seen in the chat is said', '{"read": " (already in your chat)", ', '{', ["test_read_messages_catch_up"]),
    ('comes a second time', ', "coming": " (also on its way into your chat: do it once)"}', '}', ["test_read_says_what_will_come_a_second_time"]),
    ('question read directly', '    questions_read(name, inbox(name)', '    (name, inbox(name)', ["test_a_question_read_in_the_session_is_not_raised_again"]),
    ('bell looks again', '    rows = news(name, "read", "coming")', '    rows = unread(name)', ["test_queued_is_not_read"]),
    ('wait counts posted mail', 'if new := news(me, "read", "coming"):', 'if new := unread(me):', ["test_wait_does_not_end_for_what_the_session_gets_anyway"]),
    ('ended session', 'elif p["session"] in running and', 'elif', ["test_wait_ends_when_the_session_ended_before_it_read"]),
    ('hidden for ever', ' and 0 <= time.time() - p["at"] < COMING_S:', ':', ["test_wait_does_not_hide_a_message_for_ever"]),
    ('moment before the post', '                time.sleep(QUEUE_LOOK_S)', '                time.sleep(0)', ["test_wait_leaves_a_moment_for_the_post"]),
    ('negative start', ' and 0 <= p["start"] < 1 << 60:', ':', ["test_a_damaged_record_of_posts_is_forgotten"]),
    ('pane not enough', 'if seen.get("name") == name else None', 'if True else None', ["test_only_the_recipient_gets_it"]),
    ('pane before registration', 'for session in (in_pane, own):', 'for session in (own, in_pane):', ["test_the_pane_wins_over_an_older_registration"]),
    ('one name for a session', '.items() if session != here}', '.items()}', ["test_the_pane_wins_over_an_older_registration"]),
    ('clock that was wrong', 'and 0 <= time.time() - p["at"]', 'and time.time() - p["at"]', ["test_wait_does_not_hide_a_message_for_ever"]),
    ('two names for a session', 'if other not in (None, name)), None)', 'if False), None)', ["test_a_session_with_a_name_in_herdr_joins_as_that"]),
    ('infinite numbers', 'OSError, OverflowError, RecursionError', 'OSError, RecursionError', ["test_a_damaged_record_of_posts_is_forgotten"]),
    ('session not running', 'if here in claude_sessions() else "CHECK', 'if True else "CHECK', ["test_the_pane_wins_over_an_older_registration"]),
    ('agent with a quiet pane', 'if name in local.get("quiet", {}):', 'if False:', ["test_never_to_an_agent_with_a_quiet_pane"]),
    ('post into a quiet pane', 'None if person_chats_in(quiet_panes(), at, session) else running[session]', 'running[session]', ["test_never_into_a_quiet_pane"]),
    ('only own text is posted', 'post(to, n, sender, text, topic) if direct else ""', 'post(to, n, sender, text, topic)', ["test_only_a_command_that_says_so_posts"]),
    ('unseen post rings', 'return state or "its session took', 'return state or "read" or "its session took', ["test_falls_back_to_the_bell_and_says_so"]),
    ('failed post is forgotten', 'if not state or p["n"]', 'if p["n"]', ["test_an_error_in_the_post_still_rings"]),
    ('joined for a registered session', '.get("pane") and not registered(name):\n        return 0', '.get("pane"):\n        return 0', ["test_quick_notices_share_one_line"]),
    ('line for a registered session', 'if not agent or not (agent.get("pane") or registered(name)):', 'if not agent or not agent.get("pane"):', ["test_quick_notices_share_one_line"]),
    ('topic is named', ' or EVENT.fullmatch(topic) else ""', ' else ""', ["test_a_published_topic_is_named"]),
    ('topic is checked', 'if BELL_NAME.fullmatch(topic) or EVENT.fullmatch(topic) else ""', 'if topic else ""', ["test_a_published_topic_is_named"]),
    ('read at the same moment', '    if at > cursor(name):  # a', '    if True:  # a', ["test_a_read_at_the_same_moment_hides_nothing"]),
    ('renamed in Herdr', 'if at and herdr[at].get("name") not in (None, name):', 'if False:', ["test_a_session_renamed_in_herdr_gets_no_mail_for_its_old_name"]),
    ('late bell not too early', '            defer_bell(to, COMING_S, 0, urgent)', '            defer_bell(to, 60, 0, urgent)', ["test_a_late_bell_also_without_a_pane"]),
    ('late bell is planned', '            defer_bell(to, COMING_S, 0, urgent)', '            pass', ["test_a_late_bell_also_without_a_pane"]),
    ('no bell on its way', '    rows = news(name, "read", "coming")', '    rows = news(name, "read")', ["test_no_bell_for_what_is_on_its_way"]),
    ('sooner bell', ' <= time.time() + due + 5:', ':', ["test_a_late_bell_does_not_hold_back_an_earlier_one"]),
    ('late bell again', 'if defer and news(name, "read"):', 'if False:', ["test_the_late_bell_comes_again_for_a_later_message"]),
    ('sandboxed sender', '    except PermissionError:  # a sandbox', '    except ZeroDivisionError:  # a sandbox', ["test_a_sandboxed_sender_leaves_the_line_to_the_pinger"]),
    ('yes to a permission', '    if not close and not question:', '    if False:', ["test_never_a_yes_to_a_request_for_permission"]),
    ('kind of dialog unknown', 'about.get("waitingFor") == "input needed"', 'about.get("waitingFor") != "permission prompt"', ["test_never_a_yes_to_a_request_for_permission"]),
    ('close on a question', '    if close and question:', '    if False:', ["test_close_is_only_for_permission"]),
    ('close without a dialog', '    if args.close:', '    if False:', ["test_close_is_only_for_permission"]),
    ('same dialog', '    if [(seen.get("agent_session") or {}).get("value"), seen.get("agent_status"), seen.get("state_change_seq")] != [session, "blocked", seq]:',
     '    if False:', ["test_nothing_goes_to_a_dialog_that_is_not_the_same"]),
    ('same question on the screen', 'if asks and now == asks else (None', 'if True else (None', ["test_nothing_goes_to_a_dialog_that_is_not_the_same"]),
    ('text only after Esc', '                if not more and new.endswith("\\n") and only_refusals(new.splitlines(), before):', '                if True:', ["test_nothing_is_said_when_esc_did_not_close_it"]),
    ('Herdr refused the key', 'if ask_herdr("pane", "send-keys", pane, "esc").returncode:', 'if ask_herdr("pane", "send-keys", pane, "esc") is None:', ["test_nothing_is_said_when_esc_did_not_close_it"]),
    ('look again before Esc', 'if why := open_dialog(q)[1]:', 'if (why := open_dialog(q)[1]) and False:', ["test_no_key_when_a_person_was_faster"]),
    ('no chat to see it in', '        if not path:\n            return "its chat', '        if False:\n            return "its chat', ["test_no_key_without_a_chat_to_see_it_in"]),
    ('allowed and then stopped', ' and row.get("toolDenialBeforeRun") is True:', ':', ["test_only_claude_codes_own_note_says_that_esc_closed_it"]),
    ('refused by a rule', 'if row.get("toolDenialKind") == "user-rejected" and', 'if', ["test_only_claude_codes_own_note_says_that_esc_closed_it"]),
    ('older refusal', 'open_calls(chat.readlines())', 'set()', ["test_only_claude_codes_own_note_says_that_esc_closed_it"]),
    ('one that ran', '            elif row.get("toolDenialKind") != "cancelled":', '            elif False:', ["test_only_claude_codes_own_note_says_that_esc_closed_it"]),
    ('one skipped behind it', '            elif row.get("toolDenialKind") != "cancelled":', '            else:', ["test_a_question_is_answered"]),
    ('one not settled', 'return refused and calls <= settled', 'return refused', ["test_only_claude_codes_own_note_says_that_esc_closed_it"]),
    ('row of a subagent', 'if kind and not row.get("isSidechain") else None', 'if kind else None', ["test_only_claude_codes_own_note_says_that_esc_closed_it"]),
    ('row that cannot be read', '            return False  # it may be', '            continue  # it may be', ["test_only_claude_codes_own_note_says_that_esc_closed_it"]),
    ('call at work before', 'calls, settled, refused = set(calls), set(), False', 'calls, settled, refused = set(), set(), False', ["test_a_call_that_was_at_work_before_must_be_settled_too"]),
    ('call that broke off long ago', 'if row["message"].get("id") != last:', 'if False:', ["test_a_call_that_was_at_work_before_must_be_settled_too"]),
    ('copies in other rows', '{"assistant": "tool_use", "user": "tool_result"}.get(row.get("type"))', '{"assistant": "tool_use", "user": "tool_result"}.get(row.get("type"), "tool_result")', ["test_copies_of_calls_and_results_do_not_count"]),
    ('clock set back', 'return 0 <= time.time() - q.get("closing", 0)', 'return time.time() - q.get("closing", 0)', ["test_an_interrupted_answer_does_not_block_for_ever"]),
    ('answered since', 'if now.get("dialog") != q["dialog"] or', 'if', ["test_the_pinger_does_not_close_what_was_answered_meanwhile"]),
    ('answer on the way', ' or under_way(now):', ':', ["test_an_answer_that_was_stopped_half_way_is_told"]),
    ('interrupted answer is told', 'if now.get("closing"):', 'if False:', ["test_an_answer_that_was_stopped_half_way_is_told"]),
    ('who may close a dialog', 'if sender not in (q["to"], orchestrator_of(q["from"])):', 'if False:', ["test_only_who_was_asked_closes_a_dialog"]),
    ('two answers at once', ' or under_way(questions[qid]):', ':', ["test_two_answers_at_once_press_one_key", "test_an_interrupted_answer_does_not_block_for_ever"]),
    ('interrupted answer', '< CLOSING_S', '< 1e6', ["test_an_interrupted_answer_does_not_block_for_ever"]),
    ('answer where a person chats', '    if person_chats_in(quiet_panes(), pane, session):\n        return None, "a person', '    if False:\n        return None, "a person', ["test_never_where_a_person_chats"]),
    ('answered dialog is not raised', '"times": 1, "pane": None, "dialog": None,', '"times": 1,', ["test_a_question_is_answered"]),
    ('asked again', '        if old:', '        if False:', ["test_asked_again_and_not_used"]),
    ('not used is told', 'if q["state"] == "answered" and q["times"] == 1:', 'if False:', ["test_asked_again_and_not_used"]),
    ('not used is told once', 'if q["state"] == "answered" and q["times"] == 1:', 'if q["state"] == "answered":', ["test_asked_again_and_not_used"]),
    ('stale registration', '--here again" if own else ""', '--here again" if False else ""', ["test_an_agent_registers_itself_without_herdr"]),
    ('what to do with it', ' [{POST_ADVICE}]"', '"', ["test_idle_agent_reads_at_once"]),
    ('one question per dialog', 'if steady and q["dialog"] != dialog:', 'if True:', ["test_a_dialog_is_raised_once_with_its_text"]),
    ('dialog seen twice', 'if dialog and steady and', 'if dialog and', ["test_a_dialog_is_raised_once_with_its_text"]),
    ('raised by two pingers', 'if dialog and any(q["dialog"] == dialog for q in questions.values()):', 'if False:', ["test_two_pingers_raise_one_question"]),
    ('closed by hand but still open', 'for q in read_local("questions.json").values() if q["dialog"]]', 'for q in open_questions() if q["dialog"]]',
     ["test_a_question_closed_by_hand_is_not_raised_again"]),
    ('gone dialog forgotten', 'state="closed", dialog=None)', 'state="closed")', ["test_a_question_closed_by_hand_is_not_raised_again"]),
    ('long command cut', 'if len(" ".join(command)) > 300 else ""', 'if False else ""', ["test_a_long_command_is_cut_in_the_mail"]),
    ('old questions dropped', '> FORGET_S:', '> 1e12:', ["test_old_finished_questions_are_dropped"]),
    ('question ids', 'default=0) + 1}"\n        for q in list', 'default=0) * 0 + len(questions)}"\n        for q in list', ["test_old_finished_questions_are_dropped"]),
    ('only finished questions dropped', 'if q["state"] in ("used", "closed") and not q["dialog"]', 'if not q["dialog"]', ["test_old_finished_questions_are_dropped"]),
    ('nobody waits', 'and not someone_waits(me):', 'and True:', ["test_read_says_that_nobody_waits_any_more"]),
    ('dialog closed by hand', 'if steady and q["dialog"] != dialog:', 'if False:', ["test_a_dialog_closed_by_hand_closes_its_question"]),
    ('draft below a dialog', 'if last is None:', 'last = len(rows) if last is None else last\n    if first == len(rows):', ["test_what_a_dialog_says"]),
    ('dialog ends at its last line', 'default=len(rows))\n    last = max(', 'default=len(rows))\n    last = len(rows) if len(rows) > first else max(', ["test_a_dialog_is_raised_once_with_its_text"]),
    ('line in a command', 'if raw[i].startswith("───")), default=max(first', 'if rows[i].startswith("───")), default=max(first', ["test_what_a_dialog_says"]),
    ('half-drawn screen', 'if steady and q["dialog"]', 'if q["dialog"]', ["test_a_redrawn_dialog_is_the_same_dialog"]),
    ('pane width', 're.sub(r"[\\s/]", "", said(', 're.sub(r"^$", "", said(', ["test_a_redrawn_dialog_is_the_same_dialog"]),
    ('second dialog', 'dialog.append(asks or', 'dialog.append("" and', ["test_a_dialog_right_after_another_is_raised_too"]),
    ('one bad read', 'if q["dialog"][:3] == dialog), "")', 'if False), "")', ["test_a_dialog_right_after_another_is_raised_too"]),
    ('dialog in a quiet pane', ' and not person_chats_in(quiet, pane, session):', ':', ["test_a_dialog_in_a_quiet_pane_is_not_read"]),
    ('closed for others', ', *(q["from"] for q in raised)]):', ']):', ["test_a_pinger_for_others_still_closes_a_dialog"]),
    ('repeat without Herdr', 'return self.repeat()', 'return []', ["test_repeats_go_on_without_herdr"]),
    ('swapped folder', 'if os.path.exists(path) and os.path.samefile(path, ROOT)', 'if False', ["test_a_swapped_bus_folder_changes_nothing"]),
    ('quiet for every bus', 'for part in read_all_local("local.json").values()', 'for part in [read_local("local.json")]', ["test_a_quiet_pane_holds_for_every_bus"]),
    ('read-only disk', 'if e.errno == errno.EROFS:', 'if False:', ["test_a_read_only_disk_is_a_refusal_too"]),
    ('sandbox advice', 'and str(e.filename).startswith(str(LOCAL)):', 'and False:', ["test_a_sandbox_is_told_what_it_cannot_write"]),
    ('wait lock held', 'with contextlib.suppress(BlockingIOError):', 'with contextlib.suppress():', ["test_the_wait_lock_cannot_stop_others"]),
    ('dialog of another agent', '== "blocked" and not other_agent(name, seen) and', '== "blocked" and', ["test_dialogs_that_are_not_raised"]),
    ('no second copy', 'if any(r.get("topic") == q["id"] for r in unread(message["to"])):', 'if False:', ["test_an_unanswered_question_is_repeated"]),
    ('repeat wait', '< ASK_AGAIN_S[min(q["times"], len(ASK_AGAIN_S)) - 1]:', '< 0:', ["test_an_unanswered_question_is_repeated"]),
    ('finished question', 'if q["state"] not in (*UNANSWERED, "answered"):', 'if False:', ["test_refusals_are_one_plain_line"]),
    ('read by the orchestrator', '        questions_read(me, new)', '        pass', ["test_ask_answer_used"]),
    ('only the asker used it', 'if args.used and me != q["from"]:', 'if False:', ["test_ask_answer_used"]),
    ('private outside', 'return os.open(path, flags, 0o600)', 'return os.open(path, flags, 0o644)', ["test_only_the_owner_can_read_what_is_kept_outside"]),
    ('quiet pane id', 'filter(None, (args.pane, args.quiet_pane))', 'filter(None, (args.pane,))', ["test_what_join_protects_is_said"]),
    ('a person chats there', 'if person_chats_in(quiet, pane, (info.get("agent_session") or {}).get("value")):', 'if False:', ["test_nothing_is_typed_where_a_person_chats"]),
    ('the session moved', '(session and session == q.get("session"))', 'False', ["test_nothing_is_typed_where_a_person_chats"]),
    ('questions per bus', 'found.get(this_bus(found), {})', '(next(iter(found.values())) if found else {})', ["test_two_buses_do_not_share_questions"]),
    ('stuck watch', 'log(attempt(stuck.look))', 'pass', ["test_the_watching_pinger_raises"]),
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
    ("last one done", 'if tid not in t["after"] or unfinished(t, tasks):', 'if tid not in t["after"]:', ["test_the_last_one_done_opens_it"]),
    ("only the next step opens", 'if tid not in t["after"] or unfinished(t, tasks):', 'if unfinished(t, tasks) and tid in t["after"]:', ["test_a_chain_opens_step_by_step"]),
    ("hold by hand", 'if state(t) == "waiting":\n                set_state(t, "open")', 'if t["status"] == "blocked":\n                set_state(t, "open")', ["test_a_hold_by_hand_stays"]),
    ("hold on a waiting task", "    old = state(task)\n    if new == old:", '    old = state(task)\n    if new == task["status"]:', ["test_a_hold_by_hand_stays"]),
    ("wait after a hold", 'new == "open" and old != "waiting":', "False:", ["test_ending_a_hold_does_not_end_the_wait"]),
    ("circle", "        if i in later:", "        if False:", ["test_refused"]),
    ("after a dropped one", 'if tasks[i]["status"] == "dropped":\n            sys.exit', 'if False:\n            sys.exit', ["test_refused"]),
    ("planted circle", "and i not in found]", "and (i not in found or len(found) < 999)]", ["test_a_changed_board_can_neither_loop_nor_speak"]),
    ("planted task number", "if TASK_ID.fullmatch(i) and parent in", "if parent in", ["test_a_changed_board_can_neither_loop_nor_speak"]),
    ("planted after", 'for i in task.get("after", []) if TASK_ID.fullmatch(i))', 'for i in task.get("after", []))', ["test_a_changed_board_can_neither_loop_nor_speak"]),
    ("planted status", 't["status"] if t["status"] in STATUSES else "unknown"', 't["status"]', ["test_a_changed_board_can_neither_loop_nor_speak"]),
    ("a note is no news", '!= (old, before["owner"], before["pri"]):', "!= 0:", ["test_a_followed_task_tells_each_change_but_not_a_note"]),
    ("followed in many ways", "            parts.setdefault(name, [head])\n", "            parts.setdefault(name, []).append(head)\n", ["test_followed_in_three_ways_is_one_message"]),
    ("the sender knows", "    told.pop(sender, None)", "    pass", ["test_topics"]),
    ("moved files", '"--no-renames", ', "", ["test_a_commit_tells_whoever_follows_what_it_changed"]),
    ("whole folder names", 'event.startswith(key + "/")', "event.startswith(key)", ["test_paths"]),
    ("planted entry", "if EVENT.fullmatch(key) and (key == event", "if (key == event", ["test_a_repository_name_cannot_carry_words_to_an_agent"]),
    ("file names", "for e in found if EVENT.fullmatch(e)][:3]", "for e in reversed(found)][:3]", ["test_a_commit_tells_whoever_follows_what_it_changed"]),
    ("joined", "        if not 0 < left <= JOIN_S:", "        if True:", ["test_notices_close_together_are_one_bell", "test_ten_changes_ring_once_now_and_once_later"]),
    ("urgent is not joined", "if notice and not urgent and", "if notice and", ["test_messages_and_urgent_notices_are_never_joined"]),
    ("a message is not joined", "if notice and not urgent and", "if not urgent and", ["test_messages_and_urgent_notices_are_never_joined"]),
    ("joining lock", 'with locked(agent_dir(name) / "bell.lock"):\n        stamp', "with contextlib.nullcontext():\n        stamp", ["test_two_notices_at_the_same_moment_do_not_both_ring"]),
    ("joined without a pane", '    if not (config()["agents"].get(name) or {}).get("pane") and not registered(name):\n        return 0\n', "", ["test_without_a_pane_nothing_waits"]),
    ("joined bell starts a new wait", "    if args.joined:", "    if False:", ["test_notices_close_together_are_one_bell"]),
    ("joined, process gone", "(False, False), (False, True)):", "(False, False)):", ["test_pinger_rings_for_a_joined_bell_whose_process_is_gone"]),
    ("waiting is not urgent", 'args.pri == "P00" and not waits', 'args.pri == "P00"', ["test_urgent_only_when_it_can_start"]),
    ("opened P00 is urgent", 'if board["tasks"][i]["pri"] == "P00"}', "if False}", ["test_urgent_only_when_it_can_start"]),
    ("waiting again", 'and not (unfinished(task, tasks) and task["status"] != "blocked")', "", ["test_waiting_again_after_the_first_one_was_reopened"]),
    ("news for the sender", 'if name == sender and set(news)', 'if False and set(news)', ["test_the_one_who_drops_it_sees_what_that_means_for_their_own_tasks"]),
    ("blocked and handed over", "[head] if new != old else []", "[]", ["test_a_new_owner_hears_that_it_is_blocked"]),
    ("empty --after", "        if args.after is not None:\n            task", "        if args.after:\n            task", ["test_refused"]),
    ("how to go on", 'if new == "dropped" and tid in t["after"]', 'if False and tid in t["after"]', ["test_a_dropped_one_says_how_to_go_on"]),
    ("the owner hears of a wait", "    if moved:", "    if False:", ["test_after_can_change"]),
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
