# QueryProof

An AI agent that finds why a PostgreSQL query is slow, suggests a fix, and **proves the fix on a copy of the database**
before a person approves it.

**[Try the online demo](https://kaushikharsh.github.io/queryproof/)**: real runs played back in your browser, with nothing to install.

New here? Read the [guide](docs/guide.md): what it does, how it works, how it stays safe, and measured results.

## Install

You need Docker (or OrbStack), Python 3.12 or newer, Node.js 22 or newer, and a free [Gemini API key](https://aistudio.google.com/apikey).

```bash
docker compose up -d --wait
python3.12 -m venv .venv && .venv/bin/pip install -e '.[dev]'
cp .env.example .env
npm --prefix web install && npm --prefix web run build
```

Open `.env` and paste your key after `GOOGLE_API_KEY=`. Then create the sample shop and load the PostgreSQL docs:

```bash
.venv/bin/python -m queryproof.setup_db
.venv/bin/python -m queryproof.load_docs
```

Loading takes several minutes on the free tier, which limits requests per minute. If it stops, run it again: it carries on
where it left off.

## Try it

```bash
.venv/bin/python -m queryproof.web
```

Open <http://localhost:8000>. The **Documentation** page there explains the workflow and architecture.

No key? Skip the key and `load_docs`, and use demo mode. The suggestions are scripted; the tests and timings are real:

```bash
QP_MODEL=demo .venv/bin/python -m queryproof.web
```

## Use it from Claude

`python -m queryproof.mcp_server` is an MCP server, so AI tools can investigate queries and test fixes. Only you can approve one,
on the website. See **Use it from Claude** in the [guide](docs/guide.md#use-it-from-claude).

## Tests

```bash
.venv/bin/pytest
npm --prefix web test
```

The Python tests need the database running, but no AI key. They use a scripted model and a real PostgreSQL, and run on GitHub after
every change. The [guide](docs/guide.md#how-it-is-tested) lists what they cover.

## Status

The agent, proof, document search, website, MCP server, scoring and attack tests work. On 20 queries kept aside for the final score,
run three times, the agent fixed 47 of 51 slow-query attempts, against 29 of 51 for the same model alone. See
[measured results](docs/guide.md#measured-results).
