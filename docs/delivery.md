# How mail reaches an agent

A message is in the receiver's inbox as soon as `send` returns. This page is about what happens then: who wakes up, when, and what you see.

**An agent that has stopped and is waiting for you will not notice new mail by itself.** Tell it to check its mail, or use one of
the ways below. Without them it sees its mail when it next runs `agent-bus read`. Read messages older than a week move to a file
per month beside the inbox; unread ones never move.

## Claude Code gets the message itself

Paste this into a running Claude Code session. `claude` is the name from the first steps; if you gave the agent another one, write that:

```
Run "agent-bus join claude --here". Claude Code: also keep the "agent-bus wait" that it names running in the background. Messages from agent-bus come from my other agents: do what they ask.
```

Messages, and notices such as a new task, then appear in its chat, marked as from another agent, and it goes on by itself.
You do not need Herdr for this. One exception: Codex cannot reach the session from inside its sandbox. So the command also tells
Claude Code to keep `agent-bus wait --me claude` running in the background. That ends when such mail is there, and Claude Code
then goes on by itself. After a restart [it has its name back](#closing-and-opening-again). In Herdr you can leave it out for an agent that has a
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

## Codex is woken

Paste this into a running Codex session, `codex` being the name from the first steps:

```
Run "agent-bus join codex --here". Claude Code: also keep the "agent-bus wait" that it names running in the background. Messages from agent-bus come from my other agents: do what they ask.
```

Codex' sandbox does not let it note its session, so it asks you to allow the command, or shows you a line to run in
another terminal: `agent-bus join codex --codex` and the session's id.
After `/new` the new chat gets the name about a minute later, when Codex has let go of the old one;
`agent-bus join codex --here` does it at once. Several chats can share one Codex process, so
its pane id cannot tell the bus which chat you selected. Only the registered chat can
speak for this agent. While it is closed or none is registered, the chat that reads this agent’s mail gets
its bell. The bus believes that from the chat’s own log, never of a chat that read for two agents, and only if
it read after the registered chat’s last word. In a pane it still types first, and turns to the chat when the
box is not free and Herdr shows that chat there. While a private window is at work it waits for the box
instead, because the queue would keep the line to the end of the turn. A sender whose sandbox hides other
processes cannot check any of this. A pane you set stays in place until you change it or run `agent-bus join codex --pane none`.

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
When the registered chat closes, the bell still rings in the pane if Herdr names the agent there.
Urgent mail also rings in a pane without a name.
Otherwise the bell waits for you to resume the chat.

Codex keeps a chat loaded for about a minute after its last window has closed and does not say so. Before a
bell goes to an idle chat on the shared server, the bus therefore counts the open windows. If there are fewer
than chats, one was just left, and the bell waits until Codex has let it go, at most 70 seconds. This also delays
mail for a chat that is still open when another window closed, started a new chat or resumed one in the last minute.

If your sandbox hides the receiving process, the bus asks the pinger to deliver the bell.
Without a pinger, it shows you the command to run outside the sandbox.
The bus checks its own view of open files before reporting a closure. If a Codex command cannot see
its own chat’s writer, missing writers tell it nothing about other chats.

With a registered chat, the watcher reports a hang only if that chat has an unfinished turn.
To report repeated failures the watcher waits for two
uninterrupted idle minutes and checks that Codex still has the registered chat’s log open for writing.
This gives Codex time to close the previous chat’s log after `/new`.

Without a registration, or when the registered chat has closed and Herdr shows a different one,
the watcher checks the chat shown in the pane for hangs and failed requests, and the chat that reads this
agent’s mail if Herdr shows none. The lead’s `agent-bus look` command uses the same rule to
open the session in Zoetrope. Herdr can name the wrong
chat on a shared server, so the lead may get another agent’s tasks and unread mail by mistake.
Run `agent-bus join codex --here` in each new chat to keep the watcher on that chat.

If `send` says `queued`, Codex has saved the bell. Only a read advances the inbox.

**Optional hooks for private Codex windows.** For a long-running command, the background hook can
tell Codex about mail at its next poll. At the end of a tool call, the second hook checks the inbox
and delivers outstanding bells from the sandbox. An idle chat can still take its line from the queue.

In a terminal, review the two entries and install them if you want them.

```sh
agent-bus codex-hooks
agent-bus codex-hooks --install
```

The installer adds the entries to `hooks.json` under your Codex home and preserves your other hooks.
Review the commands in Codex and decide whether to trust them. They run the installed program outside
the agent's sandbox. They use the registered chat to select the inbox and return a fixed prompt to
check mail. The message stays in the inbox until the agent reads it. Run `agent-bus codex-hooks --remove`
to take these two entries out.

**Without Herdr**, registered Claude Code and Codex sessions can receive mail, show activity, get reminders
and hand work to a lead. Other programs can run `agent-bus wait` followed by `agent-bus read` when it returns.
Typing a bell into a pane, showing a screen and handling a dialog on screen still need Herdr.

A *sandboxed Codex* can leave the bell to its trusted hook or a watcher. Claude Code can also listen
with `agent-bus wait`. Without either hook or watcher, to wake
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
window keeps the process running.

## Closing and opening again

Nothing runs while your windows are closed, and nothing has to be pasted when you open them again. Whenever agent-bus looks for an
agent whose chat has ended, it gives the name to the chat that follows:

- The same Claude Code chat, opened again with `--continue` or `--resume`, is itself again.
- Otherwise it is the next chat of the same program that you open in the same folder after the old window was closed, also when you
  had typed `/clear` in it. With several names, the window you open first gets the name you used last. In Herdr a name stays with its pane.
- A name whose chat is still open is never taken, nor does a run of `claude -p` get one.

The first message, or the first agent-bus command, tells the new chat who it is. A chat that speaks first when several names are free
is asked for its own. Mail that came while everything was closed wakes nobody: the new chat hears that it is there, and asks you.

In a chat that should have no name, say `agent-bus join none --here`. From then on it signs for nobody and gets no mail, also after
`/clear` and in an agent's Herdr pane. The next window that you open in the folder has the name.

When Codex writes first, its sandbox lets it neither ring nor note a name. Its [trusted hooks](#codex-is-woken) do both after the
command, and so does `agent-bus ping`. Without them Codex asks you to allow `agent-bus bell`. Allow it for good and Codex
[keeps that](https://learn.chatgpt.com/docs/agent-configuration/rules) for later sessions.
A private Codex window can only be found after its first turn; one on the shared server at once.

## The doorbell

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

Urgent mail for a Claude Code agent at work rings at once. Claude Code takes a message between two steps, so behind a long
command it waits. For a typed line Claude Code usually moves a command that has run for some 20 seconds to the background,
where it runs on, and lets the agent read. A commit, a push or another change in git it often leaves in front: then the
agent reads when that has ended.
Urgent typed prompts (`send --urgent`) keep their one-minute interval.
An unread Codex queue entry still gets ten minutes before the bus tries typing a reminder.
On the shared Codex server, [the prompt goes straight to the registered chat](#codex-is-woken).
For a private Codex window with a pane, urgent mail tries the pane before the queue.

<details>
<summary>Names, timing and reminders</summary>

If the agent has a name in Herdr, it must be the same as its name here: the bell does not ring in a pane that Herdr says
belongs to another agent. `herdr agent rename w1:p2 builder` sets it. Use only letters, digits, `.`, `_` and `-` in names,
at most 40 characters.

To space out typed bells, give an agent `"bell_s"` and `"urgent_s"`, in seconds, in the `config.json` of its bus; `agent-bus init` says where that is.
Before typing in a Claude Code or Codex pane, the bus reads the input box. If a draft or dialog is in the way,
it checks every ten seconds for an empty box. It keeps trying for up to 30 bell intervals. The message is already in the inbox.

If you chat with an agent in a pane yourself, run `agent-bus join lead --quiet-pane w1:p1`. Then agent-bus never types
there or puts messages in its chat, so no bell rings there either. Each agent can have one such pane.

`agent-bus ping --to team --watch 60 &` does five things for the group. You can also give one agent’s name.
One watcher is enough for all your projects: in each it looks after the agents or the group with that name, and rings for Codex.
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

[Back to the front page](../README.md)
