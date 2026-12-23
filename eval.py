"""Evaluate the RAG API against a small question set.

Usage (PowerShell):
    $env:API_URL = "https://<your-function-url>/"
    $env:API_KEY = "<your api key>"
    $env:TOP_K   = "5"          # optional, 1-10
    python eval.py eval_questions.json

Per question it records:
  passage hit  - the expected passage phrase appears in the retrieved chunks (and at which rank)
  answer hit   - at least half of the expected keywords appear in the answer
  refusal      - for unanswerable questions, the bot says it does not know
Failures are labelled as a retrieval miss (passage not retrieved) or a generation/grading
miss (passage retrieved but the answer did not contain the keywords).
"""
import json, os, re, sys, time, statistics
import urllib.request, urllib.error

URL = os.environ["API_URL"]
KEY = os.environ["API_KEY"]
TOP_K = int(os.environ.get("TOP_K", "5"))
REFUSAL_PHRASES = ["do not know", "don't know", "not in the context", "no information", "cannot find", "not mentioned"]


def norm(s):
    return re.sub(r"\s+", " ", (s or "").lower()).strip()


def call(question):
    req = urllib.request.Request(
        URL,
        data=json.dumps({"question": question, "top_k": TOP_K}).encode(),
        headers={"Content-Type": "application/json", "x-api-key": KEY},
        method="POST",
    )
    start = time.time()
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            data = json.loads(r.read())
    except urllib.error.HTTPError as e:
        data = {"error": "HTTP %d" % e.code}
    except Exception as e:
        data = {"error": repr(e)}
    return data, time.time() - start


def grade(case, data):
    answer = norm(data.get("answer"))
    passages = [norm(p.get("text")) for p in data.get("passages", [])]
    res = {"error": data.get("error")}

    if case.get("expected_doc") is None:
        res["type"] = "unanswerable"
        res["pass"] = any(p in answer for p in REFUSAL_PHRASES)
        res["failure"] = None if res["pass"] else "answered an unanswerable question"
        return res

    res["type"] = "answerable"
    phrase = norm(case.get("expected_passage", ""))
    rank = None
    if phrase:
        for i, text in enumerate(passages, 1):
            if phrase in text:
                rank = i
                break
    res["passage_rank"] = rank
    res["passage_hit"] = (rank is not None) if phrase else None

    kws = [norm(k) for k in case.get("keywords", [])]
    found = [k for k in kws if k in answer]
    res["keywords_found"] = "%d/%d" % (len(found), len(kws))
    res["answer_hit"] = (len(found) >= max(1, (len(kws) + 1) // 2)) if kws else None

    ok_passage = res["passage_hit"] is not False
    ok_answer = res["answer_hit"] is not False
    res["pass"] = bool(ok_passage and ok_answer and not data.get("error"))
    if data.get("error"):
        res["failure"] = "api error"
    elif not ok_passage:
        res["failure"] = "retrieval miss"
    elif not ok_answer:
        res["failure"] = "generation or grading miss"
    else:
        res["failure"] = None
    return res


def main(path):
    cases = json.load(open(path, encoding="utf-8"))
    rows, latencies, tokens_in, tokens_out = [], [], [], []
    for i, case in enumerate(cases, 1):
        data, secs = call(case["question"])
        res = grade(case, data)
        res.update(question=case["question"], seconds=round(secs, 1), answer=(data.get("answer") or "")[:300])
        usage = data.get("usage") or {}
        if usage.get("input_tokens") is not None:
            tokens_in.append(usage["input_tokens"])
            tokens_out.append(usage.get("output_tokens") or 0)
        rows.append(res)
        latencies.append(secs)
        print("[%d/%d] %s  %.1fs  %s%s" % (
            i, len(cases), "PASS" if res["pass"] else "FAIL", secs, case["question"],
            "" if res["pass"] else "   <- " + str(res.get("failure"))))
        time.sleep(1)

    ans = [r for r in rows if r["type"] == "answerable"]
    una = [r for r in rows if r["type"] == "unanswerable"]
    with_phrase = [r for r in ans if r["passage_hit"] is not None]
    pct = lambda n, d: ("%.0f%% (%d/%d)" % (100 * n / d, n, d)) if d else "n/a"

    lines = [
        "# Evaluation results (top-k = %d)" % TOP_K, "",
        "| Metric | Result |", "|---|---|",
        "| Questions | %d (%d answerable, %d unanswerable) |" % (len(rows), len(ans), len(una)),
        "| Correct passage retrieved | %s |" % pct(sum(1 for r in with_phrase if r["passage_hit"]), len(with_phrase)),
        "| Answer keyword hit rate | %s |" % pct(sum(1 for r in ans if r["answer_hit"]), len(ans)),
        "| Correct refusals | %s |" % pct(sum(1 for r in una if r["pass"]), len(una)),
        "| Overall pass | %s |" % pct(sum(1 for r in rows if r["pass"]), len(rows)),
        "| Median latency | %.1f s |" % statistics.median(latencies),
        "| Slowest request | %.1f s |" % max(latencies),
    ]
    if tokens_in:
        lines.append("| Avg tokens per request | %.0f in / %.0f out |" % (statistics.mean(tokens_in), statistics.mean(tokens_out)))
    lines += ["", "## Failures", ""]
    fails = [r for r in rows if not r["pass"]]
    if not fails:
        lines.append("None.")
    for r in fails:
        lines.append("- **%s** - %s (passage rank: %s, keywords: %s)" % (
            r["question"], r.get("failure"), r.get("passage_rank"), r.get("keywords_found")))
    open("eval_results.md", "w", encoding="utf-8").write("\n".join(lines) + "\n")
    open("eval_results.json", "w", encoding="utf-8").write(json.dumps(rows, indent=2))
    print("\n" + "\n".join(lines))
    print("\nSaved eval_results.md and eval_results.json")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "eval_questions.json")
