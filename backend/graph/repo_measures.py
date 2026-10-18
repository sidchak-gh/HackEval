"""Code repository evaluation.

75% of the score is measured by tools (no AI):
  Originality 20 - duplicated code (jscpd)
  Code quality 25 - complexity and function length (lizard, 20+ languages), lint (ruff, Python only)
  Structure 15   - README quality, dependency file, tests, CI, Docker
  Commit activity 15 - commits during the event, number of commits, number of contributors
25% comes from ONE Gemini call that reads the key source files and rates logic,
relevance and style. Two more calls write the mentor review and code suggestions.
"""
import json
import os
import re
import sys
from datetime import date, datetime, timedelta, timezone
from typing import Any

import git
import lizard
from fastapi import HTTPException

from graph.github import (
    MARKUP,
    LOW_VALUE_FILE,
    TEST_DIRS,
    TEST_FILE,
    _language,
    _walk,
    analyze_structure,
    clone_repo,
    get_code_chunks,
    plagiarism_score,
    run_shell,
    safe_rmtree,
)
from utils.llm import LLM_MODEL, llm_client
from utils.scoring import check, clamp, combine, scale

MEASURED_WEIGHT = 0.75
MAX_ANALYSED_FILES = 400
MAX_FILE_BYTES = 300_000


# --------------------------------------------------------------------- files

def source_files(repo: str) -> tuple[list[str], list[str]]:
    """(source files, test files) written by the team: no markup, dependencies, builds or configs."""
    sources, tests = [], []
    for root, rel, _, files in _walk(repo):
        in_test_dir = bool(set(rel.lower().split("/")) & TEST_DIRS)
        for file in files:
            lang = _language(file)
            if not lang or lang in MARKUP or LOW_VALUE_FILE.search(file):
                continue
            full = os.path.join(root, file)
            try:
                if os.path.getsize(full) > MAX_FILE_BYTES:
                    continue
            except OSError:
                continue
            (tests if in_test_dir or TEST_FILE.search(file) else sources).append(full)
    return sources, tests


# ------------------------------------------------------------- code quality

def lizard_metrics(files: list[str]) -> dict[str, Any]:
    """Cyclomatic complexity and function length across all supported languages."""
    functions, nloc, python_nloc = [], 0, 0
    for path in files[:MAX_ANALYSED_FILES]:
        try:
            info = lizard.analyze_file(path)
        except Exception:  # unsupported or unparsable file
            continue
        nloc += info.nloc
        if path.endswith(".py"):
            python_nloc += info.nloc
        functions.extend(info.function_list)
    if not functions:
        return {"functions": 0, "nloc": nloc, "python_nloc": python_nloc}
    ccn = [f.cyclomatic_complexity for f in functions]
    return {
        "functions": len(functions),
        "nloc": nloc,
        "python_nloc": python_nloc,
        "avg_complexity": round(sum(ccn) / len(ccn), 2),
        "complex_share": round(sum(1 for c in ccn if c > 10) / len(ccn), 3),
        "long_share": round(sum(1 for f in functions if f.nloc > 60) / len(functions), 3),
        "worst": [
            {"name": f.name, "file": os.path.basename(f.filename), "complexity": f.cyclomatic_complexity}
            for f in sorted(functions, key=lambda f: -f.cyclomatic_complexity)[:5]
            if f.cyclomatic_complexity > 10
        ],
    }


def ruff_issues(repo: str) -> int | None:
    """Number of ruff findings (default rules, the repo's own config ignored), or None if ruff failed."""
    out = run_shell(
        [sys.executable, "-m", "ruff", "check", repo, "--isolated", "--output-format", "json", "--exit-zero",
         "--no-cache", "--extend-exclude", "node_modules,venv,.venv,env,build,dist,migrations"],
        timeout=60,
    )
    try:
        return len(json.loads(out))
    except (ValueError, TypeError):
        return None


# ---------------------------------------------------------------- structure

def readme_quality(repo: str) -> tuple[float, str]:
    names = [f for f in os.listdir(repo) if f.lower().startswith("readme") and os.path.isfile(os.path.join(repo, f))]
    if not names:
        return 0.0, "no README"
    with open(os.path.join(repo, names[0]), encoding="utf-8", errors="replace") as fh:
        text = fh.read()
    lower = text.lower()
    parts = {
        "a description": len(text.strip()) >= 500,
        "setup steps": bool(re.search(r"install|setup|getting started|prerequisite|npm i|pip install", lower)),
        "how to run/use": bool(re.search(r"\busage|how to (run|use)|npm (run )?start|python \S+\.py|run the", lower)),
        "screenshots or demo": bool(re.search(r"!\[|<img|\.png|\.gif|\.jpg|demo|youtu", lower)),
    }
    score = 30 + 20 * parts["a description"] + 20 * parts["setup steps"] + 15 * parts["how to run/use"] \
        + 15 * parts["screenshots or demo"]
    have = [k for k, v in parts.items() if v]
    missing = [k for k, v in parts.items() if not v]
    detail = "has " + (", ".join(have) if have else "only a title")
    if missing:
        detail += "; missing " + ", ".join(missing)
    return float(score), detail


# ---------------------------------------------------------- commit activity

def _day(value: Any) -> date | None:
    try:
        return date.fromisoformat(str(value)[:10])
    except (TypeError, ValueError):
        return None


def event_window(event: dict) -> tuple[datetime, datetime] | None:
    """From the registration deadline (minus a day for time zones) to 2 days after the event day."""
    start = _day(event.get("registrationDeadline")) or _day(event.get("date"))
    end = _day(event.get("date")) or start
    if not start:
        return None
    start, end = min(start, end), max(start, end)
    return (
        datetime.combine(start - timedelta(days=1), datetime.min.time(), timezone.utc),
        datetime.combine(end + timedelta(days=3), datetime.min.time(), timezone.utc),
    )


def commit_history(repo_path: str, window: tuple[datetime, datetime] | None) -> dict[str, Any]:
    try:
        # Close the repo afterwards: on Windows its helper processes keep the folder locked.
        with git.Repo(repo_path) as repo:
            rows = [
                (c.committed_datetime.astimezone(timezone.utc), (c.author.email or c.author.name or "").lower())
                for c in repo.iter_commits()
            ]
    except (git.GitCommandError, ValueError):
        return {"commits": 0}
    commits = rows
    times = [t for t, _ in rows]
    authors = {a for _, a in rows} - {""}
    out = {
        "commits": len(commits),
        "contributors": len(authors),
        "first": min(times).isoformat() if times else None,
        "last": max(times).isoformat() if times else None,
    }
    if window and times:
        start, end = window
        out.update(
            window_start=start.date().isoformat(),
            window_end=end.date().isoformat(),
            before=sum(1 for t in times if t < start),
            during=sum(1 for t in times if start <= t <= end),
            after=sum(1 for t in times if t > end),
        )
    return out


# ------------------------------------------------------------------ measure

def measure_repo(repo: str, structure: dict, plag: float, event: dict) -> tuple[list[dict], dict, list[str]]:
    sources, tests = source_files(repo)
    liz = lizard_metrics(sources)
    is_python = bool(liz.get("python_nloc"))
    issues = ruff_issues(repo) if is_python else None
    history = commit_history(repo, event_window(event))
    readme_score, readme_detail = readme_quality(repo)
    flags: list[str] = []

    checks = [check("Duplicated code", scale(plag, 40, 3), 20, f"{plag:.1f}% of the code is duplicated", "Originality")]

    # Code quality: 25 points, shared between complexity, function length and (Python) lint.
    if liz.get("functions"):
        w_cx, w_len, w_lint = (10, 7, 8) if is_python and issues is not None else (14, 11, 0)
        cx = 0.6 * scale(liz["avg_complexity"], 15, 4) + 0.4 * scale(liz["complex_share"], 0.3, 0.02)
        checks.append(check("Complexity", cx, w_cx,
                            f"average {liz['avg_complexity']} per function; "
                            f"{round(liz['complex_share'] * 100)}% of {liz['functions']} functions are very complex",
                            "Code quality"))
        checks.append(check("Function length", scale(liz["long_share"], 0.3, 0.03), w_len,
                            f"{round(liz['long_share'] * 100)}% of functions are over 60 lines", "Code quality"))
        if w_lint:
            per_kloc = issues / max(liz["python_nloc"], 1) * 1000
            checks.append(check("Python lint (ruff)", scale(per_kloc, 40, 2), w_lint,
                                f"{issues} issues, {per_kloc:.1f} per 1,000 lines", "Code quality"))
        if liz["complex_share"] > 0.2:
            flags.append(f"{round(liz['complex_share'] * 100)}% of functions are very complex (hard to read and test).")
    else:
        checks.append(check("Code analysis", None, 25, "no functions found to analyse", "Code quality"))

    # Structure: 15 points.
    test_ratio = len(tests) / max(len(sources), 1)
    checks += [
        check("README", readme_score, 5, readme_detail, "Structure"),
        check("Dependency file", 100.0 if structure.get("has_requirements") else 0.0, 3,
              "found" if structure.get("has_requirements") else "none (package.json, requirements.txt...)", "Structure"),
        check("Tests", scale(test_ratio, 0, 0.15), 4,
              f"{len(tests)} test file{'s' if len(tests) != 1 else ''} for {len(sources)} source files", "Structure"),
        check("CI", 100.0 if structure.get("has_github_actions") else 0.0, 1.5,
              "GitHub Actions found" if structure.get("has_github_actions") else "none", "Structure"),
        check("Docker", 100.0 if structure.get("has_dockerfile") else 0.0, 1.5,
              "found" if structure.get("has_dockerfile") else "none", "Structure"),
    ]
    if not tests:
        flags.append("No automated tests found.")

    # Commit activity: 15 points.
    n = history.get("commits", 0)
    if n:
        if "during" in history:
            share = history["during"] / n
            checks.append(check("Built during the event", scale(share, 0.2, 0.8), 7.5,
                                f"{history['during']} of {n} commits between {history['window_start']} "
                                f"and {history['window_end']}", "Commit activity"))
            if n >= 3 and history["before"] / n > 0.5:
                flags.append(f"Most commits ({history['before']} of {n}) were made before the event started: "
                             "the project may have been built beforehand.")
            if history["after"] / n > 0.3:
                flags.append(f"{history['after']} of {n} commits were made after the event ended.")
        checks.append(check("Number of commits", scale(n, 1, 15), 4.5, f"{n} commit{'s' if n != 1 else ''}",
                            "Commit activity"))
        people = history.get("contributors", 0)
        checks.append(check("Contributors", {0: 0, 1: 40, 2: 75}.get(people, 100), 3,
                            f"{people} contributor{'s' if people != 1 else ''}", "Commit activity"))
        if n <= 2:
            flags.append(f"Only {n} commit{'s' if n != 1 else ''}: the code was uploaded in one go, "
                         "so how it was built can't be checked.")
    if plag >= 25:
        flags.append(f"High code duplication ({plag:.0f}%).")

    raw = {
        "source_files": len(sources),
        "test_files": len(tests),
        "lizard": liz,
        "ruff_issues": issues,
        "history": history,
    }
    return checks, raw, flags


def risk_from(flags: list[str], plag: float) -> float:
    """0-100 summary of the warning signs; shown next to the score, not part of it."""
    risk = len(flags) * 15 + plag * 0.5
    if any("before the event" in f for f in flags):
        risk += 25
    return round(clamp(risk), 2)


# ------------------------------------------------------------------ AI review

AI_PROMPT = """You are reviewing a hackathon team's code. Tools already measured complexity,
duplication, tests, structure and commit history, so judge ONLY these, each 0-100,
for the project as a whole (the project is mainly {language}; use its conventions):
- logic: is the code correct and sensibly built for what it does?
- relevance: how well does the code implement a project that fits the event below?
- style: naming, readability and organisation of the code.

Return ONLY JSON: {{"logic": <0-100>, "relevance": <0-100>, "style": <0-100>,
 "notes": [<up to 5 short observations, each naming the file>]}}

EVENT: {event}

FILES:
{files}
"""


async def ai_code_review(event: str, chunks: list[str], language: str | None) -> dict:
    if not chunks:
        return {"logic": None, "relevance": None, "style": None, "notes": ["No source files to review."]}
    prompt = AI_PROMPT.format(language=language or "unknown", event=event, files="\n\n".join(chunks))
    for _ in range(2):
        res = await llm_client.chat.completions.create(
            model=LLM_MODEL,
            temperature=0,
            response_format={"type": "json_object"},
            messages=[{"role": "user", "content": prompt}],
        )
        try:
            data = json.loads(res.choices[0].message.content or "")
            for key in ("logic", "relevance", "style"):
                data[key] = clamp(float(data[key]))
            data["notes"] = [str(n) for n in (data.get("notes") or [])][:5]
            return data
        except (ValueError, KeyError, TypeError):
            continue
    raise HTTPException(502, "The AI code review came back unreadable. Submit the repository again.")


# ----------------------------------------------------------------- pipeline

def analyse_repo_blocking(url: str, event: dict) -> tuple[str, list[str], dict, float, list[dict], dict, list[str]]:
    """Clone and run every tool (blocking; run it in a thread).

    Returns (repo_path, chunks, structure, duplicated %, checks, raw measures, flags).
    The caller deletes repo_path.
    """
    repo = clone_repo(url)
    try:
        structure = analyze_structure(repo)
        chunks = get_code_chunks(repo)
        plag = plagiarism_score(repo)
        checks, raw, flags = measure_repo(repo, structure, plag, event)
        return repo, chunks, structure, plag, checks, raw, flags
    except Exception:
        safe_rmtree(repo)
        raise


def build_scoring(checks: list[dict], ai: dict, flags: list[str]) -> dict:
    parts = [
        {"label": "Logic", "score": ai.get("logic")},
        {"label": "Relevance to the event", "score": ai.get("relevance")},
        {"label": "Style", "score": ai.get("style")},
    ]
    return combine(checks, parts, MEASURED_WEIGHT, flags)

