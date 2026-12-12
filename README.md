# ccdistill

**Distill a [Claude Code](https://code.claude.com) (or Codex) session transcript into a lean resume brief.**

Resuming a large, stale session with `claude --resume` reprocesses the *entire*
transcript as fresh input on the first turn — one of the most expensive requests you
can send, spent mostly re-reading tool-output noise you'll ignore. `ccdistill` strips a
session's JSONL down to signal — the human and assistant messages, the assistant's
reasoning, and *which tools were called and why* — and drops the bulky tool **outputs**,
injected system files, and reminders. Hand the result to a **fresh** session and it
reconstructs "what were we doing / decided / left unresolved / next step" cheaply, then
verifies against your live repo before acting.

Typical reduction: **~60× smaller** (a sampled 521 KB session → 8 KB, ~2K tokens).

It is deterministic — **no LLM call, no API key.** The fresh session does the
reconstruction as its first turn (a turn you were going to send anyway), so it's
effectively free.

## Why

Claude Code's prompt cache is prefix-based with a short TTL. Come back after the cache
expires and the first resumed turn re-processes the whole conversation at full input
price. On a long session that single turn can dominate the entire session's cost — and
most of what it re-reads is stale tool output the model will discard. `ccdistill` flips
this: you pay the cold first turn on a *tiny* payload instead of a huge noisy one.

A distilled brief is also a better resume payload than the raw transcript: stale tool
outputs (directory listings, file dumps, old test runs) actively mislead a resuming
agent, so removing them is a feature, not just a size win.

## Install

Requires Python 3.8+. No dependencies.

```bash
curl -fsSL https://raw.githubusercontent.com/semikolon/ccdistill/main/ccdistill \
  -o ~/.local/bin/ccdistill && chmod +x ~/.local/bin/ccdistill
```

(or clone and symlink `ccdistill` onto your `PATH`).

## Usage

```bash
ccdistill                     # newest session in the current dir's project
ccdistill <session-id>        # a specific session (searched across all roots)
ccdistill path/to.jsonl       # a specific transcript file
ccdistill --list [--json]     # discover recent sessions (non-interactive)
ccdistill --pick              # interactive numbered picker (human terminal)
ccdistill --project <name>    # newest session in a named project
ccdistill <id> --sizes        # how many tokens each view below would print, before reading any
ccdistill <id> --his          # only what you typed
ccdistill <id> --his --replies          # the dialogue: your words and each closing reply
ccdistill <id> --since-compaction       # only what came after the last compaction
```

**The resume workflow (after a crash / power-cut / long gap):**

```bash
ccdistill | pbcopy            # newest session in this project → clipboard
# open a fresh `claude`, paste, hit enter → it reconstructs + verifies the repo
```

or write it to a file:

```bash
ccdistill -o /tmp/handoff.md
# in a fresh claude: "read /tmp/handoff.md and continue"
```

The brief is prefixed with a header instructing the fresh session to establish ground
truth from the repo first (`git status` / `git log` / `git diff` / run tests) and let
the **repo win** on any contradiction with the (possibly stale) brief.

### For AI agents / scripts (non-interactive)

`--pick` needs a human terminal (it reads a choice from stdin) and errors out under a
non-tty rather than hanging. Agents discover sessions instead with `--list`:

```bash
ccdistill --list --json       # [{id, modified, project, size_kb, title, ...}]
```

Pick an `id` (the `size_kb` field hints how substantial a session is — skip a tiny
just-started one, e.g. the agent's own current session), then `ccdistill <id>`.

### What did I do in my other sessions? (`--digest`)

A session that has sat idle for hours can ask, before it asks you what happened meanwhile:

```bash
ccdistill --digest --hours 20 --exclude <this session's id>
```

It prints, for the sessions touched since then (all projects, newest first, the asking session
left out): the project, the title, when it was last active, and **your** last messages in it, each
cut to one line. The output has a hard cap (6,000 characters, about 1,500 tokens; `--cap`,
`--messages`, `--chars` and `--sessions` change it), and a session cut off by the cap is counted
rather than shown. Each session is read from its end and only as far back as the moment, so the
cost follows the answer, not the size of the transcripts. Scheduled pings, pasted skill bodies and
image placeholders are not counted as you speaking.

## Codex sessions

The same program reads [OpenAI Codex](https://developers.openai.com/codex) transcripts
(`~/.codex/sessions/YYYY/MM/DD/rollout-*.jsonl`). Install it under a second name and that
name defaults to Codex:

```bash
ln -s ccdistill ~/.local/bin/codexdistill
codexdistill                  # newest Codex session for the current dir
codexdistill --list           # recent Codex sessions (thread names from session_index.jsonl)
codexdistill <id>             # a specific session; a unique id prefix is enough
```

Under either name, a path or id is read in whatever format it is. Codex runs shell
through a JavaScript `exec` tool, so tool intents show as `⏺ exec: <shell command>`, and
file edits happen inside those commands. Codex keeps its reasoning encrypted; only its
short reasoning summaries survive. A subagent's own transcript holds no request (its task
arrives through the parent's spawn call), so it is listed as a subagent of its parent.

## What it keeps vs drops

| Kept | Dropped |
|------|---------|
| Human + assistant natural-language text, including messages typed while the assistant worked | Tool **outputs** (`tool_result` bodies) |
| Assistant reasoning (`thinking`, truncated) | Injected `CLAUDE.md` / project system files |
| Each `tool_use` as a one-line intent stub (`⏺ Bash: cargo test`) | `<system-reminder>` and metadata line-types |
| Repo-verify resume header + session metadata | Subagent/sidechain turns, compaction summaries |

It handles the **compaction chain** (a session split across multiple files sharing one
`sessionId`) and resolves sessions by `sessionId` + newest mtime, dodging Claude Code's
stale-transcript-path-on-continued-sessions behavior.

### Forked sessions

A forked session's file opens with its parent's history copied line for line, under the
parent's id, and goes on under its own. ccdistill reads each fork as its own session and
leaves the copied history out, since the parent's transcript holds it: reading a fork costs
only what is new in it. The header says where it was forked from and when (`Forked from:`),
and a parent's header lists its forks (`Forked into:`). `--list` marks a fork with
`(fork of <id>)`, and `--list --json` gives `forked_from`.

| Command | Reads |
|---|---|
| `ccdistill <fork>` | the fork's own turns |
| `ccdistill <fork> --inherited` | the copied history too, with a ⑂ marker where the fork's own turns begin |
| `ccdistill <parent>` | the parent's own turns, including those after the fork |
| `ccdistill --family <any member>` | the oldest ancestor on disk, then each fork's own turns under a `⑂ Branch:` heading, every turn once; a ⑂ marker in each session shows where a fork branches off |

When a fork's parent transcript is gone, its copied history is shown, since nothing else holds it.

Measured on one desktop session forked twice (2026-11-22, 75 MB of transcript): read one by
one before this, each of the three repeated the shared history and the parent was mixed with
both forks; now the parent is ~87k tokens, the forks ~39k and ~62k, and `--family` ~188k.

## Options

```
-o FILE            write to FILE instead of stdout
--list             list recent sessions, machine-readable (id/time/size/project/title)
--json             with --list: JSON instead of TSV
--limit N          with --list: max rows (default 20)
--pick             interactive picker (human terminal only)
--project NAME     select within a named project instead of cwd
--all-projects     with --list/--pick, span every project
--no-thinking      drop assistant reasoning blocks
--thinking-chars N truncate each thinking block to N chars (default 700)
--no-header        omit the repo-verify resume header
--raw              transcript only (no header, no metadata)
--since WHEN       keep turns at/after WHEN (YYYY-MM-DD or ISO 8601, your local time)
--until WHEN       keep turns at/before WHEN (a bare date means end of that day)
--last N           keep only the last N turns (applied after --since/--until)
--level user       human turns + assistant tool-call intents only (drops assistant prose)
--his              only what the human typed (see below); --quotes keeps the lines they quote
--replies          each turn's closing reply only; --notes keeps the empty links a reader never sees
--since-compaction [N]   only what came after the last compaction (N: the Nth-last)
--before-compaction [N]  only what came before it; with --since-compaction, the stretch between two
--sizes            how many tokens each view prints for the session, and stop (--json for JSON)
--full-pass        with --since/--last: read the whole transcript instead of its end (slower;
                   the banner then counts the session's turns)
--inherited        for a forked session: also show the history it copied from its parent
--family           the session, its ancestors on disk and every fork of any of them, each turn once
--digest           the human's other sessions since a moment, capped (see above)
--hours H          with --digest: the moment as H hours ago (default 24; --since gives a date/time)
--exclude ID       with --digest: leave a session out, usually the asking one (repeatable)
--messages N, --chars N, --sessions N, --cap N     with --digest: size of the answer
```

### Reading a very long session

Distillation is ~70× — but a session that ran for weeks can still land at hundreds of
thousands of tokens, which is more than you want to spend in one context. The last four
options slice it. Measured on a real 6 607-turn, 30-day session:

| invocation | output |
|---|---|
| `ccdistill <id>` | ~580k tokens |
| `ccdistill <id> --level user` | ~221k — the arc: what the human asked, what the machine did |
| `ccdistill <id> --since 2026-08-04` | ~265k |
| `ccdistill <id> --since 2026-08-04 --level user` | ~98k |
| `ccdistill <id> --last 40` | ~4k — where it left off |

When even that is too much, three views print one part of a session, and every brief's header
has a **Sizes** line saying what each would print, so a session can choose before it reads
(`--sizes` prints only that, `--list --json` gives it per session as `tokens`). Measured on a real
18-day, 22-compaction session (2026-12-11, 267 MB of transcript):

| invocation | prints | output |
|---|---|---|
| `ccdistill <id>` | everything | ~985k tokens |
| `ccdistill <id> --his` | the 342 messages the human typed, without the lines they quote | ~26k |
| `ccdistill <id> --his --quotes` | the same with the quoted lines | ~38k |
| `ccdistill <id> --replies` | each turn's closing reply | ~77k |
| `ccdistill <id> --his --replies` | the dialogue | ~103k |
| `ccdistill <id> --since-compaction 2` | everything after the second-to-last compaction | ~61k, 0.24 s |
| `ccdistill <id> --since-compaction 2 --his --replies` | the dialogue of that stretch | ~10k, 0.18 s |

**`--his`** keeps what the human typed: messages, slash commands as `/name args`, shell commands
typed into the app as `! command` (without their output), and messages typed while the assistant
was working, which Claude Code stores as `queued_command` attachments rather than user lines (119
of the 342 messages with text in that session). It leaves out skill bodies, scheduled prompts, background tasks'
reports, messages from other sessions, the app's own prompts ("Try again"), image notes and the
notes the app adds to a message, using the `origin` / `turnOrigin` / `isMeta` fields Claude Code
writes, and for older transcripts without them, how a line begins. It also leaves out the lines
the human quotes (`>`, outside code fences) and reply markers (`<!-- reply -->`): `--quotes`
keeps the quoted lines.

**`--replies`** keeps the last run of the assistant's text in each turn, without its reasoning,
tool calls or intermediate notes, and without empty markdown links (`[](# "…")`, notes a reply
carries for later sessions that render as nothing: half the reply text in that session; `--notes`
keeps them). A turn starts at a user line after the assistant's output; a user line after a tool
result (a skill body loaded by a tool call, a message typed mid-turn) is the same turn going on,
and an interruption ends a turn. A reply to a turn the human did not start is headed with what
started it (`### Claude · after a background task's report`), and dropped when shorter than 12
characters (the reply to a ping). With `--his`, the two interleave in order.

**`--since-compaction` / `--before-compaction`** cut at a compaction (by default the last; `N` for
the Nth-last; both together for the stretch between two), found by a search of the file, and read
only that part of the transcript. They combine with the views and with `--since/--until/--last`,
but not with `--family`, whose members each have their own compactions; `--family` takes `--his`
and `--replies`.

Any slice prints a **PARTIAL VIEW** banner naming the window and the number of turns kept, so a
partial read is never mistaken for the whole session. `--since` and `--last` are read from the
**end** of the transcript, so the cost follows the slice and not the session, and the banner then
says that the session's total was not counted (`--full-pass` reads everything and counts it).
Measured on real sessions (2026-11-16, Python 3.14, Apple M2):

| invocation | before | now |
|---|---|---|
| `--last 40 --level user`, 91 MB session | 795 ms | 69 ms |
| `--last 40 --level user`, 145 MB session | 1,131 ms | 60 ms |
| whole 91 MB session, `--level user` | 740 ms | 278 ms |
| `--digest --hours 20`, 7 sessions, 3 GB of transcripts | 1,473 ms (six runs, one per session) | 144 ms |

The saving comes from three things: a raw-byte test that skips the lines that cannot hold a turn
(attachments, API-request blobs, snapshots: two thirds of the bytes of a real transcript) before
any JSON is parsed; a memory-mapped search backwards from the end of the file that copies out only
the lines it needs; and no second pass over the whole file for the header's date range. About 35 ms
of what is left is Python starting up and compiling the script. `--since`/`--until` are
parsed in *your* local time and converted to UTC before comparing against the transcript's
UTC timestamps — a raw comparison would quietly shift every boundary by your offset.

### Environment

```
CCDISTILL_USER_LABEL     label for the human's turns (default: User)
CCDISTILL_ARCHIVE_ROOTS  extra transcript roots (os.pathsep-separated) beyond
                         ~/.claude/projects — e.g. an archive volume
```

## Compatibility

Claude Code's JSONL session format is internal and can change between versions. This
parser is defensive (it only touches `user`/`assistant` messages and known block types,
ignoring anything else) and warns on stderr when it sees a Claude Code version outside
the tested `2.x` line. Tested against Claude Code 2.x.

## How it fits

Sibling to the built-ins and other tools: use `claude --resume` when the cache is still
warm (recent, same directory/model); use `/compact` or `/recap` while you're still *in*
a session. `ccdistill` is for the **from-disk, session-is-dead** case — a crash, a power
cut, or a session gone cold — where resuming raw is expensive and you want the signal
without the noise.

## Authors

Built together by **Fredrik Bränström** and **Claude** (Anthropic).

## License

[MIT](LICENSE)
