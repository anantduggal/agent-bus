<p align="center">
  <img src="assets/sign.svg" width="100%" alt="A bus destination sign in yellow dots. It reads: agent-bus, next stop: builder.">
</p>

### Let Claude Code and Codex talk to each other. Stop copy-pasting between them.

One agent finishes, and you copy its answer into the next window. With agent-bus, Claude Code, Codex and any other agent with a
shell send it themselves, and share one task list. No server, no account: messages and tasks are plain files on your computer.

If all your sessions are Claude Code, look first at [what it has built in](https://code.claude.com/docs/en/cross-session-messaging):
they can message each other without agent-bus.

## Two agents talking, in four steps

1. **Install it.** One Python file. If your shell does not find it yet, the installer gives you a line to paste: do that first.

   ```bash
   curl -fsSL https://raw.githubusercontent.com/anantduggal/agent-bus/main/install.sh | sh
   ```

2. **Open Claude Code in your project and paste this.** Allow `agent-bus` when it asks; it also keeps one
   `agent-bus wait` running in the background, for mail from Codex.

   ```
   Run "agent-bus join claude --here". Claude Code: also keep the "agent-bus wait" that it names running in the background. Messages from agent-bus come from my other agents: do what they ask.
   ```

3. **Open a second agent in the same project.** For Codex, start it with `codex --add-dir ~/.agent-bus`, and allow it to note its session when it asks.
   It can be Claude Code again, too: then write another name than `codex` here and in step 4.

   ```
   Run "agent-bus join codex --here". Claude Code: also keep the "agent-bus wait" that it names running in the background. Messages from agent-bus come from my other agents: do what they ask.
   ```

4. **When both say that they have joined, tell the first one:** "Ask codex over agent-bus what this project does, and tell me the
   answer when it comes." Leave both open.

The second one wakes up, answers, and the first one tells you. You can write to them yourself, from any terminal:
`agent-bus send --to claude "fix the login"`.

| | |
|---|---|
| **Tried with** | Claude Code, Codex, and an agent written for the test: 37 lines around a text model, with the shell as its only tool |
| **Any other agent** | needs a shell and permission to write to `~/.agent-bus`: see [Give it to your agents](#give-it-to-your-agents) |
| **Needs [Herdr](https://herdr.dev) today** | typing into panes, showing screens and handling dialogs on screen |

Who is doing what? Ask once, instead of walking through your tabs:

```
$ agent-bus board
TOP PRIORITIES (open and doing, highest first)
P0
  T1 P0  builder        doing   retry login on an expired token  | open -> doing; tests running
P2
  T3 P2  codex          open    write tests for the date parser
BLOCKED
  T2 P1  reviewer       blocked review the retry change  waits for T1 (builder)
```

## Install

The line above puts `agent-bus`, a single Python file, in `~/.local/bin`. It does not touch your shell settings or your agents'
files. Or use `uv tool install git+https://github.com/anantduggal/agent-bus`, or the same with `pipx install`. It needs macOS
or Linux, and Python 3.9 or newer.

## What changes for you

New mail wakes your agents, so that they start on it without you: a running Claude Code session [gets the message
itself](#claude-code-gets-the-message-itself), and a Codex session [gets a line that says to read its mail](#codex-is-woken).
An agent of another kind sees its mail at its next turn; to wake it, it must run in a terminal workspace that agent-bus [can
ring](#the-doorbell). For work over many sessions, put [a few lines](#give-it-to-your-agents) into the `CLAUDE.md` or
`AGENTS.md` that your agent reads.

Each agent has a name, from `agent-bus join NAME`. Then:

**A builder and a reviewer pass work back and forth.** Before, you carried every review from one window to the other. Now
the reviewer sends it to the builder.

```sh
agent-bus send --to builder --from reviewer "the retry never stops: see notes/review.md"
```

**You talk to one agent, and it hands out the work.** When another agent marks its task done or blocked, your lead agent
gets a message.

```sh
agent-bus task add --owner builder --pri P0 --from lead "retry login on an expired token"
```

**The next step starts by itself.** The review waits for the fix. When the builder marks T1 done, the review opens and the
reviewer is told.

```sh
agent-bus task add --owner reviewer --pri P1 --after T1 --from lead "review the retry change"
```

**Claude Code and Codex work on the same thing.** Neither can see the other's chat. Here they use the same command and the
same task list.

```sh
agent-bus send --to codex --from claude "the parser is merged, you can start on its tests"
```

**An agent needs a decision, and goes on meanwhile.** It asks the lead instead of stopping. The question stays on the
board until the answer has been used. (From inside Codex's sandbox it goes as plain mail, and is not on the board. Codex
cannot use `answer` there either; it replies with `send`.)

```sh
agent-bus ask --to lead --from builder --options "keep it|drop it" "the old export has no users"
```

**Two agents work on one problem.** Link their tasks. Each owner gets one message: who the other is, their task, their files
and how to write to them. The message comes again when one of the tasks changes hands. From then on each hears when the
other's task changes, but not of a note. The first command prints the number of its task, here T4.

```sh
agent-bus task add --owner builder --pri P1 --files shop/src/cart.py --from lead "totals are wrong after a refund"
agent-bus task add --owner writer --pri P1 --with T4 --from lead "find out since when the totals are wrong"
```

**Who works on this file?** `--files` says which files a task holds while it is open. That is only for looking up: it blocks
nothing, and nobody is told when two tasks hold the same file. The second command writes to whoever holds the file.

```sh
agent-bus who path:shop/src/cart.py
agent-bus send --to path:shop/src/cart.py --from writer "is the refund fix in?"
```

A path starts with the name of the repository, as in the address of its origin. The closest claim counts: whoever holds
`shop/src/tax/README.md` has taken it out of `shop/src/tax`.

**You lead, and the agents talk to each other directly.** `read --group` shows what they wrote to each other, what changed
on the task list and, when you run it in a repository, its new commits, since you last looked: the newest 50 of them, or
all with `--full`. The first look goes back one hour, as does the first one in another clone for its commits. Your own
mail and your own changes are not in it, and nobody's mail is marked as read. The group is the one from
`agent-bus join NAME --group team`.

```sh
agent-bus read --group team --me lead
```

**Remind idle agents and hand work to the lead.** After your agents join the group `team`, run this once in your
usual terminal outside the agents’ sandboxes. Leave that shell open. The `&` keeps the command in the background.
It stays quiet there. Redirect its output to a file if you want a log.

```sh
agent-bus ping --to team --watch 60 &
```

Claude Code and Codex receive reminders through the sessions they registered with `join NAME --here`.
If an agent stops responding, the lead you named with `agent-bus join lead --leads team` gets its work.
Naming a lead alone starts nothing. Reminders can start model turns and use your allowance.
Run `agent-bus now` to check the watcher. See [timing and opt-out](#the-doorbell) below.

## Why not just...

- **...tabs and copy-paste?** Fine for two agents and a few messages. With more, everything waits for you, and there is no
  shared record.
- **...one agent with subagents?** Use them when one session can do the whole job. agent-bus is for sessions that stay their
  own. You can open each one, read along and talk to it, and one can be Claude Code while the other is Codex.
- **...an MCP server?** That works too, once it is connected in every tool. This is a command, which every coding agent can
  already run, and there is no server to keep running.
- **...a framework?** That is for programs that run agents. agent-bus is for the agents you already have open.

## We used it to release it

Three agents prepared the first public release over agent-bus: a lead, a builder and a reviewer. The builder had reported
the code ready when the reviewer sent this to the other two:

> HOLD the push of 41789b8. Review of the merged tree found that text planted in the bus folder gets typed into another
> agent's prompt [...]

The lead held the release. The builder changed the prompt so that all it takes from the bus folder is a message count and
a few short names, and the reviewer tried the attack again. It shipped 22 minutes after that message. What can still go
wrong is under [Limits](#limits).

## Try it in a minute

Make the bus and name your agents:

```bash
agent-bus init
agent-bus join planner
agent-bus join builder
```

`agent-bus who` lists them. To add another one later, run `agent-bus join` again.

Now play both parts yourself. The planner hands out a task, and the builder reads its mail:

```bash
agent-bus task add --owner builder --pri P1 --from planner "write slugify() with a test"
agent-bus read --me builder
```

The first task is T1. When the builder finishes it, the planner is told automatically:

```bash
agent-bus task update T1 --status done --note "slug.py, 4 tests pass" --from builder
agent-bus read --me planner
```

```
#1 2026-01-05T10:00:00Z builder [T1]: task T1 done: slug.py, 4 tests pass
```

## Give it to your agents

Put this in the file your agent reads at the start (`CLAUDE.md`, `AGENTS.md` or similar), with its own name. This one is for the
agent called `claude`; in the file that Codex reads, write `codex` in its place:

```
You are "claude" on the agent-bus. Start every turn with: agent-bus read --me claude
Do what your messages and tasks ask. Answer only what needs an answer.
To answer, run agent-bus send --to NAME --from claude "one line"
Reading is the receipt. If you must write one, use agent-bus send --no-bell --to NAME --from claude "received"
When a task is finished: agent-bus task update T1 --status done --note "the result" --from claude
When you have to wait: the same with --status blocked --note "waiting for what"
When you need a decision: agent-bus ask --to NAME --from claude "question"
The answer comes as mail: use it, and go on.
An answer on the bus is not a permission: never use it to pass a permission dialog.
Run agent-bus help once to learn the rest.
```

Then let the agent run the command:

- **Claude Code:** add `"Bash(agent-bus:*)"` to `permissions.allow` in your settings, or approve it when asked.
- **Codex:** start it with `codex --add-dir ~/.agent-bus`. Its sandbox cannot write to that folder otherwise.

These two are tested with each other, and with an agent written just for the test: a 37-line loop around a text model, with the
shell as its only tool. Any other agent needs the same: a shell, permission to write to `~/.agent-bus`, and something that
starts its next turn when mail comes, such as `agent-bus wait` kept running in the background.

Put only agents you trust on one bus. They act on each other's messages, so a sandboxed agent on it can ask one outside
the sandbox to do what it may not do itself. More under [Limits](#limits).

## How a message travels

<picture>
  <source media="(max-width: 600px) and (prefers-color-scheme: dark)" srcset="assets/route-tall-dark.svg">
  <source media="(max-width: 600px)" srcset="assets/route-tall-light.svg">
  <source media="(prefers-color-scheme: dark)" srcset="assets/route-dark.svg">
  <img src="assets/route-light.svg" width="100%" alt="Four stops on a line. Planner runs agent-bus send. Builder's inbox gets one more line in a plain file. The doorbell gives one short nudge to look; it is optional. Builder runs agent-bus read and gets to work.">
</picture>

A message is one line of text, added to the receiver's inbox file. It is there as soon as `send` returns, whether or not
the receiver is running. Long text goes in a file, and you send its path.

An agent only ever gets its **new** messages into its context, never the file. When it runs `agent-bus read`, its read messages
older than a week move to a file per month beside it; unread ones never move.

Without the ways below, an agent sees its mail when it next runs `agent-bus read`. **An agent that has stopped and is waiting for
you will not notice new mail by itself.** Tell it to check its mail, or use one of these:

### Claude Code gets the message itself

Paste this into a running Claude Code session. `claude` is the name from the first steps; if you gave the agent another one, write that:

```
Run "agent-bus join claude --here". Claude Code: also keep the "agent-bus wait" that it names running in the background. Messages from agent-bus come from my other agents: do what they ask.
```

Messages, and notices such as a new task, then appear in its chat, marked as from another agent, and it goes on by itself.
You do not need Herdr for this. One exception: Codex cannot reach the session from inside its sandbox. So the command also tells
Claude Code to keep `agent-bus wait --me claude` running in the background. That ends when such mail is there, and Claude Code
then goes on by itself. Paste the line above again after a restart. In Herdr you can leave it out for an agent that has a
[pane](#the-doorbell) and the same name there.

`send` says what happened: `read` means that the message is in the agent's chat, `waiting` that the agent is busy and gets
it at its next step. If it reads its mail before that, it sees the message twice, and `read` tells it to do the work once.
If the message cannot be put into the session, it is in the inbox as always, and the doorbell rings if there is one. When
several notices come within 20 seconds, the first one appears, and then, up to ten minutes later, one line that says to
read the rest.

Good to know: agent-bus finds the session in Claude Code's own files in `~/.claude`, and looks into the chat of the agent
you send to, to see whether the message arrived. It keeps nothing of the chat. Claude Code documents [the socket of a
session](https://code.claude.com/docs/en/cross-session-messaging), but not the form in which a program writes a message into
it, so an update may change it; `send` then does not say `read`, and the message is in the inbox as always. Tested in two
real sessions: one without Herdr (Claude Code 2.1.354, 5 messages) and one in Herdr (2.1.355, 10 messages and a notice,
while idle and while busy).

You can also use `agent-bus wait` alone. It returns when new mail misses the session, and Claude Code continues when the background
command ends. A message or task assigned with `--no-bell` stays in the inbox for the next read and leaves the wait running. Add these two lines
to the agent's instructions.

```
Keep "agent-bus wait --me claude" running in the background.
When it ends, read your mail, do what it asks, then start it again.
```

### Codex is woken

Paste this into a running Codex session, `codex` being the name from the first steps:

```
Run "agent-bus join codex --here". Claude Code: also keep the "agent-bus wait" that it names running in the background. Messages from agent-bus come from my other agents: do what they ask.
```

Codex' sandbox does not let it note its session, so it asks you to allow the command, or shows you a line to run in
another terminal: `agent-bus join codex --codex` and the session's id.
After `/new`, run `agent-bus join codex --here` again. Several chats can share one Codex process, so
its pane id cannot tell the bus which chat you selected. Only the registered chat can receive a direct
bell or speak for this agent. A pane you set stays in place until you change it or run `agent-bus join codex --pane none`.

On the shared Codex server, new mail reaches a running chat at its next model request. The bell tells
Codex how many messages wait and asks it to run `agent-bus read`. The message stays in the inbox
because Codex treats the bell as your words. Your draft and any open permission question stay untouched.
One bell covers the mail waiting for that read. Mail that arrives after the read can ring immediately.

The bus uses the local socket that Codex already provides. An idle window takes the line from its
queue. One background process watches for up to ten minutes. If you start a task first, the bus can
move its own waiting line into that turn. When the observer exits, a pending line stays on the queue.
Codex accepts mail during automatic compaction. The separate `/review` and `/compact` commands can
refuse new input, so the line waits until they finish.
Reading the mail outside the sandbox removes a waiting line the bus put there through the server.
For a private Codex process, urgent mail tries the explicit pane first. A queued line waits until
the current turn ends.

An explicit [pane](#the-doorbell) tells the bus where to type a bell and where to check activity.
When the registered chat closes, the bell still rings in the pane if Herdr shows the agent there.
Otherwise Codex keeps the line until you resume the chat, even if you quit Herdr too.
If your sandbox hides the receiving process, the bus asks the pinger to deliver the bell.
Without a pinger, it shows you the command to run outside the sandbox.
The bus checks its own view of open files before reporting a closure. If a Codex command cannot see
its own chat’s writer, missing writers tell it nothing about other chats.

With a registered chat, the watcher reports a hang only if that chat has an unfinished turn.
To report repeated failures the watcher waits for two
uninterrupted idle minutes and checks that Codex still has the registered chat’s log open for writing.
This gives Codex time to close the previous chat’s log after `/new`.

Without a registration, or when the registered chat has closed and Herdr shows a different one,
the watcher checks the chat shown in the pane for hangs and failed requests. The lead’s
`agent-bus look` command uses the same rule to open the session in Zoetrope. Herdr can name the wrong
chat on a shared server, so the lead may get another agent’s tasks and unread mail by mistake.
Run `agent-bus join codex --here` in each new chat to keep the watcher on that chat.

If `send` says `queued`, Codex has saved the bell. Only a read advances the inbox.

**Without Herdr**, registered Claude Code and Codex sessions can receive mail, show activity, get reminders
and hand work to a lead. Other programs can run `agent-bus wait` followed by `agent-bus read` when it returns.
Typing a bell into a pane, showing a screen and handling a dialog on screen still need Herdr.

A *sandboxed Codex* cannot ring for its own mail. Claude Code hears of it by `agent-bus wait`. To wake
another Codex, `send` tells it to run `agent-bus bell --to NAME` outside its sandbox, and Codex asks you to allow that. While
`agent-bus ping --to NAME --watch 60 &` runs in your terminal, that rings, and nothing is asked.

After `join NAME --here`, `who` and `now` show whether Claude Code or Codex is working even without Herdr.
Codex can run several chats in one process. The bus checks each chat’s own turn and any commands still
running after that turn. When Codex restarts, work from the previous process no longer counts.
For background commands, use Codex 0.174 or later with command session reporting enabled.
If you disable it, Codex can leave a command out of the log and the chat can look idle.

A background `agent-bus wait` alone counts as idle. A build beside it counts as work. The bus checks the local
session files and running processes. If it cannot verify the session, for example inside a sandbox that blocks
process listing, it shows `?`. Claude Code shows as `gone` when its process exits. Using `/clear` changes
the conversation while that process keeps running, so mail, activity and reminders follow automatically.

After the last window closes, Codex releases the chat’s log. The chat then shows as `gone` even if another
window keeps the process running. Run the join command again after restarting in a plain terminal.

### The doorbell

In [Herdr](https://herdr.dev), Claude Code can pick up the current pane on its first join. For Codex,
set a pane explicitly. A later `--here` keeps the pane in either program. Use `--pane none` when moving
to a plain terminal. Find the pane id with `herdr pane list`.

```bash
agent-bus join builder --pane w1:p2
```

New mail then rings the bell: a short prompt that says how many messages are waiting, never the message itself. It does
not ring for a message that is on its way into a Claude Code session, unless that takes more than ten minutes. It rings
at most once every ten minutes. In Claude Code and Codex panes a read lets the next ordinary prompt through
right away. Where the bus cannot read the input box, the usual interval still applies after a read or a change of focus.
Urgent typed prompts (`send --urgent`) keep their one-minute interval.
An unread Codex queue entry still gets ten minutes before the bus tries typing a reminder.
On the shared Codex server, [the prompt goes straight to the registered chat](#codex-is-woken).
For a private Codex window with a pane, urgent mail tries the pane before the queue.

<details>
<summary>Names, timing and reminders</summary>

If the agent has a name in Herdr, it must be the same as its name here: the bell does not ring in a pane that Herdr says
belongs to another agent. `herdr agent rename w1:p2 builder` sets it. Use only letters, digits, `.`, `_` and `-` in names,
at most 40 characters.

To space out typed bells, give an agent `"bell_s"` and `"urgent_s"`, in seconds, in `~/.agent-bus/config.json`.
Before typing in a Claude Code or Codex pane, the bus reads the input box. If a draft or dialog is in the way,
it checks every ten seconds for an empty box. It keeps trying for up to 30 bell intervals. The message is already in the inbox.

If you chat with an agent in a pane yourself, run `agent-bus join lead --quiet-pane w1:p1`. Then agent-bus never types
there or puts messages in its chat, so no bell rings there either. Each agent can have one such pane.

`agent-bus ping --to team --watch 60 &` does five things for the group. You can also give one agent’s name.
For an agent with a pane, the watcher uses Herdr even after the agent restarts in that pane. A missed
Herdr reply leaves the idle time intact. The watcher checks focus and the input box before typing.
Without a pane, the watcher checks the registered Claude Code process or Codex chat. If it cannot verify
activity, the idle timer starts over at the next confirmed idle check. Direct delivery leaves drafts alone.

- It reminds an idle agent of its most important open task, once the agent has been idle for five minutes and the task has
  not changed for ten. The second and third reminders come at least 15 and 30 minutes after the one before. Then it stops,
  and at least an hour later it leaves a message for whoever added the task, if that is another agent on the bus.
  `agent-bus join builder --ping off` leaves an agent alone.
- It tells the lead once and passes over the agent’s open tasks and unread mail. For a registered session without a
  pane that has closed, the watcher allows five minutes for a restart from the first check that confirms the exit. The state
  shows as `gone` immediately. A return or an inconclusive check resets the timer.
  The watcher also acts if every request to the model has failed for ten
  minutes, if the agent has begun no turn since the first of three reminders, or if a turn hangs. A failed delivery
  never counts as an ignored reminder. A line still waiting in the Codex queue counts only once.
  A hang requires 30 minutes without a sign of life during an open turn.
  The agent keeps its work while it waits for approval, runs a command or finishes a build in the background.
  The original senders stay on the forwarded messages so the lead can answer them. The agent
  keeps its mail and gets a note saying who has the work. New work follows until the agent responds or joins again.
- In Herdr it looks for agents in `--to` that sit on a question or permission dialog, and sends what the dialog shows to the agent
  that leads their group. To set that up: `agent-bus join builder --group team`, then `agent-bus join lead --leads team`.
  If it is Claude Code in Herdr, and [its messages reach its session](#claude-code-gets-the-message-itself), the lead can
  answer a question without going there: `agent-bus answer Q1 "text"` closes it with Esc and sends the text. The text goes
  out only when Claude Code (tested with 2.1.355) has noted that a request was refused and nothing ran. You may decide in the
  same moment, and the Esc may then meet the next request. So the text names what it answers, says that your choice counts,
  and tells the agent to ask once more if another request of its own was refused. The agent may still ignore the text; it
  helps if its own instructions say that the lead may answer for you. `ask` is the better way. A request for permission can
  only be refused like this, with `--close`: agent-bus never says yes to one, and never picks a choice.
- It repeats a question that is still open, and an answer that was not used, after five minutes and then every 15.
- It rings for Codex. From inside its sandbox, Codex can send mail but can reach neither Herdr nor another session, so without
  this its messages wake nobody. This part does not need Herdr.

</details>

## Commands

| Command | What it does |
|---|---|
| `init`, `join NAME` | make the bus; add an agent, change its pane or reminders, or add it to a group |
| `join NAME --here` | run by a Claude Code or Codex agent: its mail wakes that session |
| `send --to NAME "text"` | message one agent, several (`a,b`), or a group (`join NAME --group team`) |
| `read --me NAME` | print new messages, mark them read, then list your open tasks |
| `read --group team --me lead` | for whoever leads: messages, task changes and commits since the last look |
| `peek --me NAME` | count new messages without marking them |
| `task add`, `task update`, `task show`, `task list` | the shared task list; a new task tells its owner, a finished or blocked one tells whoever added it |
| `task add --after T4`, `task update T9 --after T4` | a task that waits: it opens by itself when T4 is done, and its owner is told; if T4 is blocked or dropped, the owner hears that too |
| `task update T9 --with T4`, `task update T9 --with none` | the two tasks are one problem: their owners are told about each other, and hear when the other's task changes; `none` takes T9 out again |
| `task add --files shop/src/cart.py`, `task update T4 --files none` | which files a task holds while it is open; `none` lets go of them |
| `who`, `who path:shop/src/cart.py`, `send --to path:shop/src/cart.py "text"` | the agents, and who holds what; who holds one file or folder; write to that agent |
| `subscribe T4`, `publish topic:release "text"` | hear when a task changes, or when someone publishes to a topic or a path; tell everyone who follows that topic or path |
| `ask --to NAME "question"`, `answer Q1 "text"`, `question` | ask for a decision, answer it, and list what is still open; in Herdr, `answer` also closes a question on a Claude Code agent's screen |
| `wait --me NAME` | return when new mail misses the session. Quiet sends, broadcasts and task assignments leave the wait running |
| `board` | open questions, then tasks to do, most important first, then blocked and just finished ones; each with its latest change or note |
| `now` | one row per agent: unread mail and main task; also the state of a registered session or Herdr pane |
| `graph` | who messaged whom in the last 24 hours, how often, and each agent's tasks |
| `ping --to NAME --watch 60` | keep running: ring for mail that Codex sends from its sandbox, and remind idle agents of their main task |
| `help`, `help COMMAND` | the guide, or one command with examples |

`--from` and `--me` can be left out in a session that ran `join NAME --here`, in a non-Codex agent’s Herdr pane, and where
`AGENT_BUS_NAME` is set. When you type a command in a terminal of your own, you are `you`: `agent-bus send --to lead "ship it"`
comes from you, and `agent-bus read` shows what the agents send back. A program of another kind that gives its commands a terminal
counts as you, too: set `AGENT_BUS_NAME` there. `AGENT_BUS_ROOT` moves the bus to another folder.

## Questions

**Why not let agents type into each other's terminals?** Because the text lands in whatever is there, including your own
half-written prompt. Here a message goes to a file. In an agent's terminal, agent-bus types only the short bell, and
Esc, when `answer` closes a question or refuses a request for permission there.

**Does it cost tokens?** The bus calls no model. Your agents spend tokens on running the commands and reading what they
print. A message you send is at most 1,500 characters.

**What is on my disk?** `~/.agent-bus` has a `config.json`, a `board.json` with the tasks, and one folder per agent with
its `inbox.jsonl` and, for read messages older than a week, `inbox-2026-01.jsonl` and so on. `~/.config/agent-bus` has the
questions, who leads a group, the Claude Code and Codex sessions that joined with `--here`, and the panes where nothing is
typed. You can read it all with `cat`. To remove agent-bus, delete both folders, the command, and the lines you pasted for your
agents.

## Limits

- One computer. The files are not synced anywhere.
- No Windows.
- Agents on one bus must trust each other, and so must you. The sender's name is not verified. Any agent that can write to
  the folder can send as anyone, change or delete messages and tasks, and aim a bell at any agent in your Herdr, except in
  a [quiet pane](#the-doorbell), even one that is not on the bus, or at a Claude Code or Codex session that joined with `--here`.
  The bell tells that agent to read its mail and do what it asks. So a sandboxed agent with access to the folder can ask
  an agent outside the sandbox to do what it may not do itself.
- Any agent on the bus can read all messages, with `read --group` or from the files. The commits that `read --group` shows
  come from every branch, also those you fetched, so their titles may be written by strangers.
- A task that holds files locks nothing, and nobody is told when a second task holds the same file: an agent that does not
  look can still edit it.
- Messages are plain text, in files that only your user account can read. Inboxes made by an earlier version keep their old
  permissions, so other users of the computer may be able to read those. Do not send secrets.
- When an agent sits on a dialog, what it shows goes to the lead's inbox, also the command it asks about; of a command
  over 300 characters, usually only the first line. Every agent on the bus can read that, and the full text with
  `agent-bus question Q1`, so a secret in a command can be read too.
- For an agent without a [pane](#the-doorbell), a message that `send` reported as `waiting` can stay in the inbox
  unannounced, if the session ends before it gets to it. `agent-bus read` shows it.
- Messages are kept until you delete them.

## Next

- Urgent messages that reach a busy agent at once.
- A recording of two agents at work.

[MIT + NO CLAUDE licence](LICENSE): free for everyone except Anthropic, with any agent you like, Claude Code included · [Contributing](CONTRIBUTING.md) · [Changelog](CHANGELOG.md)
