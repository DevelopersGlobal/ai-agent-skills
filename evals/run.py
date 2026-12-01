#!/usr/bin/env python3
"""Run the agent persona evals against a chat model and print per-agent scores.

Each case in evals/cases/<agent>/ gives the persona (agents/<agent>.md) a task and
an input, and lists the findings a good answer must contain, each with patterns
that recognize it. The model is asked to put every finding on its own line
starting with "FINDING:". An expected finding counts as found when one of its
patterns matches one of those lines; a finding line that matches no expected
finding counts as a false positive. Cases with no expected findings are clean
inputs, where every finding is a false positive.

The model is any endpoint that accepts an OpenAI-style chat completions request,
for example a local Ollama:

    python3 evals/run.py --model qwen3:8b --base-url http://localhost:11434/v1

Uses only the Python standard library.
"""

import argparse
import datetime
import json
import os
import pathlib
import re
import sys
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
CASES = ROOT / "evals" / "cases"
INSTRUCTION = (
    "\n\nAnswer in plain text. Put every problem you find on its own line that starts "
    "with 'FINDING:'. If you find no problems, write the single line 'FINDING: none'."
)


def load_cases(agents):
    cases = []
    for path in sorted(CASES.glob("*/*.json")):
        agent = path.parent.name
        if agents and agent not in agents:
            continue
        case = json.loads(path.read_text(encoding="utf-8"))
        case["agent"] = agent
        cases.append(case)
    return cases


def persona(agent):
    text = (ROOT / "agents" / f"{agent}.md").read_text(encoding="utf-8")
    # Drop the front matter; the rest is the prompt the persona is written as.
    return re.sub(r"\A---\n.*?\n---\n", "", text, flags=re.S).strip()


def ask(base_url, model, api_key, system, user, timeout):
    body = json.dumps({
        "model": model,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        "temperature": 0,
        "seed": 0,
    }).encode()
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    request = urllib.request.Request(f"{base_url.rstrip('/')}/chat/completions", body, headers)
    with urllib.request.urlopen(request, timeout=timeout) as response:
        reply = json.load(response)
    choice = reply["choices"][0]
    # Reasoning models may return their thinking inline; only the answer is scored.
    text = re.sub(r"<think>.*?</think>", "", choice["message"].get("content") or "", flags=re.S)
    # An empty or cut-off answer would score like a clean one, so it is an error.
    if choice.get("finish_reason") == "length" or not text.strip():
        raise ValueError(f"empty or cut-off answer (finish_reason={choice.get('finish_reason')!r})")
    return text


def findings(answer):
    lines = [m.group(1).strip() for m in re.finditer(r"^[^\w\n]*FINDING:[ \t]*(.*)$", answer, re.M | re.I)]
    # An answer must list findings or say "FINDING: none"; anything else (a refusal,
    # empty markers) would otherwise score like a clean answer.
    if not any(lines):
        raise ValueError("answer has no FINDING lines")
    # "none" may come wrapped in Markdown emphasis, such as **FINDING: none**.
    return [line for line in lines if line and line.strip(" .*_`").lower() != "none"]


def score(case, found_lines):
    hits, used = [], set()
    for expected in case["expected"]:
        patterns = [re.compile(p, re.I) for p in expected["match"]]
        matched = [i for i, line in enumerate(found_lines) if any(p.search(line) for p in patterns)]
        hits.append({"id": expected["id"], "found": bool(matched)})
        used.update(matched)
    false_positives = [line for i, line in enumerate(found_lines) if i not in used]
    return hits, false_positives


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--model", required=True, help="model name as the endpoint knows it")
    parser.add_argument("--base-url", default="http://localhost:11434/v1", help="OpenAI-compatible API root")
    parser.add_argument("--api-key-env", help="name of the environment variable that holds the API key")
    parser.add_argument("--agent", action="append", help="run only this agent (repeatable)")
    parser.add_argument("--timeout", type=int, default=600, help="seconds per request")
    parser.add_argument("--out", help="write the full results as JSON here")
    args = parser.parse_args()
    api_key = os.environ.get(args.api_key_env, "") if args.api_key_env else ""

    cases = load_cases(set(args.agent or []))
    if not cases:
        sys.exit("No cases found.")
    results = []
    for case in cases:
        try:
            answer = ask(args.base_url, args.model, api_key, persona(case["agent"]),
                         f"{case['task']}\n\n{case['input']}{INSTRUCTION}", args.timeout)
            found_lines = findings(answer)
        except Exception as error:  # any failure stops the run with its context
            sys.exit(f"{case['agent']}/{case['id']} ({args.base_url}): {error}")
        hits, false_positives = score(case, found_lines)
        results.append({"agent": case["agent"], "case": case["id"], "expected": hits,
                        "false_positives": false_positives, "answer": answer})
        status = ", ".join(f"{h['id']}={'found' if h['found'] else 'missed'}" for h in hits) or "clean input"
        print(f"{case['agent']}/{case['id']}: {status}; false positives: {len(false_positives)}", file=sys.stderr)

    date = datetime.date.today().isoformat()
    print(f"\nModel: {args.model}   Date: {date}\n")
    print("| Agent | Cases | Expected findings found | False positives |")
    print("| --- | --- | --- | --- |")
    for agent in sorted({r["agent"] for r in results}):
        rows = [r for r in results if r["agent"] == agent]
        found = sum(h["found"] for r in rows for h in r["expected"])
        total = sum(len(r["expected"]) for r in rows)
        fps = sum(len(r["false_positives"]) for r in rows)
        print(f"| {agent} | {len(rows)} | {found}/{total} | {fps} |")
    if args.out:
        pathlib.Path(args.out).write_text(json.dumps({"model": args.model, "date": date, "results": results},
                                                     indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
