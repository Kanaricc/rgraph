# rgraph

Flat experiment records stored as YAML files. Each experiment has one readable id, one YAML file, and no relationships between experiments. Requires Python 3.11+ and PyYAML.

## Installation

Run from the project directory:

```bash
uv sync
uv run rgraph --help
```

Alternatively, install it as a user-level command:

```bash
uv tool install .
rgraph --version
```

## Storage

The store defaults to `~/.rgraph` and can be changed with `--store DIR` or `RGRAPH_HOME`. Each experiment is a single file named `<id>.yaml`, where the id is `YYYYMMDD-english-slug`:

```text
~/.rgraph/
├── 20261221-ant-her-sampling.yaml
└── 20261222-paper-a-repro.yaml
```

## Experiment record

| Field | Meaning |
| --- | --- |
| `id` | `YYYYMMDD-english-slug`; the date prefix must be a valid date |
| `topic` | Overall goal of the experiment |
| `description` | Rough description of the experiment |
| `working_dirs` | Writable directories; all other directories are read-only by convention |
| `resources` | Free-form `key: text` estimates, for example `time` and `network` |
| `consensus` | Points agreed by the user and the agent |
| `milestones` | Ordered stage milestones |
| `created_at` / `updated_at` | UTC timestamps |

Each milestone has `title`, `effort`, `status`, `conclusion` (short string), and `handoff` (path to a markdown handoff document).

- `title` must describe a checkable result condition (for example `metric X reaches Y`), not a method, task, artifact, or single attempt.
- `effort` is the allowed number of failures: an integer >= 0, or -1 for no limit. `0` means one attempt; after a failure, stop and wait for the user. A scheme that tries to reach the milestone and fails as a whole counts as one failure.
- `status` is one of `not_started`, `active`, `paused`, `success`, `failed`; a result that differs substantially from expectation counts as `failed`. `paused` means an unfinished milestone handed to another agent.
- `conclusion` must be `null` unless the status is `success` or `failed`, and is required there. `handoff` is required for `success` and `failed`, allowed for `active` and `paused`, and must be `null` for `not_started`.
- `consensus` only records points the user and the agent explicitly agreed on; an agent must not add its own assumptions.

Validation is structural: required fields, types, non-empty text, id format and date. Working directories and handoff paths are normalized to absolute paths; their existence is not checked. Handoff content, resource estimates, and the read-only convention outside `working_dirs` are prompt-level conventions, not enforced by the tool.

## Handoff documents

A handoff is a markdown document stored outside rgraph; a milestone only records its path. When writing one, try to:

- start with the date and time it was written, and note that its claims were true then and may be outdated; re-check files, branches, and rgraph records before acting;
- summarise the session, progress, and key conclusions so a fresh agent can understand the experiment, reproduce it, and continue from the working directory and the document;
- reference existing artifacts (plans, reports, data, commits) by path or URL instead of repeating them;
- list any skills the next agent should use;
- omit API keys, passwords, and other sensitive information;
- tailor the document to the focus the user specified for the next session.

## Working directories and AGENTS.md

`create` prepares every entry in `working_dirs` (creating the directory if needed):

- If the directory has no `AGENTS.md`, rgraph writes one. It tells the agent to read the experiment record with `rgraph show ID` and the handoff documents before working, to treat only `working_dirs` as writable, and to update the record when a milestone completes.
- If `AGENTS.md` already exists, rgraph leaves it untouched and prints a warning on stderr. The warning asks to confirm whether to keep using that directory, and includes the suggested content to add to the existing `AGENTS.md` if confirmed.

## Commands

```text
rgraph [--store DIR] [--json] COMMAND ...

create --file PATH
list
show ID
consensus add ID TEXT
milestone add ID TITLE [--effort N] [--before N]
milestone edit ID N [--title TITLE] [--effort N]
milestone start ID N
milestone pause ID N [--handoff PATH]
milestone complete ID N --status success|failed --conclusion TEXT --handoff PATH
```

- `create --file draft.yaml` reads a draft with `id`, `topic`, `description`, and optional `working_dirs`, `resources`, `consensus`, `milestones` (each with `title` and optional `effort`, default `0`), then prints the new id. Use `--file -` to read standard input. See [experiment.example.yaml](experiment.example.yaml).
- `list` prints id, the first line of the topic, and ended/total milestones (`success` or `failed` count as ended).
- `show ID` prints the full record.
- `milestone add` appends a milestone with `status: not_started`; `--effort` sets the allowed failure count, and `--before N` inserts before an existing milestone `N` (disallowed if milestone `N` or any later milestone is already `success` or `failed`).
- `milestone edit` updates `--title` and/or `--effort` of an unfinished milestone (`not_started`, `active`, or `paused`).
- `milestone start` sets the status to `active` (also resumes a `paused` milestone).
- `milestone pause` sets the status to `paused` and optionally records the `handoff` path for the next agent.
- `milestone complete` writes `status`, `conclusion`, and `handoff`; calling it again overwrites all three.
- `--json` prints machine-readable output for every command. Errors go to stderr, as `{"error": {"code": ..., "message": ...}}` in JSON mode.

Exit codes: 0 success, 1 execution error, 2 argument or validation error, 3 experiment or milestone not found, 4 experiment already exists.

## Project structure

- `src/rgraph/schema.py`: field validation and YAML I/O.
- `src/rgraph/store.py`: file-backed store operations.
- `src/rgraph/helptext.py`: overview, command semantics, and examples shown by `--help`.
- `src/rgraph/cli.py`: argument parsing and output.
