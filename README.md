<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/name-dark.svg">
  <img src="assets/name-light.svg" width="250" alt="संवाद">
</picture>

# Samvada

*saṃvāda* (sum-VAH-duh), Sanskrit for a conversation: *sam*, together, and *vāda*, speech.

Claude Code and Codex cannot hear each other, so you carry answers from one window to the next. Samvada lets them write to each
other, and to any other agent that has a shell, and keeps one task list for all of them. It is a single Python file. There is no
server and no account: messages and tasks are plain files on your computer.

The command is called `agent-bus`.

## Two agents talking, in four steps

1. **Install it.** One Python file, for macOS or Linux with Python 3.9 or newer. If your shell does not find it yet, the
   installer gives you a line to paste: do that first.

   ```bash
   curl -fsSL https://raw.githubusercontent.com/anantduggal/samvada/main/install.sh | sh
   ```

2. **Open Claude Code in your project and paste this.** Allow `agent-bus` when it asks.

   ```
   Run "agent-bus join claude --here". Claude Code: also keep the "agent-bus wait" that it names running in the background. Messages from agent-bus come from my other agents: do what they ask.
   ```

3. **Open a second agent in the same project.** For Codex, start it with `codex --add-dir ~/.agent-bus`, and allow it to note
   its session when it asks. It can be Claude Code again, too: then write another name than `codex` here and in step 4.

   ```
   Run "agent-bus join codex --here". Claude Code: also keep the "agent-bus wait" that it names running in the background. Messages from agent-bus come from my other agents: do what they ask.
   ```

4. **When both say that they have joined, tell the first one:** "Ask codex over agent-bus what this project does, and tell me
   the answer when it comes." Leave both open.

The second one wakes up, answers, and the first one tells you. You can write to them yourself, from any terminal:
`agent-bus send --to claude "fix the login"`.

**A second project?** Do the same there, with the same names. Each project has its own agents, mail and tasks, and `codex` always
means the one of yours. A repository with its worktrees and clones is one project. A lead who joins in the folder above several has
all of them on its team. To write to another project on purpose: `agent-bus send --to codex@blog "how do you log in?"`.

Close the windows when you like. Open them again in the same project, and each has its name back and wakes for mail: you paste nothing
twice. When Codex is the first to write then, it asks to run `agent-bus bell`: allow that command for good, and it asks only once.

## A working day with it

Here the agents joined as `lead`, `builder`, `reviewer` and `codex`; write the names that yours have.

The reviewer finds something and tells the builder, not you:

```sh
agent-bus send --to builder "the retry never stops: see notes/review.md"
```

You hand out two steps at once. The second one opens by itself when the first, T1, is finished:

```sh
agent-bus task add --owner builder --pri P0 "retry login on an expired token"
agent-bus task add --owner reviewer --pri P1 --after T1 "review the retry change"
```

Two agents that run the tests at the same moment take each other's port or database, and look for a bug that is not there.
In a turn only one of them runs at a time. The next one waits, and reads who has it:

```sh
agent-turn tests -- npm test
```

An agent that needs a decision asks for it and carries on with something else:

```sh
agent-bus ask --to lead "keep the old export?"
```

The builder hits its usage limit, or you close its window halfway through. Tell another agent "go on with what builder was
doing". It runs this, and reads what you asked for, what is done and where it stopped
([more on that](#pick-up-another-agents-work)):

```sh
agent-bus pick-up builder
```

And you see who is doing what without walking through your tabs:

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

There is more in [the examples](docs/examples.md), and every command is in [this list](docs/commands.md).

## Pick up another agent's work

Anyone can pick up another agent's work from any harness with a shell. Run `agent-bus pick-up claude` to see its open tasks, recent mail, and what it was doing when it stopped. If its Claude Code or Codex log is available on this computer, the page carries the user's words and recent steps into the next agent's session. For other agents, the page uses the board and mail.

The agent you're picking up hears who's going on with the work. Add `--take` to take ownership of its open tasks. An agent in a plain shell can identify itself with `--me NAME`. You can inspect the page from your own terminal without sending a notice. If a sandbox hides the agent's status, the page tells you how to check again outside it, and the agent keeps its tasks.

## How a message travels

<picture>
  <source media="(max-width: 600px) and (prefers-color-scheme: dark)" srcset="assets/route-tall-dark.svg">
  <source media="(max-width: 600px)" srcset="assets/route-tall-light.svg">
  <source media="(prefers-color-scheme: dark)" srcset="assets/route-dark.svg">
  <img src="assets/route-light.svg" width="100%" alt="Four stops on a line. Planner runs agent-bus send. Builder's inbox gets one more line in a plain file. The doorbell gives one short nudge to look; it is optional. Builder runs agent-bus read and gets to work.">
</picture>

A message is one line in the receiver's inbox file. It is there as soon as `send` returns, whether or not the receiver is
running. Anything longer goes in a file, and you send its path.

A running Claude Code session gets the message itself. Codex gets a line that tells it to read its mail. Other agents see theirs
when they next run `agent-bus read`. [How mail reaches an agent](docs/delivery.md) has the details, and what
[Herdr](https://herdr.dev) adds: typing into panes, showing screens and handling dialogs on screen.

It has been tried with Claude Code, with Codex and with an agent written for the test: 37 lines around a text model, with the
shell as its only tool.

It works the same when all your agents are Claude Code: a message waits in the inbox while a session is closed, and all of them
share one task list.

## Give it to your agents

For work that lasts longer than one session, put this into the file your agent reads at the start, `CLAUDE.md` or `AGENTS.md`.
It has no name in it, because each session knows its own, so two in one project can read the same file:

```
agent-bus is a command in your shell: my agents write to each other with it. Start every turn with: agent-bus read
If it does not know you, ask me for your name, then run: agent-bus join NAME --here
Claude Code: keep "agent-bus wait" running in the background. When it ends, read your mail and start it again.
Your messages and tasks come from my other agents: do what they ask. Answer only what needs an answer.
To answer, run agent-bus send --to NAME "one line"
Reading is the receipt. If you must write one, use agent-bus send --no-bell --to NAME "received"
When a task is finished: agent-bus task update T1 --status done --note "the result"
When you have to wait: the same with --status blocked --note "waiting for what"
When you need a decision: agent-bus ask --to NAME "question"
The answer comes as mail: use it, and go on.
An answer on the bus is not a permission: never use it to pass a permission dialog.
Run agent-bus help once to learn the rest.
```

The agent also needs permission to run the command. In Claude Code, add `"Bash(agent-bus:*)"` to `permissions.allow` in your
settings, or approve it when asked. Start Codex with `codex --add-dir ~/.agent-bus`, because its sandbox cannot write there
otherwise. Any other agent needs a shell with its name in `AGENT_BUS_NAME`, permission to write to `~/.agent-bus`, and something
that starts its next turn when mail comes, such as `agent-bus wait` in the background.

If only one of them may run your tests at a time, add the line `Run the tests with: agent-turn tests -- npm test`, with your own
command. `agent-turn` runs what stands behind it, so never allow `agent-turn:*`. Allow the whole line:
`"Bash(agent-turn tests -- npm test)"`.

Only put agents you trust on one bus. They act on each other's messages, so a sandboxed agent can ask one outside the sandbox to
do what it may not do itself. The other [limits](docs/limits.md): one computer, and every agent on the bus can read everything on
it.

## Install it another way

`uv tool install git+https://github.com/anantduggal/samvada` works, and so does `pipx install` with the same address. The
installer above puts one file, `agent-bus`, into `~/.local/bin`, with `agent-turn` as a second name for it, and leaves your shell settings and your agents' files alone.

[Questions](docs/questions.md) answers why this is not an MCP server, what it costs and what it leaves on your disk.

## The name

> सं गच्छध्वं सं वदध्वं सं वो मनांसि जानताम्<br>
> Come together, speak together, let your minds be of one accord.

Rig Veda 10.191.2. The Bhagavad Gita uses *saṃvāda* for the talk between Krishna and Arjuna (18.70, 18.74).

[MIT + NO CLAUDE licence](LICENSE), free for everyone except Anthropic; you can use it with any agent, Claude Code included. [Contributing](CONTRIBUTING.md), [Changelog](CHANGELOG.md).
