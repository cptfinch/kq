# kq

[![CI](https://github.com/cptfinch/kq/actions/workflows/ci.yml/badge.svg)](https://github.com/cptfinch/kq/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/kql-cli.svg)](https://pypi.org/project/kql-cli/)
[![Python versions](https://img.shields.io/pypi/pyversions/kql-cli.svg)](https://pypi.org/project/kql-cli/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://github.com/cptfinch/kq/blob/main/LICENSE)

KQL CLI — query Azure Data Explorer (Kusto) from the command line.

Like `jq` for JSON, but for Kusto/KQL. Run raw KQL, keep a git-versioned library
of parameterized queries, and pipe results straight into your shell.

![kq demo](https://raw.githubusercontent.com/cptfinch/kq/main/docs/demo.gif)

## Installation

```bash
pip install kql-cli          # or: uv tool install kql-cli
```

> The command you run is `kq`. The PyPI **package** is named `kql-cli` because
> `kq` was already taken on PyPI by an unrelated project.

Or from source:

```bash
git clone https://github.com/cptfinch/kq.git
cd kq
pip install -e .
```

## Quick Start

```bash
# Configure your cluster
kq config set default_cluster https://mycluster.westeurope.kusto.windows.net
kq config set default_database mydb

# Authenticate
kq auth login

# Run queries
kq "MyTable | take 5"                    # Raw KQL
kq list                                   # List saved queries
kq run examples.sample MyTable 10         # Run saved query
```

## Configuration

Config is stored in `~/.config/kq/config.yaml`:

```yaml
default_cluster: https://mycluster.westeurope.kusto.windows.net
default_database: mydb

clusters:
  prod:
    url: https://prod.westeurope.kusto.windows.net
    database: proddb
  dev:
    url: https://dev.westeurope.kusto.windows.net
    database: devdb
```

Environment variables override the file, so a shell, container or CI job can
point `kq` somewhere else without editing it (flags still win over both):

```bash
export KQ_CLUSTER=prod                  # a URL, or a named cluster from the config
export KQ_DATABASE=proddb
```

Configure via CLI:

```bash
kq config show                              # Show current config
kq config set default_cluster <url>         # Set default cluster
kq config set default_database <db>         # Set default database
kq config add-cluster prod <url> --database proddb  # Add named cluster
```

## Commands

| Command | Description |
|---------|-------------|
| `kq auth login` | Authenticate to ADX |
| `kq auth status` | Check authentication status |
| `kq config show` | Show configuration |
| `kq config set <key> <value>` | Set config value |
| `kq list [category]` | List saved queries |
| `kq show <query>` | Show query details |
| `kq run <query> [params...]` | Run a saved query |
| `kq "<kql>"` | Run raw KQL |

## Saved Queries

Queries are loaded from (in priority order):

1. `./.kq/` - Project-local queries
2. `~/.config/kq/queries/` - User queries
3. Bundled examples

### Query Format

Create YAML files in `~/.config/kq/queries/`:

```yaml
# ~/.config/kq/queries/myqueries.yaml
name: myqueries
description: My custom queries

queries:
  - name: recent
    description: Get recent records
    safety: safe
    parameters:
      - name: table
        description: Table name
        required: true
      - name: hours
        description: Hours to look back
        default: "24"
    query: |
      {table}
      | where Timestamp > ago({hours}h)
      | order by Timestamp desc
      | take 100
    example: "MyTable 24"
```

Then run:

```bash
kq list                        # Shows myqueries.recent
kq show myqueries.recent       # Show details
kq run myqueries.recent Events # Run with parameters
```

## Output Formats

```bash
kq "MyTable | take 5" -f table    # Default - human readable
kq "MyTable | take 5" -f json     # JSON array
kq "MyTable | take 5" -f csv      # CSV
```

## Authentication

Supports (in priority order):

1. **Service Principal** - Set `AZURE_CLIENT_ID`, `AZURE_TENANT_ID`, and `AZURE_CLIENT_SECRET`
   or `AZURE_CLIENT_CERTIFICATE_PATH`. Use this for cron, CI and agents: put the
   values in a secrets manager and pass them in the environment, never in a file
   in the repo.
2. **Azure CLI** - Run `az login` first
3. **Device Code** - Interactive browser login (tokens cached ~90 days)

Unattended runs never wait for a device code. With no service principal, no
`az` login and no saved device-code login, `kq` exits with an error when there is
no terminal (or `KQ_NO_PROMPT=1` is set).

## Query Safety

Queries have a `safety` level:

- `safe` - Queries with proper time/scope filtering
- `caution` - May scan significant data, use carefully
- `dangerous` - Can scan entire tables, requires explicit filtering

Always filter by time first:

```kql
// Good - filters first, cheap
MyTable | where Timestamp > ago(1d) | where Category == 'Error'

// Bad - scans everything, expensive
MyTable | where Category == 'Error'
```

## Why kq?

**Why not the web UI?** It's excellent for exploring, and a dead end for
everything after that. You can't pipe a result into a script, diff it, commit
it, or run it from cron.

**Why not `az kusto`?** That's the control-plane CLI — it creates and manages
clusters and databases. Actually running a query from your shell means
hand-rolling `az rest` calls against the cluster's query endpoint and parsing
the raw JSON yourself.

`kq` is the piece in between: the everyday "run a query, do something with the
answer" tool.

- **Pipeable** — `-f json` straight into `jq`, `-f csv` straight into a
  spreadsheet.
- **Reusable** — parameterized queries in YAML, run by name:
  `kq run ops.errors checkout 6`.
- **Versionable** — query libraries live in git next to the code they describe
  and are shared by the whole team, instead of in one person's browser tabs.
- **Portable** — the same query runs against dev, staging and prod by swapping
  `--cluster`.
- **Yours** — personal queries in `~/.config/kq/queries/` are never overwritten
  by an update.
- **Agent-friendly** — deterministic, parseable output that works well with
  Claude Code, Copilot and friends.

## Development

```bash
git clone https://github.com/cptfinch/kq.git
cd kq
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"

pytest            # run tests
ruff check .      # lint
python -m build   # build sdist + wheel
```

CI runs lint + tests across Python 3.10–3.15 on every push and pull request.

### Releasing

Releases publish to PyPI automatically via
[Trusted Publishing](https://docs.pypi.org/trusted-publishers/) (OIDC — no
tokens stored in the repo). To cut a release:

1. Bump `__version__` in `src/kq/__init__.py` and update `CHANGELOG.md`.
2. Tag and push: `git tag v1.2.3 && git push origin v1.2.3`.

The `release.yml` workflow builds the artifacts and publishes them. This
requires a one-time PyPI setup: configure `kql-cli`'s trusted publisher to point
at this repository, workflow `release.yml`, environment `pypi`.

## License

MIT — see [LICENSE](https://github.com/cptfinch/kq/blob/main/LICENSE).
