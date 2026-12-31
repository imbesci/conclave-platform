# Working in conclave-platform

How Conclave runs: the local stack, AWS, and the page for looking into runs. How it works is in the [README](README.md); this file is how to write code here.

## The rules

These rules are required for every change, whether a person or an agent makes it. Someone who has never seen this repo should find the right file from the folder names and understand it in one read.

**Files and folders**

- One file does one job, and its name says which. If you need "and" to describe it, split it.
- Aim for under 300 lines. Split a file before it reaches 500. Tests may be a little longer.
- Group by what the product does (`approvals/`, `documents/`), not by kind of code. When a folder has more than about 12 files, give the topics inside it folders of their own.
- Use plain, specific names. Never `utils`, `misc`, `common`, `helpers2`, `part1` or `new_`, and no abbreviation the product itself doesn't use.
- Import from the file that defines the thing. No re-export files and no compatibility aliases; when something moves, update every caller in the same change.

**Functions**

- One function is one step. Aim for under 40 lines, and split it before it reaches 100. `tests/house_rules` fails at 100. Tests are not counted.
- A long job reads as a short list of named steps. Return early instead of nesting.
- State that several steps need is one named object, not ten parameters that travel together.
- Name each shared shape once and import it. Don't write the same type out twice.

**Comments**

- Don't write comments. Make the name or the structure say it instead.
- The exceptions are lines a tool reads (`# noqa`, `# fmt: skip`, `# type: ignore`) and Terraform, Helm, Docker and other configuration files.

**Changes**

- Tidying and changing behaviour are separate commits. A tidying commit changes no result, message, route, log event or stored value.
- Leave no dead code, unused options or commented-out lines.
- Fix the rule break you touch; don't copy it because the file next door does it.
- When a file moves or is renamed, correct the README and this file in the same change.

## Where things go

| Path | What belongs there |
| --- | --- |
| `local/stack.py` | The command that starts and stops everything on one machine. It only reads the arguments |
| `local/local_stack/` | What that command does, one topic per file |
| `observability/` | The page for looking into runs: its server |
| `observability/plinko/` | Turning traces into the picture of a run |
| `observability/web/` | The page itself, plain JavaScript modules without a build step |
| `terraform/`, `cluster/` | AWS |
| `scripts/` | Setting up databases and secrets |
| `e2e/`, `load/` | Tests against a running stack |
| `tests/` | Tests that need nothing running |

## Python

- Python 3.12, `ruff` with 110 columns. Type every function's parameters and result.
- A check raises one refusal exception that carries the reason. Don't pass error tuples around.
- Docstrings are allowed only where they earn their place: on a module or function whose purpose the name can't carry, and wherever a framework shows them (API descriptions, tool descriptions, command help). They are part of the program there, so changing one changes behaviour.

## The page for looking into runs

- One module per part of the page, kebab-case, in the folder of that part (`board/`, `runs/`, `inspector/`).
- `styles.css` is only an ordered list of `@import` lines. **The order decides which rule wins**, so never sort it.
- Everything it shows passes through `scrubbing.py`. It never writes to a Conclave database.

## Rules of this repo

- Terraform and Helm files keep comments that say why a value is what it is. Run `terraform fmt`.
- No secret goes in this repo, in a log or in a command's arguments.
- A change to a service's settings changes `local/local_stack/services.py` and `terraform/` together.

## Tests

- `tests/test_<topic>.py` needs no running stack. What does goes in `e2e/`.
- A test passes alone and in any order.

## Before you say it is done

```bash
uv sync --all-groups
uv run --no-sync ruff check .
uv run --no-sync ruff format --check .
uv run --no-sync pytest
terraform -chdir=terraform fmt -check -recursive
terraform -chdir=terraform validate
```

All of it must pass. If something can't be run, say so.
