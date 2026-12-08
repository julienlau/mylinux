#!/usr/bin/env python3
"""Build realistic code-review conversations for AIPerf (custom dataset type multi_turn).

One session per llama.cpp commit (public repo, MIT): turn 1 holds the source files of the directories the commit
touches, at the parent commit, then the commit's diff and a review request (about --budget tokens, like pasting a
pull request and its context into a local assistant); turns 2-4 are short follow-ups whose answers are longer.
Token counts use the model's own vocabulary (llama.cpp's llama-tokenize on the GGUF; the `tokenizers` package
cannot read this tokenizer.json). The first session is the warmup session.

  build_review_sessions.py --repo ~/src/llama.cpp --gguf <model GGUF> --out review-sessions.jsonl
"""
import argparse, json, re, subprocess, tempfile
from pathlib import Path

TOKENIZE = Path.home() / "src/llama.cpp/build/bin/llama-tokenize"


class Tok:
    """Token count of a text with the model's vocabulary (llama-tokenize --show-count)."""
    def __init__(self, gguf):
        self.gguf = gguf

    def count(self, text):
        with tempfile.NamedTemporaryFile("w", suffix=".txt") as f:
            f.write(text); f.flush()
            out = subprocess.run([str(TOKENIZE), "-m", str(self.gguf), "-f", f.name, "--show-count", "--log-disable",
                                  "--ids", "--no-bos"], capture_output=True, text=True).stdout
        return int(re.search(r"Total number of tokens: (\d+)", out).group(1))

# warmup first, then the measured sessions; chosen from Oct-Nov 2026 commits that change 2 to 4 C/C++ files in
# core areas, with diffs of 40 to 330 lines (a typical pull request, not a mechanical rename)
COMMITS = ["c56be864f",   # ggml-backend : start a new split at an incompatible weight (warmup)
           "951d465f5",   # llama: move moe-cache code out of llama-graph
           "108f73adf",   # grammar : optimize matching with left factoring
           "d8c8cc4d9"]   # server : cancel MCP tool calls on client disconnect or timeout
SRC_EXT = (".c", ".cpp", ".h", ".hpp", ".cu", ".cuh")

TURNS = [  # (prompt after the context, output cap)
    ("You are reviewing a pull request to llama.cpp. Above are the source files of the directories it touches, at "
     "the base commit, followed by the diff. Review the change: list the real problems you find (correctness, memory, "
     "threading, performance, API), most severe first, each with the file, the code involved and why it is a "
     "problem. Do not restate the diff.", 1024),
    ("Take the most severe problem you listed. Show the corrected code for it as a minimal patch.", 768),
    ("Write a test that fails before your fix and passes after it, in the style of the project's existing tests.", 768),
    ("Write the review summary to post on the pull request: at most 6 bullet points.", 384),
]


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=True).stdout


def session(repo, tok, commit, budget):
    touched = [f for f in git(repo, "diff", "--name-only", f"{commit}^", commit).split() if f.endswith(SRC_EXT)]
    diff = git(repo, "show", "--format=commit %H%nSubject: %s%n", commit)
    dirs = sorted({str(Path(f).parent) for f in touched})
    base_files = git(repo, "ls-tree", "-r", "--name-only", f"{commit}^", *dirs).split()
    # touched files first (the reviewer needs them), then their directory neighbours, smallest first, to the budget
    others = sorted((f for f in base_files if f.endswith(SRC_EXT) and f not in touched),
                    key=lambda f: int(git(repo, "cat-file", "-s", f"{commit}^:{f}")))
    head = f"Pull request {commit}: diff below the files.\n\n"
    texts = [f"===== {f} =====\n{git(repo, 'show', f'{commit}^:{f}')}\n" for f in [t for t in touched if t in base_files] + others[:400]]
    # one exact count gives this code's characters per token; files are chosen on that estimate, the result is counted
    sample = "".join(texts)[:400_000]
    cpt = len(sample) / tok.count(sample)
    used = tok.count(head + diff + TURNS[0][0])
    parts = []
    for text in texts:
        n = len(text) / cpt
        if used + n > budget:
            if parts:
                break
            continue
        parts.append(text); used += n
    first = head + "".join(parts) + "===== diff =====\n" + diff + "\n" + TURNS[0][0]
    turns = [{"text": first, "output_length": TURNS[0][1]}] + [{"text": t, "output_length": o} for t, o in TURNS[1:]]
    return {"type": "multi_turn", "session_id": f"review-{commit}", "turns": turns}, tok.count(first), len(parts)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--repo", type=Path, required=True)
    ap.add_argument("--gguf", type=Path, required=True, help="model GGUF (its vocabulary counts the tokens)")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--budget", type=int, default=56000, help="tokens of the first turn")
    a = ap.parse_args()
    tok = Tok(a.gguf)
    with open(a.out, "w") as f:
        for c in COMMITS:
            s, n, nfiles = session(a.repo, tok, c, a.budget)
            f.write(json.dumps(s) + "\n")
            print(f"{s['session_id']}: first turn {n} tokens, {nfiles} files")


if __name__ == "__main__":
    main()
