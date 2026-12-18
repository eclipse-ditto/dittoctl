# Changelog

All notable changes to dittoctl are documented in this file. The format is based on
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and dittoctl uses
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.2.0] - 2026-12-18

### Behavior changes

Things that work differently than in 0.1.x, and what to do if a script depends on the old behavior:

- **Id-only searches page instead of streaming.** `things search -o ids` and the selection of things for bulk writes
  (`--query`) page through the search results, also in contexts added with 0.1.x. To stream them via SSE again,
  add the context with `config add-context ... --search-streaming`, or pass `--transport sse` to a single search.
- **`connections metrics` prints a table** of the metric types with messages in the last 24 hours (`--all`: all of
  them). Pass `-o json` to get Ditto's response as before.
- **`--failed-out` files have a sixth column**, `validationDetails` (compact JSON, empty for other errors), and the
  header line names it. Reading the first column (`cut -f1`, or as an id file) works as before.
- **`--results` lines and agent-mode errors have a `validationDetails` field** for WoT validation errors, and human
  error output lists the failed paths below the error.
- **`--columns` restricts what Ditto returns** in `things search` and `things export` (table and CSV output) when
  no `--fields` are given: only the fields of the columns are requested.
- **`policies subjects migrate` reports "already migrated"** for policies whose matching subjects already have their
  new subjects, instead of "no matching subjects to migrate"; policies without matching subjects report
  "no matching subjects".

### Added

- `wot config` commands for Ditto's WoT validation config (Ditto 3.8+, DevOps login): `get`, `merged`, `put` and
  `delete` for the global config, `scopes` and `scope get|put|delete` for scoped overrides, and `relax` / `strict`
  to switch the validation of one Thing Model, e.g. during a migration. `relax` creates a scoped override matching
  exactly the model URL that only logs violations (`--mode warn`, default) or skips validation (`--mode off`);
  `strict` deletes it again.
- `--max-failures N` for bulk commands: stops starting new things after N failures; things already running finish,
  so with `--concurrency` above 1 a few more failures can be counted. With `--journal`, the run continues with
  `--resume`, which also retries the failed things.
  The summary line of `--results` has `"stoppedByMaxFailures": true` then.
- `--summary-by error|path` for bulk commands: counts the failures per Ditto error, or per error, WoT validation
  path and reason, with an example thing per group. Printed after the run, or as a JSON line before the summary line
  with `--results`.
- `connections metrics --failures` shows only the rows with failures in the last 24 hours, `--no-sources` only the
  connection-wide rows, `--all` also the metric types without messages, and `-o ndjson` the rows as JSON lines.

### Changed

- `connections metrics` shows a table: successes and failures in the last minute, hour and day, and the time of the
  last failure, per direction, address and metric type.
- Id-only searches (`-o ids`) and the selection of things for bulk writes page through the search results by
  default, instead of using Ditto's SSE search stream. Where the gateway throttles SSE search
  (`ditto.gateway.streaming.sse.throttling`), streaming was 10 to 30 times slower; selecting 42,000 things took
  about 7 minutes instead of 14 seconds. `config add-context --search-streaming` turns streaming on for a context
  (`--no-search-streaming` is now the default).
- The help of `--dry-run` says whether dittoctl or Ditto checks the planned requests: write commands only print them
  locally, while `things migrate-definition --dry-run` lets Ditto compute and check each migration.

### Fixed

- `things search` and `things export` with `--columns` but without `--fields` request the columns as fields.
  Ditto only returns `_modified`, `_created`, `_revision` and `_metadata` when they are requested, so these
  columns were empty, and every thing was fetched in full.
- The `validationDetails` of Ditto's WoT validation errors (which path failed, and why) are no longer dropped:
  they're part of the `--results` lines, a new last column of `--failed-out`, the failure samples of bulk commands
  and the error output of single requests.
- `policies subjects migrate` reported already migrated policies as "no matching subjects to migrate", like
  policies without matching subjects.

## [0.1.2] - 2026-12-17

### Added

- The PyPI project page links to this changelog.

### Changed

- The `oidc` login with the `pkce` flow uses the fixed redirect URI `http://localhost:8399/callback` by default,
  instead of a random port at each login, so it can be registered exactly at the identity provider.
  `--redirect-port 0` keeps the random port. Existing contexts without a `--redirect-port` follow the new default.

### Fixed

- The `pkce` login no longer fails in browsers that resolve `localhost` to the IPv6 address `::1`: the login
  callback now listens on both `127.0.0.1` and `::1`.
- A redirect port that is already in use, or reserved by Windows, is reported with a hint to choose another one,
  instead of an operating system error.

## [0.1.1] - 2026-12-17

A documentation-only release; the code is unchanged from 0.1.0.

### Fixed

- The links in the README pointed to files relative to the repository, which don't resolve on the PyPI project
  page. They now use absolute GitHub URLs.

## [0.1.0] - 2026-12-16

The first release of dittoctl, a command line tool for [Eclipse Ditto](https://eclipse.dev/ditto/): inspect things,
policies and connections; search with RQL and export the results; run bulk modifications and message invocations
safely; watch change streams; run DevOps commands.

Requires Python 3.11+. A few features need Ditto 3.9 or later, e.g. `policies get --resolved` and
`wot directory`; their help says so.

### Added

- **Contexts**: named profiles per Ditto installation (URL, authentication, default namespaces, headers, TLS),
  switched with `config use-context` or `--context`. Contexts created with `--protected` require typing the context
  name to confirm every write.
- **Authentication**: `none`, `basic`, `token`, `preauth` and `oidc` (PKCE, device and client-credentials flows).
  Secrets are stored in the OS keyring, never in the config file.
- **Search and export**: `things search`, `count`, `fields` and `export` with RQL filters, all result pages, output
  as table, JSON, NDJSON, CSV (optionally Excel-friendly) or plain ids. Searches for ids only use Ditto's SSE search
  stream automatically.
- **Safe bulk writes**: `things set`, `patch`, `unset`, `array add`, `delete`, `import`, `verify` and
  `messages send` on a selection of things (ids, ids file or RQL filter), with `--dry-run`, a `--max-affected`
  limit, concurrency and rate limits, `If-Equal: skip` so re-runs change nothing that is already right, failure
  lists for retries and a journal to resume interrupted runs.
- **Conditional requests**: `--if-match`, `--if-none-match`, `--if-equal`, `--condition`, `--patch-condition` and
  `--live-condition` as first-class options.
- **Editing and comparing**: `things edit` in `$EDITOR` (written back with `If-Match`) and `things diff` against a
  file.
- **Change streams and history**: `things watch` follows live changes as NDJSON; `things get --at-revision/--at-time`
  and `things history` read earlier states.
- **Policies**: read, resolve imports, manage entries, subjects and imports, check permissions, and migrate subjects
  across many policies, e.g. when switching identity providers.
- **Connections and DevOps**: manage, test and inspect connections (credentials in logs are masked), plus status,
  logging, config, re-indexing, piggyback commands and namespace erasure.
- **Live channel and messages**: ask the device instead of the twin, with fallback to the twin, and follow paged
  message answers.
- **Web of Things**: create things from a Thing Model, get generated Thing Descriptions (`--compact` makes them up
  to 12 times smaller), migrate definitions, and use Ditto's Thing Directory.
- **RQL tooling**: `rql lint` points at the position of an error, `rql fmt` pretty-prints a filter.
- **AI agents**: dittoctl detects AI coding agents and switches to compact JSON output, bounded results and refused
  writes to protected contexts.
- **Raw API access**: `dittoctl api METHOD PATH` for anything without a dedicated command; `-v` prints each request
  as a `curl` command with the token redacted.
- Shell completion for bash, zsh and fish.

[Unreleased]: https://github.com/eclipse-ditto/dittoctl/compare/v0.2.0...HEAD
[0.2.0]: https://github.com/eclipse-ditto/dittoctl/compare/v0.1.2...v0.2.0
[0.1.2]: https://github.com/eclipse-ditto/dittoctl/compare/v0.1.1...v0.1.2
[0.1.1]: https://github.com/eclipse-ditto/dittoctl/compare/v0.1.0...v0.1.1
[0.1.0]: https://github.com/eclipse-ditto/dittoctl/releases/tag/v0.1.0
