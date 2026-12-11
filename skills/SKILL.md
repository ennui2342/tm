---
name: tm
description: >
  Manage tasks in the aswarm taskstore via the `tm` CLI.
  Use when an agent needs to create, list, update, close, or query tasks —
  for productivity workflows (email triage, reminders), project coordination
  (subtask delegation, status tracking), or passing work items between agents.
  Read it before writing any task text. A task's first line is parsed: # @ ! ^ = + < > start
  a token at the start of any word, so a title never has PR #12, @<sha>, <repo> or <= 5.
  Put identifiers on "* " note lines.
allowed-tools: Bash(tm:*)
---

# Task Management with `tm`

## Installation

From the tm project root (`~/projects/tm`):

```bash
make install-cli
```

Or manually:

```bash
uv tool install --editable ".[cli]"   # installs `tm` onto uv's tool bin (~/.local/bin)
```

## API endpoint — set this once, don't go hunting for it

The live taskstore is at **`http://tasks.k8s.ecafe.org`**. The CLI's
compiled-in default (`http://localhost:8081`) is only right for a local dev
stack — anywhere else it fails with `Connection refused`. Configure the
endpoint once so every bare `tm` call just works:

**Claude Code (preferred)** — add it to `~/.claude/settings.json` so it's
set for every session and every tool call:

```json
{ "env": { "TASK_API_URL": "http://tasks.k8s.ecafe.org" } }
```

**Plain shell** — add to your shell profile:

```bash
export TASK_API_URL=http://tasks.k8s.ecafe.org
```

**Per-command override** — `--api URL` as the first argument wins over the
env var: `tm --api http://tasks.k8s.ecafe.org list`. The examples below use
the explicit form so they work with nothing configured, but once
`TASK_API_URL` is set you can drop `--api` entirely.

---

## SmartAdd Token Reference

Tokens are embedded in task text (first line only). Order doesn't matter.

| Token | Example | Meaning |
|-------|---------|---------|
| `!1` `!2` `!3` | `!1` | Priority (1=high, 2=medium, 3=low) |
| `#tag` | `#research` `#.project-x` | Tag (use `#.name` for project tags, `#~name` for machine-routing tags — see below) |
| `@location` | `@desk` `@office` | Location context |
| `^date` | `^friday` `^2026-04-15` `^tomorrow` | Due date (natural language ok) |
| `=duration` | `=30m` `=2h` | Estimated duration |
| `+agent` | `+analyst.analyse` | Assign to an agent |
| `++human` | `++alice` | Assign to a human |
| `§status` | `§wait` | Status override (open/wait/started/closed) |
| `<source` | `<cli.ennui2342` | Provenance (injected automatically — see below) |

Subsequent lines starting with `* ` are preserved as annotations.

> **Multi-line tasks:** All SmartAdd tokens — including `<source` — belong on the **first line only**. When a task includes note lines (`* ...`), the provenance token must still appear on line 1, not appended to the last note line.

## The first line is parsed, not free text

**Reserved on line 1: `#` `@` `!1`–`!3` `^` `=` `+` `++` `§` `<` `>`.** Each one starts a token
when it begins a word: at the start of the line or straight after a space. In the middle of a
word it is plain text, so `isfdb-adapter#13`, `mariadb:11.8.10@sha256:…`, `alice@example.com`,
`?a=b`, `replicas=2`, `v1->v2` and `v1.32.13+k3s1` stay in the name and set nothing.
(Before 2026-12-11 they did start tokens; old tasks may still carry what was parsed then.)

At a word start they always count, whatever follows:

- `merge PR #1` is the tag `1`, and `step #2` is the tag `2`.
- `fixed in @e4f6eaf` makes the commit the task's **location**.
- `<= 5` is read as provenance, and an unfilled `<repo>` left in from a template is too.
- Punctuation glued on the front hides a token: `(#home)` is **not** a tag. Leave a space
  before every token you mean.

The single-value tokens (`@ < > ^ = ! + ++ §`) make this worse, because **the first match wins**.
A stray `@e4f6eaf` that comes before your real `@desk` replaces it. A stray `<` before your real
`<cli.claude-code.<project>` takes over the provenance. Nothing warns you: the task is created
as if you meant it.

**Rule: line 1 is a title in plain words, plus your tokens. Put identifiers on `* ` note lines,
which are never parsed.** That covers commit SHAs, image refs and digests, PR and issue numbers,
URLs, emails, `key=value` settings and commands.

| To mention | Not on line 1 | Write instead |
|------------|---------------|---------------|
| A PR or issue | `PR #12`, `#1` | `tm PR 12` in the title, and the URL on a `* PR:` line |
| A commit | `@e4f6eaf`, `fixed in @e4f6eaf` | `commit e4f6eaf`, or put it on a `*` line |
| An image | `mariadb @sha256:…` | `mariadb 11.8.10` in the title, and the digest on a `*` line |
| A person or email | `@alice`, `<alice@example.com>` | `alice`, with the email on a `*` line (`++alice` only to assign) |
| A numbered step | `step #2`, `#1 of 3` | `step 2`, `1 of 3` |
| A change or setting | `-> v2`, `= 2`, `<= 5` | `v1 to v2`, `replicas to 2`, `at most 5` |
| A template placeholder | `<repo>`, `<n>` left in from a template | fill it in; to name one in prose, write `repo` |

**Check what was parsed.** `tm add` and `tm update --text` return the parsed task. Look at it
before you move on:

```bash
tm add "…" | jq '{name, tags, location, priority, assignee_agent, assignee_human}'
```

Rewrite line 1 with `tm update <id> --text "…"` if any of these is true:
- `tags` holds something you didn't write as a tag.
- `location` is set but you didn't give one.
- `name` is missing words.

---

## Provenance Convention

Every task records who or what created it via the `<source:timestamp` token embedded in the task text. The API stamps the timestamp; clients embed the `<source` part.

| Source | Creation token | Completion token |
|--------|---------------|-----------------|
| Direct CLI use (default) | `<cli.<username>` | `>cli.<username>` |
| Claude Code agent | `<cli.claude-code.<project>` | `>cli.claude-code.<project>` |
| aswarm pipeline | `<aswarm.<pipeline>.<agent>` | `>aswarm.<pipeline>.<agent>` |

**Claude Code agents should always use `<cli.claude-code.<project>`** where `<project>` is the literal basename of the working directory (`basename $(pwd)`). This creates a per-project task queue that a headless agent can pick up by querying `++cli.claude-code.<project>`.

The API stamps `:timestamp` onto the provenance token; clients are responsible for embedding the actor part.

---

## Filter DSL

Filters select tasks by token values. The `--filter` flag accepts raw DSL expressions.

### Simple (AND-joined, space-separated)
```
#tag              tasks with tag
@location         tasks at location
!1                priority 1
+agent            assigned to agent
++human           assigned to human
^inbox            no tags (inbox view)
^today            due today
^overdue          past due date
§wait             status=wait (overrides --status)
```

### Boolean DSL (prefix notation)
```
(&(#tag1)(#tag2))         AND: has both tags
(|(#tag1)(#tag2))         OR: has either tag
(!(#tag))                 NOT: doesn't have tag
(&(!1)(|(#read)(#write))) nested: priority 1 AND (read OR write)
```

---

## Commands

### `tm list` — List tasks

```bash
tm list                                    # open tasks (default)
tm list --status all                       # all statuses
tm list --status closed                    # closed tasks
tm list --tag research                     # filter by tag
tm list --location office                  # filter by location
tm list --priority 1                       # high priority only
tm list --inbox                            # untagged tasks
tm list --filter "#research !1"            # DSL filter
tm list --filter "(|(#read)(#write))"      # OR filter
tm list --format table                     # human-readable table
```

Output (JSON, default):
```json
[
  {
    "id": "550e8400-e29b-41d4-a716-446655440000",
    "text": "Read paper !1 #research ^friday <cli.ennui2342:2026-03-31T10:00:00Z",
    "name": "Read paper",
    "status": "open",
    "priority": 1,
    "due": "2026-04-04T00:00:00+00:00",
    "tags": ["research"],
    "location": null,
    "assignee_agent": null,
    "assignee_human": null,
    "created_at": "2026-03-31T10:00:00+00:00",
    "completed_at": null
  }
]
```

### `tm get <id>` — Get a single task

```bash
tm get 550e8400-e29b-41d4-a716-446655440000   # full UUID
tm get 550e8400                                # short prefix (unambiguous)
```

Returns the full task object (same shape as list items).

### `tm add <text>` — Create a task

```bash
tm add "Buy milk #shopping @store !2"
tm add "Analyse dataset +analyst.analyse #.project-x <aswarm.orchestrator.planner" 
tm add "Call Alice ^tomorrow =30m ++alice"

# Claude Code agent — always specify provenance using project basename
tm add "Review the parser change !1 #dev <cli.claude-code.tm"

# Mentioning a PR or commit: plain words in the title, identifiers on note lines
tm add "Review and merge tm PR 31: reserved-character docs !2 +cli.claude-code.tm <cli.claude-code.k8s
* PR: https://github.com/ennui2342/tm/pull/31
* Commit: e4f6eaf"
```

Returns the created task object (HTTP 201).

### `tm update <id>` — Update a task

```bash
tm update <id> --close                         # close a task
tm update <id> --status wait                   # set to waiting
tm update <id> --status started                # mark in progress
tm update <id> --text "Revised text !1 #ops"  # rewrite with new SmartAdd text
tm update <id> --text "New name" --close       # text + status together
```

Returns the updated task object.

### `tm delete <id>` — Delete a task

```bash
tm delete <id> --force    # agents MUST use --force (no stdin prompt)
```

Returns `{"deleted": true, "id": "<uuid>"}`.

### `tm counts` — Summary counts

```bash
tm counts                  # table (default)
tm counts --format json    # JSON
```

Output (JSON):
```json
{"all": 42, "inbox": 5, "today": 3, "overdue": 1, "closed": 100, "wait": 7, "started": 2}
```

### `tm tags` / `tm locations` — Taxonomy

```bash
tm tags                    # all tags with counts
tm locations               # all locations with counts
```

Output (JSON):
```json
[{"tag": "research", "count": 12}, {"tag": "shopping", "count": 3}]
```

### `tm filter` — Saved filters

```bash
tm filter list                              # list all saved filters (with index)
tm filter add "high priority" "!1"          # add a filter
tm filter add "project x" "(&(#.project-x)(§open))"
tm filter update 0 --name "urgent"          # rename by index
tm filter update 0 --filter "!1 !2"        # update expression by index
tm filter delete 0 --force                  # delete by index (agents use --force)
```

Filters store raw DSL expressions (not base64). Indices are 0-based from `filter list`.

---

## Claude Code Self-Assignment Convention

To assign a task to the Claude Code instance running in a specific project, use `+cli.claude-code.<project>` where `<project>` is `basename $(pwd)`:

```bash
# Assign a task to the Claude Code instance in the "tm" project
tm --api http://tasks.k8s.ecafe.org add "Refactor filter component !2 #dev +cli.claude-code.tm <cli.claude-code.tm"

# A headless agent starting up queries its own queue
project=$(basename $(pwd))
tm --api http://tasks.k8s.ecafe.org list --filter "+cli.claude-code.$project"
```

This gives each project its own task queue. A headless Claude Code agent can start up, inspect its queue, and work through assigned tasks autonomously.

---

## Machine-Readable Tags (`~` prefix)

When a project has an automated pipeline (a nightly orchestrator, a triage bot) that selects and
routes tasks by tag, keep those routing tags in a separate namespace from ordinary human-facing
tags: prefix them with `~` (e.g. `#~deploy`, `#~upgrade`, `#~health`). This keeps the tag space a
human browses uncluttered, and lets a frontend filter `~`-prefixed tags out of normal views once
the automation is trusted — they're signal for a pipeline, not for a person scanning their list.

**Name the tag after its actual destination, not a vague category.** `#~deploy` (routes to a
deploy specialist) is a good machine tag; `#~devops` (silently covers two different destinations,
disambiguated only by some other field) is not — a human glancing at the tag can't tell what it
does, and neither can whoever's touching the routing logic next. If one machine tag ends up
covering more than one real destination, split it (worked example below: `#~devops` was split
into `#~upgrade` and `#~health` once it became clear it always meant one of two different things).

**Always assign the task regardless of whether it's tagged.** Assignment (`+agent`) and routing
tag are two independent decisions — don't couple them. An unassigned task isn't a safe "don't
auto-touch this" default, it's just lost: no owner, invisible to any `+agent`-filtered query,
easy to forget entirely. The tag alone should determine whether a task is auto-routable; the
assignee should always be set so a human (or the pipeline itself) can at least see what exists.

**Absence of a machine tag, on an otherwise-assigned task, is itself the "no automated route
exists" signal — don't invent a second tag for that.** If nothing reads a positive "needs a
human" tag, adding one just adds more clutter for no benefit; a pipeline's own fallback logic
(when it finds a task with no tag it recognises) already produces the right outcome. This also
makes a really useful signal visible: if the *same* untagged-but-assigned shape of work keeps
recurring, that recurrence is the evidence a new machine tag (and a new automated route) is worth
building — the absence of routing wasn't a dead end, it was the backlog that justified building
one.

**Worked example** (k8s homelab fleet, `~/projects/k8s`): a nightly orchestrator pulls every task
assigned to `cli.claude-code.k8s` and routes by tag — `#~deploy` to a deploy specialist,
`#~upgrade` to a CVE/image-upgrade specialist, `#~health` to a cluster-health specialist. Anything
assigned but untagged (research tasks, deliberate human-judgment calls, work that's self-contained
but doesn't fit any *existing* specialist's shape) falls through to a fallback that sets `§wait`
and notifies a human, rather than being silently skipped or force-fit into the wrong route. The
old convention here used a single `#devops` tag for two different specialists and a separate
`#k8s #ops` pair purely to mean "needs a human" — both were dropped 2026-08-19 once it was clear
neither the shared tag nor the human-signal pair were actually read by anything for their intended
purpose; splitting to `#~upgrade`/`#~health` and relying on tag-absence instead fixed both.

---

## Common Agent Workflows

### Email triage → tasks

```bash
# Create tasks from emails (Claude Code agent pattern)
tm --api http://tasks.k8s.ecafe.org add "Reply to John re: proposal !2 #email ++john ^friday <cli.claude-code.tm"
tm --api http://tasks.k8s.ecafe.org add "Review invoice from Acme #email #finance !1 <cli.claude-code.tm"

# Review email tasks
tm --api http://tasks.k8s.ecafe.org list --tag email

# Close when handled
tm --api http://tasks.k8s.ecafe.org update <id> --close
```

### Project task delegation (agent → agent)

```bash
# Orchestrator creates subtask for analyst agent
tm --api http://tasks.k8s.ecafe.org add "Analyse section 3 of dataset #.project-x +analyst.analyse <aswarm.orchestrator.planner"

# Analyst queries its queue
tm --api http://tasks.k8s.ecafe.org list --filter "+analyst.analyse"

# Analyst marks started, then done
tm --api http://tasks.k8s.ecafe.org update <id> --status started
tm --api http://tasks.k8s.ecafe.org update <id> --close
```

### Triage and prioritise

```bash
# Get counts to understand workload
tm --api http://tasks.k8s.ecafe.org counts --format json

# List overdue items
tm --api http://tasks.k8s.ecafe.org list --filter "^overdue"

# List inbox (untagged — needs filing)
tm --api http://tasks.k8s.ecafe.org list --inbox

# Bump priority on urgent item
tm --api http://tasks.k8s.ecafe.org update <id> --text "$(tm get <id> | jq -r .text) !1"
```

### Working with short IDs

The `tm get` / `update` / `delete` commands accept ID prefixes. Use the first 8
characters from `tm list` output to reference tasks without the full UUID:

```bash
tasks=$(tm --api http://tasks.k8s.ecafe.org list --tag research)
first_id=$(echo "$tasks" | jq -r '.[0].id')
tm --api http://tasks.k8s.ecafe.org update "$first_id" --close
```

---

## Output conventions

- **stdout**: JSON (or rich table with `--format table`)
- **stderr**: error messages only
- **exit 0**: success
- **exit 1**: any error (connection failure, 404, validation error)

Agents should parse stdout as JSON. Stderr is for human-readable diagnostics.
