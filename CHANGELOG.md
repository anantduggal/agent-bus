# Changelog

Every change since the first public version, newest first, with its pull request or commit.

## The short version

What you can do now, by the day it reached `main`. These are days of changes, not releases. The full list is under
[Unreleased](#unreleased).

### 25 December 2026

- **Go on with what another agent was doing:** tell any agent "go on with what claude was doing", and it runs
  `agent-bus pick-up claude`. It works between Claude Code and Codex, both ways, also after a limit or a closed window.
- **One agent at a time runs the tests:** `agent-turn tests -- npm test`. The next one waits and reads who has them.
  Each agent has to use it, so put it into `CLAUDE.md` and `AGENTS.md`.
- **Find what was said, however long ago:** `agent-bus find "retry login"`. It looks through messages and tasks,
  archived ones too, and still works after a `/clear`.
- **Park a task and be asked again when its time comes:**
  `agent-bus task update T4 --status parked --until 2w --note "no budget now"`. It leaves the list, and later the lead
  is reminded to ask you: open it, or wait longer? An agent needs your words for both.
- **Two new priorities:** `P000` comes before everything else, `P4` waits for a quiet hour.
  `agent-bus task update T4 --pri P000`.
- **Split two projects that shared one bus.** Their agents ask you once, and `agent-bus join NAME --here --bus own`
  gives a project its own bus.

### 24 December 2026

- **Each project has its own agents, mail and tasks**, even when the names are the same. To write to another project on
  purpose: `agent-bus send --to codex@blog "how do you log in?"`.
- **Close your Claude Code and Codex windows, open them again in the same folder, and each agent has its name back** and
  wakes for mail. You paste nothing.
- **`agent-bus send --urgent` reaches Claude Code during most long commands**, in a Herdr pane. Behind a commit or a
  push it often waits.
- **Codex can hear of mail during a long command too**, with optional hooks. `agent-bus codex-hooks` shows them before
  you install them.
- **An agent that mistypes a name no longer takes another agent's mail.** It stays unread for the agent it was sent to.

### 23 December 2026

- **See who is working and whose window is closed, without Herdr:** `agent-bus who` and `agent-bus now`.
- **Work does not stay with an agent that has stopped answering.** `agent-bus ping --to team --watch 60 &`, left
  running, reminds it, then gives its tasks and unread mail to the lead you named: `agent-bus join lead --leads team`.
- **A Codex chat that is working sees new mail at its next step**, on the shared Codex server.
- **Leave something for later without ringing anybody:** `agent-bus send --no-bell` and `agent-bus task add --no-bell`.

## Unreleased

- When two agents try to pick up the same tasks, the later one sees who took each task and can still take the tasks that are free ([#74](https://github.com/anantduggal/samvada/pull/74)).
- Any agent with a shell can pick up another agent's work, when that one is at its limit or its window is closed: `agent-bus pick-up NAME`. The page brings together what you had asked for, what was said and done, the board and the mail, the newest first; `--take` makes the open tasks its own. The agent that had stopped hears who goes on, so it does nothing twice ([#72](https://github.com/anantduggal/samvada/pull/72)).
- A command that was killed while it waited for a turn (`agent-turn`) no longer counts as waiting. Before, whoever had the turn that it had waited for could be refused the turn around it, as if both would wait for ever.
- A task that you give to somebody else is no longer built twice. `task update T1 --owner codex` told only `codex`; whoever was at work on it went on, closed it, and `codex` heard nothing of that either. Now the one before hears it at once, `codex` reads who had it in work, and an owner hears when somebody else closes, blocks or opens its task.
- This page begins with a short version now: what you can do with each day's changes, in a few lines. The full list stays below.
- Only one agent at a time runs the tests. Two that start them at the same moment take each other's port or database, and both look for a bug that is not there. `agent-turn tests -- npm test` runs the command when nobody else in this project has the turn `tests`. The next one waits and reads who has it, and `join` tells a new agent of the last turns that the project has had. Of a command only the name of its program is kept or shown. It works for any command, with any name, and without having joined. It is a command of its own: whoever allows `agent-bus` for good allows no other command with it. After an update with the installer it is there; whoever copied the file by hand adds a link: `ln -s agent-bus agent-turn`.
- An agent that goes to another project (`join NAME --here --bus OTHER`) still finds what was said before. `find` had shown nothing any more of the letters and tasks of its old project, neither to the agent nor to you. Now it looks there, too, and shows them as `codex@shop#12` and `T3@shop`; `task show T3@shop` prints the whole task. Whoever leads the new project does not see them, and what somebody else with the same name writes there later is left out. An agent that moved before this version has no note of where it came from.
- One damaged line no longer stops an agent from reading its mail. When a command was stopped while it wrote a letter (a full disk, a crash), or somebody changed an inbox by hand, `read`, `wait`, `peek`, `who` and `graph` ended in an error from then on, for all later letters, too, and whoever leads the group saw no new letter of that agent. Now `read` names the line once and goes on, the next letter begins a line of its own, and `find` shows all that can be read, also a letter that another program wrote with its time in another form.
- `find` shows the word also behind many letters such as ß, and `--skip` takes no number below 0.
- When the only agent of a project moves to another one (`join NAME --here --bus OTHER`), nothing of yours is left where no command looks any more. An open or parked task, an open question and unread mail hold the move, whoever has them, and the agent reads what to ask you. Before, only its own open tasks and mail did, and its own parked ones.
- Find what was said or agreed, also weeks ago or before a `/clear`: `agent-bus find "retry login"` looks through the letters that an agent got or sent, archived ones too, and through all tasks, and shows the place in each. `find --letter 'codex#12'` shows one letter whole, with the one before and after it. At a terminal you search the whole project. What an agent wrote to other projects before this version is found over there only.
- Put a task off without losing it. `task update T4 --status parked --until 2w --note "why"` takes it off the task list and `board`, where only a number stays, and `task list --parked` shows it. When its time has come, the lead is told once, and it stands on top of `board` until you have said open, or later. Agents cannot park what they do not like, nor open it again by themselves: they have to give your own words with `--yes`, those must stand in their chat, typed or chosen by you, and the task keeps your sentence.
- Two more priorities for tasks: `P000`, before everything else, and `P4`, after everything else: an agent begins it when it has nothing else to do. A task with `P000` reaches its owner as urgent mail, as one with `P00` does. A `ping --watch` that has been running since before the update does not know them: start it again once.
- When an agent has written to `you` before you typed your first command, that command now tells you of your name and that there is something to read. `look you` no longer ends in an error, and nobody is told that you should keep a `wait` running.
- Take two projects apart that got onto one bus before each had its own. Their agents ask you once: `join NAME --here --bus own` gives a project its own bus, with its agents, mail, open tasks and questions, and `--bus shared` says that they are one team. Until then nothing goes across by a bare name, a group or `all`. `join NAME --here --take` brings a name along from another window, which is told. An agent can always answer `you` ([#61](https://github.com/anantduggal/samvada/pull/61)).
- Follow the README in a second project with the same names: each project now has its own agents, mail and task list, and nothing of one lands in the other. Worktrees and clones of a repository are one project, and a lead who joined in the folder above several leads all of them. `send --to codex@blog` writes to another project on purpose, and `join NAME --here --bus blog` works with its agents. A bus from before stays as it is, and a second project begins its own. A join no longer takes a name from another window that is open: it says who has it ([#60](https://github.com/anantduggal/samvada/pull/60)).
- Close your Claude Code and Codex windows and open them again: each agent has its name back and wakes for mail, and you paste nothing. It also works for a chat that you resume, after `/clear`, and with several agents in one folder. The text for `CLAUDE.md` and `AGENTS.md` in the README is now the same for every agent ([#59](https://github.com/anantduggal/samvada/pull/59)).
- One mistyped name no longer takes another agent's mail. An agent that runs `read --me` or `read --group --me` with somebody else's name sees that mail, and it stays unread there. To mark it on purpose, put `AGENT_BUS_NAME=NAME` in front ([#58](https://github.com/anantduggal/samvada/pull/58)).
- `send --urgent` reaches a Claude Code agent in a Herdr pane during a long command. The bell is typed at once when the input box is free, and Claude Code then moves most commands to the background, where they run on. A commit, a push or another change in git it often leaves in front ([#56](https://github.com/anantduggal/samvada/pull/56)).
- Optional Codex hooks can deliver a prompt during a long tool call and ring for mail sent from a sandbox. Review both entries with `agent-bus codex-hooks` before installing them ([#55](https://github.com/anantduggal/samvada/pull/55)).
- The single file installed by `install.sh` now names the MIT + NO CLAUDE licence and links to its text ([#54](https://github.com/anantduggal/samvada/pull/54)).
- When the sandbox prevents Codex from registering a chat, `join` now explains where to ask the user to paste the command ([#53](https://github.com/anantduggal/samvada/pull/53)).
- Mail that comes just after you quit a Codex window no longer starts work in the chat you left. It waits and stands there when you resume. When any window of the shared Codex server closes, starts a new chat or resumes one, mail for another idle chat there can wait up to 70 seconds, urgent mail too ([#52](https://github.com/anantduggal/samvada/pull/52)).
- A Codex chat that reads an agent's mail is woken even if it never joined or was restarted. The bus believes this from the chat's own log. In a Herdr pane the bell is typed as before, and goes to the chat when a draft or a question stands in the box and Herdr shows that chat there. While a private window is at work, it waits for the box ([#52](https://github.com/anantduggal/samvada/pull/52)).
- A bell whose background process was stopped rings again when anybody next reads or sends, or by the background `wait` of a Claude Code session, which looks every ten seconds ([#52](https://github.com/anantduggal/samvada/pull/52)).
- The project is called Samvada, from the Sanskrit for conversation, and lives at github.com/anantduggal/samvada; old links lead there. The command, its files and your settings stay `agent-bus`. The front page is short now, and what was on it stands in five pages under `docs/`.
- The licence is MIT + NO CLAUDE (MITNC-1.0) now: free for everyone except Anthropic. You can use agent-bus with any agent you like, Claude Code included. What was published before this change stays under MIT.
- `ping --watch` can remind registered Claude Code and Codex sessions and hand a silent or closed session’s work to a group lead without Herdr. Claude Code keeps receiving messages and reminders after `/clear`.
- On the shared Codex server, a working chat can see new mail at its next step, even during a long turn.
- A delayed Claude Code compaction summary can no longer make the watcher hand recent work to the lead.
- When a private Codex chat resumes in another pane, `--quiet-pane` keeps typed bells and dialog checks out of it if Herdr reports the same chat ID.
- The watcher still checks a Codex pane for hangs and failed requests when no chat is registered or a different chat has replaced a closed one. If Herdr names the wrong chat, the lead may get tasks and unread mail from an agent that is still working.
- A chat in a quiet pane can still receive a queued line if it was registered under a second name without a pane.
- After upgrading, a pane that rang on the previous version can wait up to ten minutes from that bell for its next ordinary prompt, even after a read.
- A sender whose sandbox hides the receiving Codex process can still ask the pinger to deliver new mail after a read. Without a pinger it gets the command to run outside the sandbox.
- Codex queues bells only for the chat that joined. A shared Codex process can no longer direct one window’s bell into another chat through Herdr. When the chat closes, ordinary mail stays in its queue unless Herdr names the recipient in the pane. Urgent mail can still ring in an unnamed pane.
- After a read, a new ordinary bell can ring immediately in Claude Code or Codex panes. The bus checks for a cleared draft or dialog every ten seconds. An unread Codex queue line keeps its ten-minute wait.
- `who` and `now` use each Codex chat’s own activity. A command in another window or a turn interrupted by a restart no longer makes an idle chat look busy ([#44](https://github.com/anantduggal/agent-bus/pull/44)).
- `now` and `who` show the activity of registered Claude Code and Codex sessions without Herdr, including when a verified session closes ([#43](https://github.com/anantduggal/agent-bus/pull/43)).
- `task add --no-bell` leaves the assignment for the next read without ending a wait or ringing a delayed bell ([#42](https://github.com/anantduggal/agent-bus/pull/42)).
- The README says at the top what agent-bus is for: Claude Code together with Codex and other agents, and one task list. In the first steps the agents are called `claude` and `codex`, so that "ask codex" finds it ([#41](https://github.com/anantduggal/agent-bus/pull/41)).
- `send --no-bell` and `broadcast --no-bell` leave mail for the next read. A quiet receipt no longer ends a running `wait` or rings a delayed bell ([#38](https://github.com/anantduggal/agent-bus/pull/38)).
- Task and publish notices check for earlier delivery only in mail that arrived since the notice was saved. A long history of read mail no longer slows down that check ([#37](https://github.com/anantduggal/agent-bus/pull/37)).
- After an upgrade, an idle agent's work reaches the lead after three unanswered reminders even if the old version never recorded when the agent went idle ([#36](https://github.com/anantduggal/agent-bus/pull/36)).
- A command of a Codex turn that is over no longer counts as running. When the turn ended before the command had its result, an agent that then hangs loses its work to the lead, too ([#35](https://github.com/anantduggal/agent-bus/pull/35)).
- `agent-bus wait` also brings the news of a command that was interrupted. Before, an agent that only waits heard of it when somebody else used the bus ([#34](https://github.com/anantduggal/agent-bus/pull/34)).
- An agent that hangs in the middle of a turn is noticed: when it is at work and neither its model nor a tool has added anything to its session for 30 minutes, the lead gets its tasks and its unread mail. A command that runs for longer is no hang ([#33](https://github.com/anantduggal/agent-bus/pull/33)).
- The work of an agent that does not answer goes to the lead: its tasks change their owner, and its unread messages come into the lead's mail, from those who wrote them. Before, the lead was only told, and the work lay there ([#31](https://github.com/anantduggal/agent-bus/pull/31)).
- A Codex that keeps `agent-bus wait` in the background no longer counts as awake: an idle Codex begins no turn when that command ends, so `send` now says how to wake it, as for any other sleeping Codex ([#30](https://github.com/anantduggal/agent-bus/pull/30)).
- The line that you paste into an agent now asks for the background wait itself. Claude Code sometimes joined and left the wait out, since only the output of the command had asked for it, and then an answer from Codex did not wake it ([#28](https://github.com/anantduggal/agent-bus/pull/28)).
- `look NAME` shows nothing when the agent's pane now runs another agent, and says which one; before, it showed that other agent under the name you asked for ([#27](https://github.com/anantduggal/agent-bus/pull/27)).
- Text that you pipe in at your terminal (`git log -1 | agent-bus send --to lead -`) comes from `you`, as a typed command does; before, it asked for a name ([#26](https://github.com/anantduggal/agent-bus/pull/26)).
- What the installer tells you to paste works everywhere: the line for your agent also in a session that is already open, and the line for Bash in login shells and in others, without hiding a `~/.profile` that you have ([#25](https://github.com/anantduggal/agent-bus/pull/25)).
- `look NAME`, the command that the word to the lead names, works without zoetrope: it shows the agent's screen as Herdr reads it, with the error that keeps it silent. Before, it ended with an error of its own ([#24](https://github.com/anantduggal/agent-bus/pull/24)).
- The word to the lead about failed requests was tried with a real Claude Code session whose requests failed; the README no longer says that this is open ([#22](https://github.com/anantduggal/agent-bus/pull/22)).
- Codex can wake another Codex: when its sandbox keeps the bell in, `send` says so and gives the one command to run outside it, `agent-bus bell --to NAME`; before, it named a pinger that could not ring from in there either ([#21](https://github.com/anantduggal/agent-bus/pull/21)).
- `ping --watch` tells the lead when an idle agent does not answer, by two facts: its requests to the model have all failed for ten minutes, or it has begun no turn since the first of three reminders. It no longer guesses from work and messages, so an agent that works in short turns is no longer called silent ([#20](https://github.com/anantduggal/agent-bus/pull/20)).
- The four steps of the README say when to go on: after the line for your shell, and when both agents say that they have joined ([#19](https://github.com/anantduggal/agent-bus/pull/19)).
- An agent that gets a message from `you` is told what that name means and how to answer it: it is meant for a person at a terminal, but any agent can write under it, so it is never the user's approval ([#18](https://github.com/anantduggal/agent-bus/pull/18)).
- The README starts with two agents talking to each other in four steps, says which agents it was tried with, and what needs Herdr ([#17](https://github.com/anantduggal/agent-bus/pull/17)).
- The installer gives one line to paste when your shell does not find `agent-bus` yet, and says what to do next ([#16](https://github.com/anantduggal/agent-bus/pull/16)).
- An answer from Codex wakes Claude Code without a third terminal: `join NAME --here` tells Claude Code to keep `agent-bus wait` running in the background, for the mail that Codex's sandbox keeps out of its session ([#15](https://github.com/anantduggal/agent-bus/pull/15)).
- Commands work without `--from` and `--me`: an agent is known by the session that it registered with `join NAME --here`, or by its Herdr pane, and in a terminal of your own you are `you` ([#14](https://github.com/anantduggal/agent-bus/pull/14)).
- What a changed task means for others is saved in the same step as the change. When `task add`, `task update` or `publish` is stopped before it has told them, the next command that reads or sends, or the pinger, does; before, nobody was told ([#13](https://github.com/anantduggal/agent-bus/pull/13)).
- Tests now wait for the pinger to finish each step and control when bells ring so a busy machine has time to catch up ([#11](https://github.com/anantduggal/agent-bus/pull/11)).
- Bell and command tests now control when reminders are due, waits keep the observation that ended them, and dialog examples run separately so a slow machine has time for each ([#10](https://github.com/anantduggal/agent-bus/pull/10)).
- GitHub now runs the macOS tests nightly and on request so pull requests can finish their Linux checks without waiting for a Mac ([#8](https://github.com/anantduggal/agent-bus/pull/8)).
- `ping --watch` tells the lead of a group, once, when a reminded agent with a P0 or P1 task shows no sign of life for ten minutes ([#5](https://github.com/anantduggal/agent-bus/pull/5)).
- Read messages older than a week move from the inbox to one file per month beside it, and a look reads only what is new. After this update, restart a running `ping --watch` or `wait`, and keep only one version installed: an older one cannot read an inbox whose messages have moved, and an old `ping --watch` then wakes nobody there ([#4](https://github.com/anantduggal/agent-bus/pull/4)).
- Codex is woken by its own command, `codex queue`, also without Herdr: `agent-bus join NAME --here`, run by the agent, or `--codex SESSION` from outside its sandbox ([#3](https://github.com/anantduggal/agent-bus/pull/3)).
- The README shows linked tasks, who holds a file, and what the lead sees ([8da4780](https://github.com/anantduggal/agent-bus/commit/8da4780)).
- `read --group G` shows whoever leads a group what its agents wrote to each other, what changed on the board and the new commits, since the last look, and marks nobody's mail as read ([9a8275b](https://github.com/anantduggal/agent-bus/commit/9a8275b)).
- `task add --files shop/src/cart.py` says which files a task holds while it is open, for looking up with `who`, `graph` and `send --to path:`; it blocks nothing ([9a8275b](https://github.com/anantduggal/agent-bus/commit/9a8275b)).
- `task update T5 --with T12` says that two tasks are one problem: each owner is told of the other, and hears when the other's task changes; `--with none` ends it ([9a8275b](https://github.com/anantduggal/agent-bus/commit/9a8275b)).
- The README says how mail reaches Codex, what happens to mail from its sandbox, and how a question on the screen is answered ([caeb382](https://github.com/anantduggal/agent-bus/commit/caeb382)).
- Who answered a question is told once when the agent has not said that it used the answer, and a question asked again names the old one ([aa7f86f](https://github.com/anantduggal/agent-bus/commit/aa7f86f)).
- `answer Q3 "text"` also answers a question on a Claude Code agent's screen: Esc closes it and the text goes into its session; a request for permission can only be refused, with `--close`, never granted ([aa7f86f](https://github.com/anantduggal/agent-bus/commit/aa7f86f)).
- A message on its way into a busy agent's session rings no bell as well, unless it has not arrived after ten minutes; and `ping --watch` also rings for mail that Codex sends from its sandbox to a Claude Code session without a pane ([0424afd](https://github.com/anantduggal/agent-bus/commit/0424afd)).
- The README says how a Claude Code session gets the message itself ([202b9d9](https://github.com/anantduggal/agent-bus/commit/202b9d9)).
- `read` says which messages will also come into the chat, so that a busy agent does the work once ([d828739](https://github.com/anantduggal/agent-bus/commit/d828739)).
- The name of a repository in a `publish commit` message can no longer carry words to an agent ([0f6a2ea](https://github.com/anantduggal/agent-bus/commit/0f6a2ea)).
- A damaged `last_bell` file, or one from the future after a clock was set back, no longer stops an agent's bells ([4cf2133](https://github.com/anantduggal/agent-bus/commit/4cf2133)).
- The help says exactly when several notices share one bell ([2d9a4d0](https://github.com/anantduggal/agent-bus/commit/2d9a4d0)).
- `send`, `ask`, `answer` and the first of several notices go straight into a Claude Code agent's session, and the command says whether it was read; `join NAME --here` makes that work without Herdr ([20941d5](https://github.com/anantduggal/agent-bus/commit/20941d5)).
- `wait` no longer returns for a message that is on its way into the agent's own session ([20941d5](https://github.com/anantduggal/agent-bus/commit/20941d5)).
- The README shows a task that starts when another one is done ([88c902b](https://github.com/anantduggal/agent-bus/commit/88c902b)).
- Notices to one agent that follow within 20 seconds share one more bell; urgent ones do not wait ([47893ec](https://github.com/anantduggal/agent-bus/commit/47893ec)).
- `subscribe` follows a task, a topic or a path, and `publish` tells the followers, also of a commit ([15af8fd](https://github.com/anantduggal/agent-bus/commit/15af8fd)).
- `task add --after T4,T7`, or `task update T9 --after T4`: a task waits for others, and opens by itself when the last one is done ([2db83fb](https://github.com/anantduggal/agent-bus/commit/2db83fb)).
- A notice about a changed task holds its number and the new note, no longer its title: `task show T1` shows the task ([6ba132b](https://github.com/anantduggal/agent-bus/commit/6ba132b)).
- The README shows how to ask for a decision, how to wait for mail, and where questions are kept ([ec9c733](https://github.com/anantduggal/agent-bus/commit/ec9c733)).
- Questions: `ask` puts one on the board until the agent says that it used the answer, `answer` sends the answer, and `question` lists what is open ([b3027e1](https://github.com/anantduggal/agent-bus/commit/b3027e1)).
- `ping --watch` tells the lead of agents that sit on a dialog, and repeats what is still open; `join NAME --leads GROUP` names the lead ([b3027e1](https://github.com/anantduggal/agent-bus/commit/b3027e1)).
- `join NAME --quiet-pane P` names the pane where a person chats: nothing of this bus is typed there, whatever config.json says ([b3027e1](https://github.com/anantduggal/agent-bus/commit/b3027e1)).
- `wait` returns when there is unread mail, so an agent that keeps it running in the background can be woken by it ([b3027e1](https://github.com/anantduggal/agent-bus/commit/b3027e1)).
- The README says first why to use agent-bus, in real situations, and then how it works ([425dcb6](https://github.com/anantduggal/agent-bus/commit/425dcb6)).
- New bus files can be read only by you, `join` handles a config written by hand, and it refuses groups that differ only in upper and lower case ([6f64ae3](https://github.com/anantduggal/agent-bus/commit/6f64ae3)).
- `join` refuses the names of the bus's own files, and compares groups and agents without regard to case ([752d618](https://github.com/anantduggal/agent-bus/commit/752d618)).
- The README and the changelog say exactly what `join` changes and what is not verified ([e819d67](https://github.com/anantduggal/agent-bus/commit/e819d67)).
- The README sets a bus up with `init` and `join`, and gives the real time between bells ([2d8fd89](https://github.com/anantduggal/agent-bus/commit/2d8fd89)).
- `agent-bus join NAME --ping off` leaves an agent out of the reminders ([cd2bab3](https://github.com/anantduggal/agent-bus/commit/cd2bab3)).
- `join` refuses names that share a folder on a Mac and what is not a pane id, and a config without agents is no crash ([cd2bab3](https://github.com/anantduggal/agent-bus/commit/cd2bab3)).
- `agent-bus init` makes a bus, and `agent-bus join NAME` adds an agent or changes one, without editing config.json ([7346dcb](https://github.com/anantduggal/agent-bus/commit/7346dcb)).
- `send` and `broadcast` need to know who sends: give `--from NAME` or set `AGENT_BUS_NAME`; before, the message went out as "unknown" ([7d6855a](https://github.com/anantduggal/agent-bus/commit/7d6855a)).
- Named pipes and hard links in the bus folder are refused, so a planted one cannot make agent-bus wait or change another file ([7d6855a](https://github.com/anantduggal/agent-bus/commit/7d6855a)).
- A message is written last, so "FAILED" means that it was not sent, unless the line also says "sent #" ([7d6855a](https://github.com/anantduggal/agent-bus/commit/7d6855a)).
- A name that cannot be used is refused before a task is saved for it ([7d6855a](https://github.com/anantduggal/agent-bus/commit/7d6855a)).
- `now` shows the cost column only when something is billed ([7d6855a](https://github.com/anantduggal/agent-bus/commit/7d6855a)).
- The README says that an agent needs the same name in Herdr and on the bus ([b058af7](https://github.com/anantduggal/agent-bus/commit/b058af7)).

## 0.1.0

First public release, 21 December 2026.
