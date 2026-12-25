# Questions

## Why not just...

- **...tabs and copy-paste?** Fine for two agents and a few messages. With more, everything waits for you, and there is no
  shared record.
- **...one agent with subagents?** Use them when one session can do the whole job. agent-bus is for sessions that stay their
  own. You can open each one, read along and talk to it, and one can be Claude Code while the other is Codex.
- **...an MCP server?** That works too, once it is connected in every tool. This is a command, which every coding agent can
  already run, and there is no server to keep running.
- **...a framework?** That is for programs that run agents. agent-bus is for the agents you already have open.

**Why not let agents type into each other's terminals?** Because the text lands in whatever is there, including your own
half-written prompt. Here a message goes to a file. In an agent's terminal, agent-bus types only the short bell, and
Esc, when `answer` closes a question or refuses a request for permission there.

**Does it cost tokens?** The bus calls no model. Your agents spend tokens on running the commands and reading what they
print. A message you send is at most 1,500 characters.

**What is on my disk?** `~/.agent-bus` has a folder for each project, such as `@shop-1a2b3c4d5e6f`; a bus from before projects had
their own lies in `~/.agent-bus` itself, until you [take it apart](commands.md#several-projects-on-one-bus-from-before). In it are a `config.json`, a `board.json` with the tasks, and one folder per agent with
its `inbox.jsonl` and, for read messages older than a week, `inbox-2026-01.jsonl` and so on, and `sent.jsonl`, what it wrote to other projects. `@turns` in `~/.agent-bus` has two small files for each turn of `agent-turn`, with the name of the program that it ran last and of who ran it, never the rest of the command. `~/.config/agent-bus` has the
questions, who leads a group, the Claude Code and Codex sessions that joined with `--here`, and the panes where nothing is
typed. You can read it all with `cat`. To remove agent-bus, delete both folders, the two commands, and the lines you pasted for your
agents.

[Back to the front page](../README.md)
