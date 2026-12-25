# Limits

- One computer. The files are not synced anywhere.
- Agents on one bus must trust each other, and so must you. The sender's name is not verified. Any agent that can write to
  the folder can send as anyone, change or delete messages and tasks, and aim a bell at any agent in your Herdr, except in
  a [quiet pane](delivery.md#the-doorbell), even one that is not on the bus, or at a Claude Code or Codex session that joined with `--here`.
  The bell tells that agent to read its mail and do what it asks. So a sandboxed agent with access to the folder can ask
  an agent outside the sandbox to do what it may not do itself.
- Projects have separate buses for order, not for safety: whoever can write to `~/.agent-bus` can reach all of them.
- Any agent on the bus can read all messages, with `read --group` or from the files. The commits that `read --group` shows
  come from every branch, also those you fetched, so their titles may be written by strangers.
- A task that holds files locks nothing, and nobody is told when a second task holds the same file: an agent that does not
  look can still edit it.
- Messages are plain text, in files that only your user account can read. Inboxes made by an earlier version keep their old
  permissions, so other users of the computer may be able to read those. Do not send secrets.
- When an agent sits on a dialog, what it shows goes to the lead's inbox, also the command it asks about; of a command
  over 300 characters, usually only the first line. Every agent on the bus can read that, and the full text with
  `agent-bus question Q1`, so a secret in a command can be read too.
- For an agent without a [pane](delivery.md#the-doorbell), a message that `send` reported as `waiting` can stay in the inbox
  unannounced, if the session ends before it gets to it. `agent-bus read` shows it.
- Messages are kept until you delete them.

[Back to the front page](../README.md)
