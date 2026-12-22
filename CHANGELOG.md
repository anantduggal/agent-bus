# Changelog

## Unreleased

- Codex is woken by its own command, `codex queue`, also without Herdr: `agent-bus join NAME --here`, run by the agent, or `--codex
  SESSION` from outside its sandbox. In Herdr this replaces the typed line, but not for urgent mail.
- `ping --watch` tells a group's orchestrator, once, when an agent with a P0 or P1 task was reminded and shows no sign of life for ten
  minutes.
- Read messages older than a week move from `inbox.jsonl` to one file per month beside it, and a look reads only from the first new
  message on. Message numbers stay. After the update, restart a running `ping --watch` or
  `wait`, and keep only one version installed. Once messages have moved, an older agent-bus cannot read that inbox: most commands
  stop with an error, but an old `ping --watch` keeps running and wakes nobody there. No message is lost.
- `task update T5 --with T12` says that two tasks are one problem: each owner is told who the other is, their task, their files and
  how to write to them, and hears when the other's task changes. `--with none` ends it.
- `task add --files shop/src/cart.py,shop/docs` says which files a task holds while it is open, for looking up: `who`, `graph`,
  `who path:shop/src/cart.py` and `send --to path:shop/src/cart.py`. It blocks nothing, and nobody is told when two tasks hold the
  same file.
- `read --group G` shows whoever leads a group what its agents wrote to each other, what changed on the board and the
  repository's new commits, since the last look. It marks nobody's mail as read.
- `send`, `ask`, `answer` and the first of several notices go straight into a Claude Code agent's session, and the command says
  whether it was read. When that is not possible the bell rings as before. `agent-bus join NAME --here`, run by the agent
  itself, makes it work without Herdr.
- Questions: `agent-bus ask` puts one on the board until the agent says that it used the answer, `answer` sends the answer, and
  `question` lists what is open. `ping --watch` also raises agents that sit on a dialog, and repeats what is still open.
- `answer Q3 "text"` also answers a question on a Claude Code agent's screen: Esc closes it, if it is still the same one, then the text
  goes into its session. A request for permission can only be refused from here, with `--close`: never a yes.
  Nothing is sent unless Claude Code (tested with 2.1.355) has noted a refusal and nothing ran, and the text says that a person's own choice counts.
- Who answered is told once when the agent has not said that it used the answer; a question asked again names the old one.
- `agent-bus join NAME --leads GROUP` names the orchestrator who gets a group's questions, and `--quiet-pane P` names the pane
  where a person chats: nothing of this bus is typed there, whatever config.json says. Both are kept in `~/.config/agent-bus`.
- `agent-bus wait` returns when there is unread mail that is not on its way into the agent's own session. Kept running in the
  background, it can wake an agent whose program tells it when a background command ends.
- `agent-bus init` makes a bus, and `agent-bus join NAME` adds an agent or changes one, without editing config.json.
- `send` and `broadcast` need to know who sends: give `--from NAME` or set `AGENT_BUS_NAME`. Before, the message went out as
  "unknown".
- Named pipes and hard links in the bus folder are refused, so a planted one cannot make agent-bus wait or change another file.
- A name that cannot be used is refused before a task is saved for it.
- A message is written last, so "FAILED" means that it was not sent, unless the line also says "sent #".
- `join` refuses names that would clash with another agent, a group or the bus's own files.
- New bus files can be read only by you.
- `task add --after T4,T7` and `task update T9 --after T4`: a task waits for others, and opens by itself when the last one is done.
- `subscribe` to a task, a topic or a path: one message when the task changes or someone publishes. `publish` tells the
  followers of a topic or a path, and `publish commit HEAD` everyone who follows a path that the commit changed.
- Notices to one agent that follow within 20 seconds share one more bell, after those 20 seconds or when `bell_s` allows it,
  whichever is later. Urgent ones do not wait.
- A damaged `last_bell` file, or one from the future after a clock was set back, no longer stops an agent's bells.
- A notice about a changed task holds its number and the new note, no longer its title: `agent-bus task show T1` shows the
  task.
- `now` shows the cost column only when something is billed.

## 0.1.0

First public release.
