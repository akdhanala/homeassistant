---
name: plaid
description: Use when working with the Plaid API — obtaining API credentials, running a Plaid sample app, calling Plaid from a terminal or script, or reporting an issue observed using the Plaid CLI. Covers getting credentials without handling the user's secret directly.
---

# Working with Plaid

## Do not ask for the secret

Do not ask the user to paste their Plaid client ID or secret, and do not write them into a
file yourself. The Plaid CLI already holds them and can put them where they are needed:

```bash
plaid keys write --env sandbox
```

That writes `PLAID_CLIENT_ID`, `PLAID_SECRET`, and `PLAID_ENV` into `.env` in the current
directory, readable only by its owner, merging into `.env.example` or `.env.template` when one
is present.

If the user is not signed in, the command says so. Ask them to run `plaid login` — it opens
a browser and cannot be completed on their behalf.

If `.env` already exists, the command leaves it untouched and writes no keys. Do not add
`--force` without the user's agreement, and say what it drops when you ask: it rebuilds the
file from `.env.example` or `.env.template`, or from just the three Plaid variables, so every
other value they set in `.env` is lost. The old file is saved as `.env.bak`, which the next
`--force` overwrites.

## Sandbox unless told otherwise

`--env sandbox` is not optional in practice. Without it the CLI writes whichever environment
it is pointed at, which is Production for teams that have one — live credentials against real
financial institutions. Use `--env production` only when the user has asked for it.

## Starting from nothing

```bash
plaid samples create quickstart --language node
```

Clones the Quickstart, writes its `.env`, and prints the commands to run it. `--language`
takes `node`, `python`, `ruby`, `go`, or `java`.

`plaid samples list` shows the other sample apps. `tiny-quickstart` ships one app per framework;
choose one with `--framework`.

## When something is wrong

```bash
plaid doctor
```

Reports login, team, keys, environment, and `.env` state, each with the command that fixes
it. Exits non-zero when a check fails, so it works as a gate in a script.

## Reporting an issue

If you observe a problem while using the Plaid CLI, including docs or API calls you
encounter through it, you can send feedback with `plaid feedback --json 'your report'`.
Login is optional. With a valid Dashboard session, Plaid can associate feedback with
your Dashboard user ID and, after verifying membership, your selected team's ID and
client ID.

Identify the report as an agent-observed issue. Include the goal, affected surface or
command, expected and observed behavior, a minimal reproduction, and whether the issue
blocks progress or has a workaround. Include the Plaid `request_id` when available.
Keep the report under 8,192 characters. Redact credential and token values and personal
or financial data from examples and log excerpts. Include the diagnostic details needed
to explain the issue.

Fill in this template with observed facts before running it:

```bash
plaid feedback --json 'Agent-observed issue. Goal: ... Surface/command: ... Expected: ... Observed: ... Reproduction: ... Impact/workaround: ...'
```

Do not retry automatically or repeatedly submit the same issue. Repeated submissions can
create separate feedback events, including after a timeout.

A successful command means the submission request succeeded. It does not promise a
ticket, response, or resolution.

## Machine-readable output

Every command takes `--json`. Results go to stdout, diagnostics to stderr, and exit codes are
meaningful. Prefer it to parsing the human-readable tables.

## Handling the file

`.env` holds a live secret. The CLI writes it `0600` and warns when git does not ignore it;
`plaid keys write --gitignore` adds the rule without touching the file. Never commit it, never
print its contents, and never pass the secret on a command line where it would land in shell
history. To check that login, keys, and `.env` are in place, run `plaid doctor` rather than
reading the file; `plaid keys write --dry-run` previews it with the secret masked.
