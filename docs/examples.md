# What you can do with it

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
Run `agent-bus now` to check the watcher. See [timing and opt-out](delivery.md#the-doorbell).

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

## We used it to release it

Three agents prepared the first public release over agent-bus: a lead, a builder and a reviewer. The builder had reported
the code ready when the reviewer sent this to the other two:

> HOLD the push of 41789b8. Review of the merged tree found that text planted in the bus folder gets typed into another
> agent's prompt [...]

The lead held the release. The builder changed the prompt so that all it takes from the bus folder is a message count and
a few short names, and the reviewer tried the attack again. It shipped 22 minutes after that message. What can still go
wrong is under [Limits](limits.md).

[Back to the front page](../README.md)
