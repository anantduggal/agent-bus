# Changelog

## Unreleased

- `agent-bus init` makes a bus, and `agent-bus join NAME` adds an agent or changes one, without editing config.json.
- `send` and `broadcast` need to know who sends: give `--from NAME` or set `AGENT_BUS_NAME`. Before, the message went out as
  "unknown".
- Named pipes and hard links in the bus folder are refused, so a planted one cannot make agent-bus wait or change another file.
- A name that cannot be used is refused before a task is saved for it.
- A message is written last, so "FAILED" means that it was not sent, unless the line also says "sent #".
- `join` refuses names that would clash with another agent, a group or the bus's own files.
- New bus files can be read only by you.
- `now` shows the cost column only when something is billed.

## 0.1.0

First public release.
