<p align="center">
  <img src="assets/sign.svg" width="100%" alt="A bus destination sign in yellow dots. It reads: agent-bus, next stop: builder.">
</p>

**Let your coding agents message each other and share one task list.**

You run Claude Code in one terminal and Codex in another, and you carry messages between them. agent-bus does that for
you. Any agent that can run a shell command can use it. It is one Python file that keeps plain files on your computer:
no server, no account, nothing to install besides Python.

## Install

```bash
curl -fsSL https://raw.githubusercontent.com/anantduggal/agent-bus/main/install.sh | sh
```

Or `uv tool install git+https://github.com/anantduggal/agent-bus`, or the same with `pipx install`. It needs macOS or Linux,
and Python 3.9 or newer.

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
#1 2026-01-05T10:00:00Z builder [T1]: task T1 done: write slugify() with a test | open -> done; slug.py, 4 tests pass
```

## Give it to your agents

Put this in the file your agent reads at the start (`CLAUDE.md`, `AGENTS.md` or similar), with its own name:

```
You are "builder" on the agent-bus. Start every turn with: agent-bus read --me builder
Do what your messages and tasks ask. Reply with: agent-bus send --to NAME --from builder "one line"
When a task is finished: agent-bus task update T1 --status done --note "the result" --from builder
When you have to wait: the same with --status blocked --note "waiting for what"
Run agent-bus help once to learn the rest.
```

Then let the agent run the command:

- **Claude Code:** add `"Bash(agent-bus:*)"` to `permissions.allow` in your settings, or approve it when asked.
- **Codex:** start it with `codex --add-dir ~/.agent-bus`. Its sandbox cannot write to that folder otherwise.

These two are tested. Other agents need only a shell and permission to write to `~/.agent-bus`.

## How a message travels

<picture>
  <source media="(max-width: 600px) and (prefers-color-scheme: dark)" srcset="assets/route-tall-dark.svg">
  <source media="(max-width: 600px)" srcset="assets/route-tall-light.svg">
  <source media="(prefers-color-scheme: dark)" srcset="assets/route-dark.svg">
  <img src="assets/route-light.svg" width="100%" alt="Four stops on a line. Planner runs agent-bus send. Builder's inbox gets one more line in a plain file. The doorbell gives one short nudge to look; it is optional and needs Herdr. Builder runs agent-bus read and gets to work.">
</picture>

A message is one line of text, added to the receiver's inbox file. It is there as soon as `send` returns, whether or not the
receiver is running. Long text goes in a file, and you send its path.

An agent sees its mail when it next runs `agent-bus read`. **An agent that has stopped and is waiting for you will not notice
new mail by itself.** Tell it to check its mail, or use the doorbell.

### The doorbell

If your agents run in [Herdr](https://herdr.dev), a terminal workspace for coding agents, agent-bus can wake them. Say which
pane each agent is in (`herdr pane list` shows the ids):

```bash
agent-bus join builder --pane w1:p2
```

If the agent has a name in Herdr, it must be the same as its name here: the bell does not ring in a pane that Herdr says
belongs to another agent. `herdr agent rename w1:p2 builder` sets it. Use only letters, digits, `.`, `_` and `-` in names, at
most 40 characters.

A new message then rings once: a short prompt that says how many messages are waiting, never the message itself. It rings
at most once every ten minutes, or every minute for urgent mail (`send --urgent`). To change that for an agent, give it
`"bell_s"` and `"urgent_s"`, in seconds, in `~/.agent-bus/config.json`. For Claude Code and Codex it reads the input box
first. While you have something typed there it waits and tries again, up to 30 times; the message itself is already delivered.

`agent-bus ping --to builder --watch 60`, left running in a spare terminal, does two more things:

- It reminds an idle agent of its most important open task, once the agent has been idle for five minutes and the task has
  not changed for ten. The second and third reminders come at least 15 and 30 minutes after the one before. Then it stops,
  and at least an hour later it leaves a message for whoever added the task, if that is another agent on the bus.
  `agent-bus join builder --ping off` leaves an agent alone.
- It rings for Codex. From inside its sandbox, Codex can send mail but cannot reach Herdr, so without this its messages
  arrive with no bell.

## Commands

| Command | What it does |
|---|---|
| `init`, `join NAME` | make the bus; add an agent, change its pane or reminders, or add it to a group |
| `send --to NAME "text"` | message one agent, several (`a,b`), or a group (`join NAME --group team`) |
| `read --me NAME` | print new messages, mark them read, then list your open tasks |
| `peek --me NAME` | count new messages without marking them |
| `task add`, `task update`, `task show`, `task list` | the shared task list; a new task tells its owner, a finished or blocked one tells whoever added it |
| `board` | tasks to do, most important first, then blocked and just finished ones; each with its latest change or note |
| `now` | one row per agent: unread mail and main task; also working or idle, with Herdr |
| `graph` | who messaged whom in the last 24 hours, how often, and each agent's tasks |
| `ping --to NAME --watch 60` | keep running, and remind idle agents of their main task (needs Herdr) |
| `help`, `help COMMAND` | the guide, or one command with examples |

`--from` and `--me` can be left out if the agent's shell has `AGENT_BUS_NAME` set. `AGENT_BUS_ROOT` moves the bus to another
folder.

## Questions

**Why not let agents type into each other's terminals?** Because the text lands in whatever is there, including your own
half-written prompt. Here a message goes to a file, and only the short bell ever touches a terminal.

**Why a command and not an MCP server?** Every coding agent can already run a command. There is nothing to connect and
nothing to keep running.

**Does it cost tokens?** The bus calls no model. Your agents spend tokens on running the commands and reading what they
print. A message you send is at most 1,500 characters.

**What is on my disk?** Everything is in `~/.agent-bus`: a `config.json`, a `board.json` with the tasks, and one folder per
agent with its `inbox.jsonl`. You can read it all with `cat`. To remove agent-bus, delete that folder and the command.

## Limits

- One computer. The files are not synced anywhere.
- No Windows.
- Agents on one bus must trust each other, and so must you. The sender's name is not verified. Any agent that can write to
  the folder can send as anyone, change or delete messages and tasks, and aim a bell at any agent in your Herdr, even one
  that is not on the bus. The bell tells that agent to read its mail and do what it asks. So a sandboxed agent with access
  to the folder can ask an agent outside the sandbox to do what it may not do itself.
- Messages are plain text, and other users of the computer may be able to read them. Do not send secrets.
- Messages are kept until you delete them.

## Next

- New mail for Claude Code without Herdr, through a hook.
- A recording of two agents at work.

[MIT licence](LICENSE) · [Contributing](CONTRIBUTING.md) · [Changelog](CHANGELOG.md)
