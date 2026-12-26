# Commands

| Command | What it does |
|---|---|
| `init`, `join NAME` | make the bus; add an agent, change its pane or reminders, or add it to a group |
| `join NAME --here` | run by a Claude Code or Codex agent: its mail wakes that session, and later [the one that follows it](delivery.md#closing-and-opening-again) in that folder |
| `join NAME --here --bus blog` | work with the agents of the project `blog`, on their bus; for a project that has no other agents yet |
| `join NAME --here --take` | the name comes along from the window that has it, with its mail and tasks; that window is told |
| `join NAME --here --bus own` | [several projects on one bus from before](#several-projects-on-one-bus-from-before): this one gets its own; `--bus shared`: they are one team |
| `join none --here` | this chat has no name, and gets none by itself |
| `send --to NAME "text"` | message one agent, several (`a,b`), or a group (`join NAME --group team`). A name means your own project's agent; `codex@blog` is the one of the project `blog`, `team@blog` its group |
| `read --me NAME` | print new messages, mark them read, then list your open tasks. An agent that names another one sees that mail, and it stays unread there |
| `pick-up NAME` | any agent with a shell can go on with another agent's work. The page shows open tasks, recent mail, and what the agent was asked and did if its Claude Code or Codex log is available here. Use `--take` to claim open tasks, `--words` for more of the user's words, and `--chat ID` to choose a previous chat shown on the page. A named agent can run it from a plain shell with `--me NAME`. |
| `find "retry login"` | what was said, however long ago, newest first: in the letters that an agent got or sent, archived ones and those to other projects too, and in the titles and notes of all tasks. Each word has to be there, in any order. Whoever leads a group also finds what it wrote, and a person at a terminal everything of the project. Whoever came from another project (`join NAME --here --bus blog`) goes on finding what was said there until then, shown as `codex@shop#12` and `T3@shop` (`task show T3@shop` has all of it); so does the person, but not whoever leads the new group. It marks nothing |
| `find --letter 'codex#12'` | one of the letters found, whole, with the one before and after it between the same two |
| `read --group team --me lead` | for whoever leads: messages, task changes and commits since the last look |
| `peek --me NAME` | count new messages without marking them |
| `task add`, `task update`, `task show`, `task list` | the shared task list; a new task tells its owner, a finished or blocked one tells whoever added it, and its owner when somebody else closed it |
| `task update T4 --owner codex` | the task is with `codex` from now on. Whoever had it hears that, at once if it was at work on it, and `codex` reads who had it in work and for how long: what is done stands in the notes, `task show T4`. A former owner who goes on with it all the same reads whose task it is now, and the present owner is told |
| `task add --pri P0`, `task update T4 --pri P4` | from `P000`, before everything else, over `P00`, `P0`, `P1`, `P2` and `P3` to `P4`, after everything else: an agent begins it when it has nothing else to do. To put something off until you say so, park it. Whoever gets a task with `P000` or `P00` hears of it as urgent mail |
| `task add --after T4`, `task update T9 --after T4` | a task that waits: it opens by itself when T4 is done, and its owner is told; if T4 is blocked or dropped, the owner hears that too |
| `task update T9 --with T4`, `task update T9 --with none` | the two tasks are one problem: their owners are told about each other, and hear when the other's task changes; `none` takes T9 out again |
| `task update T4 --status parked --until 2w --note "no budget now" --yes "park it"` | not now: the task leaves the list, and `task list --parked` shows it with why and until when (`12h`, `3d`, `2w`, `"2027-01-31 14:00"`, or `--after T7` for when that is done). Then it stands on top of `board`, and the lead of its owner, or whoever parked it, is told once to ask the user: open it, or later? |
| `task update T4 --status open --yes "take it up"` | only the user parks a task, takes it out again or puts it off once more. `--yes` holds their own words. They must stand in the chat that runs this, typed there by a person or chosen in Claude Code's question dialog. What was said last wins, and a sentence does not take back what it did: the one that parked a task does not open it. To park one, it has to be of the last day. The history of the task keeps their sentence, up to 300 characters round those words. At a terminal nobody needs `--yes` |
| `task add --files shop/src/cart.py`, `task update T4 --files none` | which files a task holds while it is open; `none` lets go of them |
| `who`, `who path:shop/src/cart.py`, `send --to path:shop/src/cart.py "text"` | the agents, and who holds what; who holds one file or folder; write to that agent |
| `subscribe T4`, `publish topic:release "text"` | hear when a task changes, or when someone publishes to a topic or a path; tell everyone who follows that topic or path |
| `ask --to NAME "question"`, `answer Q1 "text"`, `question` | ask for a decision, answer it, and list what is still open; in Herdr, `answer` also closes a question on a Claude Code agent's screen |
| `wait --me NAME` | return when new mail misses the session. Quiet sends, broadcasts and task assignments leave the wait running |
| `agent-turn tests -- npm test` | a command of its own, not `agent-bus`: it runs what stands behind `--` when nobody else in this project has the turn `tests`, and waits until then. Who waits reads who has it, at once and then every minute. The name is yours: `tests`, `deploy`, `test:e2e`. Worktrees and clones share their turns, two projects do not, and nobody has to have joined. The turn is over when the command has ended, also after a crash or Ctrl-C; what it leaves in the background does not keep it. Inside its own turn a command goes straight on. When two would wait for each other for ever, one of them is refused and runs nothing. With three or more it is no queue: any of those who wait can be next. `join` shows the last five turns that this project has had, each with the program that it ran. Of a command only that name is kept or shown, never a word behind it, for that can be a password. `&&` ends what is in the turn, so write `cd web && agent-turn tests -- npm test`, and for two commands `agent-turn tests -- sh -c "npm run build && npm test"` |
| `board` | open questions, then tasks to do, most important first, then blocked and just finished ones; each with its latest change or note |
| `now` | one row per agent: unread mail and main task; also the state of a registered session or Herdr pane |
| `graph` | who messaged whom in the last 24 hours, how often, and each agent's tasks |
| `ping --to NAME --watch 60` | keep running: ring for mail that Codex sends from its sandbox, and remind idle agents of their main task |
| `help`, `help COMMAND` | the guide, or one command with examples |

`--from` and `--me` can be left out in a session that ran `join NAME --here`, in a non-Codex agent’s Herdr pane, and where
`AGENT_BUS_NAME` is set. When you type a command in a terminal of your own, you are `you`: `agent-bus send --to lead "ship it"`
comes from you, and `agent-bus read` shows what the agents send back. A session that signs with a name no agent has, such as
`--from ci`, sends under its own, with that one in front of the text, so an answer arrives. A program of another kind that gives its commands a terminal
counts as you, too: set `AGENT_BUS_NAME` there.

**Which project a command means:** that of its chat, wherever the chat has gone since; else that of the folder. In a folder that
belongs to no project, `who`, `board` and `now` show each project, and a name is enough if only one project has it: else the command
lists the addresses and does nothing. Your home folder is no project, unless a chat was opened in it. A project keeps its bus when its
folder gets another name: by the `origin` of its repository, or else the join asks you. What is sent to `you` is shown in every folder.
`AGENT_BUS_ROOT` puts everything on one bus, in the folder that it names.

## Several projects on one bus from before

Before each project had its own bus, all agents of a computer shared one. If yours come from two projects, nobody but you knows whether
they work together, so the agents ask you: when one writes to a name of the other project, when a name is taken, and below `board`,
`task list` and `who`. Until you have said it, a name, a group and `all` mean one's own project there, and nothing else is sent;
`send --to codex@blog` still writes across on purpose, and `path:blog/src/cart.py` names its project, too. You say it once, through
any agent of the project:

- `join NAME --here --bus own`: this project gets a bus of its own. Its agents go there with their mail and tasks. Each unread
  message, task and question goes to the project in which it was written, also when it is for a name that only the other one has
  now, and a task that somebody is doing goes where they are at it. What an older version has written does not say where: it goes
  with its author if their chat's log shows since when the name is theirs. Else it stays with the agent that has it. The command
  lists what nobody can tell, and what waits for a name that has no window there yet. An open `wait` ends, and `read` says to start
  it again.
- `join NAME --here --bus shared`: they are one team, as before, and nobody asks again.

[Back to the front page](../README.md)
