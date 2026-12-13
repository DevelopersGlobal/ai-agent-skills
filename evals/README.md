# Agent evals

Repeatable checks of the agent personas in [`agents/`](../agents/): a few inputs with a planted problem each, plus one clean input per agent, and a script that asks a model to act as each persona and scores what it reports.

## What is in here

| Agent | Cases |
| --- | --- |
| [code-reviewer](../agents/code-reviewer.md) | An off-by-one offset, a mutable default argument, a discarded `str.strip()` result, and a clean rename |
| [security-auditor](../agents/security-auditor.md) | A hardcoded API key, SQL built with an f-string, a path traversal in a download handler, and a clean parameterized query |
| [test-engineer](../agents/test-engineer.md) | An untested `average()` that divides by `len()`, a test with no assertion, a test that reads the real clock, and a function with good tests |

Each case is a JSON file in `cases/<agent>/`:

```json
{
  "id": "sql-injection",
  "task": "Audit this change for security problems.",
  "input": "```python ... ```",
  "expected": [
    {"id": "sql-injection", "description": "...", "match": ["sql injection", "inject", "parameteri[sz]ed", "placeholder"]}
  ]
}
```

A clean case has `"expected": []`.

## Scoring

The script sends the persona file (without its front matter) as the system prompt and the case's task and input as the user message, and asks the model to put each problem on its own line starting with `FINDING:`.

- An expected finding is **found** when one of its `match` patterns (case-insensitive regular expressions) matches one of those lines.
- A `FINDING:` line that matches no expected finding counts as a **false positive**. Every finding on a clean case is one.

The patterns only recognize wording, so a found finding can be described wrongly and a correct one in unexpected words is missed. False positives include extra concerns that may be fair for real code but are not what the case plants, such as missing authorization checks in a snippet that shows none. The full answers are in the JSON written with `--out`, so a score can be checked by reading them.

## Run it

The script calls `POST <base-url>/chat/completions` with `model`, `messages`, `temperature: 0` and `seed: 0`, so it works with an endpoint that accepts that request, such as [Ollama](https://ollama.com)'s OpenAI-compatible API. With Ollama running locally:

```bash
ollama pull qwen3:8b
python3 evals/run.py --model qwen3:8b --out results.json
```

For a hosted API, pass `--base-url` and the name of the environment variable that holds the key, for example `--base-url https://api.openai.com/v1 --api-key-env OPENAI_API_KEY`. `--agent code-reviewer` runs one agent. The script needs only the Python standard library; it stops with the case and endpoint named if a request fails, or an answer comes back empty, cut off or without a `FINDING:` line.

It prints one line per case and a table like the one below.

## Results

| Model | Run date | Agent | Expected findings found | False positives |
| --- | --- | --- | --- | --- |
| qwen3:8b (Ollama) | 2026-11-30 | code-reviewer | 3/3 | 6 |
| qwen3:8b (Ollama) | 2026-11-30 | security-auditor | 3/3 | 5 |
| qwen3:8b (Ollama) | 2026-11-30 | test-engineer | 3/3 | 13 |

A score reflects this model on these twelve inputs, not the persona in general. The model was `qwen3:8b` (digest `500a1f067a9f`) on Ollama 0.40.18. Most false positives are extra concerns the cases do not list, such as missing authorization checks in the security snippets and, for test-engineer, tests for non-numeric or `None` inputs, negative numbers and vaguer test names; none of the three clean inputs drew a finding. Two of code-reviewer's six restate the planted problem in words the patterns do not catch ("the `name.strip()` line is a no-op", "the calculation adds 1"), so the count is not only noise. Two clock patterns (`not deterministic`, `(current|system) time`) were added after reading this model's answers. Three runs on the same Mac gave the same answer for every case whose input did not change; other hardware or Ollama versions may answer differently. Add a row by running the script with another model.
