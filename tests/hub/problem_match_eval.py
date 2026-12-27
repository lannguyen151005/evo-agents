"""Measures who is right about "the same problem" on labelled cases: a word-overlap baseline, or the answers of a
model to a blind prompt. Run ``python -m tests.hub.problem_match_eval --help``."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import unicodedata
from pathlib import Path

CASES = Path(__file__).parents[1] / "fixtures" / "problem_match" / "cases.json"
SIMILAR_AT = 0.35
SUFFIXES = ("ing", "ed", "s")
STOP_WORDS = frozenset(
    "a an and are as at be but by can cannot do does don for from has have i in is it its my no not of on once one "
    "or our so still that the their them they this to was we when with".split()
)
DEFINITION = (
    "The same problem is the same people, the same pain and the same moment, so that one fix answers both. "
    "A solved or dropped problem can still be the one."
)


def _stem(word: str) -> str:
    for suffix in SUFFIXES:
        if word.endswith(suffix) and len(word) - len(suffix) >= 3:
            word = word[: -len(suffix)]
            if suffix != "s" and len(word) > 3 and word[-1] == word[-2] and word[-1] in "bdgmnprt":
                word = word[:-1]
            break
    return word[:-1] if len(word) > 3 and word.endswith("e") else word


def words(text: str) -> set[str]:
    folded = "".join(c for c in unicodedata.normalize("NFKD", text.casefold()) if not unicodedata.combining(c))
    found = re.findall(r"[^\W_]+", folded.replace("\u0111", "d"))
    return {_stem(word) for word in found if len(word) > 1 and word not in STOP_WORDS}


def _words_of(problem: dict) -> set[str]:
    return words(f"{problem['statement']} {problem['who']} {problem['when']}")


def by_words(case: dict, known: list[dict], threshold: float = SIMILAR_AT) -> list[str]:
    held = [(problem, _words_of(problem)) for problem in known]

    def weight(word: str) -> float:
        return (math.log((len(held) + 1) / (1 + sum(word in said for _, said in held))) + 1) ** 2

    def length(said: set[str]) -> float:
        return math.sqrt(sum(map(weight, said)))

    said, named = _words_of(case), words(case["statement"])
    scored = [
        (sum(map(weight, said & other)) / (length(said) * length(other)), problem["code"])
        for problem, other in held
        if named & words(problem["statement"])
    ]
    return [code for score, code in sorted(scored, reverse=True) if score >= threshold][:3]


def load() -> dict:
    return json.loads(CASES.read_text(encoding="utf-8"))


def score(split: str, answer) -> dict:
    cases = [case for case in load()["cases"] if case["split"] == split]
    result = {"duplicates": 0, "found": 0, "others": 0, "false": 0, "wrong": []}
    for case in cases:
        codes = answer(case)
        if case["expect"]:
            result["duplicates"] += 1
            right = case["expect"] in codes
            result["found"] += right
        else:
            result["others"] += 1
            right = not codes
            result["false"] += not right
        if not right:
            result["wrong"].append((case["id"], case["statement"], case["expect"], codes))
    return result


def prompt() -> str:
    data = load()
    shuffled = sorted(data["cases"], key=lambda case: hashlib.sha256(str(case["id"]).encode()).hexdigest())
    hidden = [{key: case[key] for key in ("id", "statement", "who", "when")} for case in shuffled]
    return "\n".join(
        [
            DEFINITION,
            "For each new report, name the known problem it is, or null when it is none of them.",
            'Answer with JSON alone: {"<id>": "P-n" or null}.',
            f"Known problems: {json.dumps(data['problems'])}",
            f"New reports: {json.dumps(hidden)}",
        ]
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prompt", action="store_true", help="print the blind prompt for a fresh model session")
    parser.add_argument("--answers", type=Path, help="score the JSON a model answered to that prompt")
    args = parser.parse_args()
    if args.prompt:
        print(prompt())
        return
    known = load()["problems"]
    if args.answers:
        answers = json.loads(args.answers.read_text(encoding="utf-8"))
        missing = [case["id"] for case in load()["cases"] if str(case["id"]) not in answers]
        if missing:
            parser.error(f"no answer for cases {missing}")

        def answer(case: dict) -> list[str]:
            code = answers[str(case["id"])]
            return [code] if code else []
    else:

        def answer(case: dict) -> list[str]:
            return by_words(case, known)

    for split in ("dev", "holdout"):
        result = score(split, answer)
        print(f"{split}: found {result['found']}/{result['duplicates']} duplicates, ", end="")
        print(f"false match on {result['false']}/{result['others']} different problems")
        for number, statement, expect, codes in result["wrong"]:
            print(f"  #{number} {statement!r}: expected {expect}, got {codes}")


if __name__ == "__main__":
    main()
