"""Repository helpers: cloning, picking files for the AI review, structure checks,
duplicated-code measurement, the AI-written review and the PDF report.
The scoring itself lives in graph/repo_measures.py."""
import json
import os
import re
import shutil
import stat
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Dict, List

import git
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from utils.llm import LLM_MODEL, llm_client as llm

executor = ThreadPoolExecutor(max_workers=6)


def safe_rmtree(path: str):
    """Delete a cloned repo; never raises (a leftover temp folder mustn't fail an evaluation)."""
    if not path or not os.path.exists(path):
        return

    def rm(func, p, _):
        try:
            os.chmod(p, stat.S_IWRITE)
            func(p)
        except OSError:
            pass

    try:
        shutil.rmtree(path, onerror=rm)
    except OSError:
        pass


def run_shell(cmd: list, timeout=30) -> str:
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return out.stdout or ""
    except:
        return ""


def clone_repo(url: str) -> str:
    repo_path = tempfile.mkdtemp(prefix="repo_")
    safe_rmtree(repo_path)
    git.Repo.clone_from(url, repo_path).close()
    return repo_path


# Folders that hold dependencies, build output or tooling, never the team's own code.
IGNORED_DIRS = {
    ".git", "node_modules", "venv", ".venv", "env", "__pycache__", "dist", "build", "out",
    ".next", ".nuxt", ".svelte-kit", ".turbo", ".cache", "coverage", "vendor", "target",
    "bin", "obj", ".idea", ".vscode", ".gradle", "Pods", ".expo",
}

LANGUAGES = {
    ".py": "Python", ".js": "JavaScript", ".jsx": "JavaScript", ".mjs": "JavaScript", ".cjs": "JavaScript",
    ".ts": "TypeScript", ".tsx": "TypeScript", ".java": "Java", ".kt": "Kotlin", ".go": "Go",
    ".rs": "Rust", ".cpp": "C++", ".cc": "C++", ".c": "C", ".h": "C", ".cs": "C#", ".rb": "Ruby",
    ".php": "PHP", ".swift": "Swift", ".dart": "Dart", ".vue": "Vue", ".svelte": "Svelte",
    ".html": "HTML", ".css": "CSS", ".scss": "CSS",
}
MARKUP = {"HTML", "CSS"}

# Any one of these means the project declares its dependencies.
DEPENDENCY_FILES = {
    "requirements.txt", "pyproject.toml", "setup.py", "pipfile", "environment.yml",
    "package.json", "go.mod", "pom.xml", "build.gradle", "build.gradle.kts", "cargo.toml",
    "composer.json", "gemfile", "pubspec.yaml", "cmakelists.txt", "package.swift",
}
TEST_DIRS = {"test", "tests", "__tests__", "spec", "specs", "e2e", "cypress", "testing"}
TEST_FILE = re.compile(
    r"(^test_.*\.py$|_test\.(py|go)$|\.(test|spec)\.(js|jsx|ts|tsx|mjs)$|Tests?\.(java|kt|cs)$|_spec\.rb$)",
    re.I,
)
# Files that look like code but say little about the team's work.
LOW_VALUE_FILE = re.compile(
    r"(\.min\.(js|css)$|\.bundle\.js$|-lock\.json$|\.lock$|\.config\.(js|cjs|mjs|ts)$|"
    r"^(setupTests|reportWebVitals|serviceWorker|vite-env\.d)\.|\.d\.ts$|^eslint|^\.)",
    re.I,
)
CORE_DIRS = {"src", "app", "server", "api", "lib", "backend", "core", "services", "routes",
             "controllers", "models", "components", "pages", "utils", "hooks"}
MAX_REVIEW_FILES = 8
LINES_PER_FILE = 250


def _walk(repo: str):
    """os.walk over the team's own files, skipping dependency/build folders."""
    for root, dirs, files in os.walk(repo):
        rel = os.path.relpath(root, repo).replace("\\", "/")
        dirs[:] = [d for d in dirs if d not in IGNORED_DIRS]
        yield root, rel, dirs, files


def _language(file: str) -> str | None:
    return LANGUAGES.get(os.path.splitext(file)[1].lower())


def get_code_chunks(repo: str) -> List[str]:
    """The opening of the most informative source files (up to MAX_REVIEW_FILES), for the AI review.

    Real source files in folders like src/ or server/ come first, then other source
    files, then HTML/CSS. Tests, configs, lockfiles and minified files are skipped.
    """
    candidates = []
    for root, rel, _, files in _walk(repo):
        parts = set(rel.lower().split("/"))
        for file in files:
            lang = _language(file)
            if not lang or LOW_VALUE_FILE.search(file) or TEST_FILE.search(file) or parts & TEST_DIRS:
                continue
            full = os.path.join(root, file)
            try:
                size = os.path.getsize(full)
                if size < 200 or size > 300_000:  # empty stubs, or generated/bundled files
                    continue
            except OSError:
                continue
            tier = 2 if lang in MARKUP else (0 if parts & CORE_DIRS else 1)
            candidates.append((tier, -size, file if rel == "." else f"{rel}/{file}", full))

    # Take files from each top-level folder in turn (client/, server/...), best first,
    # so a two-part project isn't judged on one half.
    groups: Dict[str, list] = {}
    for item in sorted(candidates):
        groups.setdefault(item[2].split("/")[0] if "/" in item[2] else "", []).append(item)
    picked = []
    while len(picked) < MAX_REVIEW_FILES and any(groups.values()):
        for key in list(groups):
            if groups[key] and len(picked) < MAX_REVIEW_FILES:
                picked.append(groups[key].pop(0))
    picked.sort()

    chunks = []
    for _, _, rel_path, full in picked:
        try:
            with open(full, encoding="utf-8", errors="ignore") as fh:
                lines = fh.read().splitlines()[:LINES_PER_FILE]
        except OSError:
            continue
        chunks.append(f"# FILE: {rel_path}\n" + "\n".join(lines))
    return chunks


def analyze_structure(repo: str) -> Dict:
    out = {
        "has_readme": False,
        "has_requirements": False,  # any dependency manifest (package.json, requirements.txt, go.mod...)
        "has_tests": False,
        "has_dockerfile": False,
        "has_github_actions": False,
        "file_count": 0,
        "dir_count": 0,
        "languages": {},  # language -> number of files
        "primary_language": None,
    }
    counts: Dict[str, int] = {}

    for _root, rel, dirs, files in _walk(repo):
        out["dir_count"] += len(dirs)
        out["file_count"] += len(files)
        parts = set(rel.lower().split("/"))
        if parts & TEST_DIRS and files:
            out["has_tests"] = True
        if rel.replace("\\", "/").startswith(".github/workflows"):
            out["has_github_actions"] = True

        for file in files:
            name = file.lower()
            if name.startswith("readme"):
                out["has_readme"] = True
            if name in DEPENDENCY_FILES or name.endswith(".csproj"):
                out["has_requirements"] = True
            if name in ("dockerfile", "docker-compose.yml", "docker-compose.yaml", "compose.yml", "compose.yaml"):
                out["has_dockerfile"] = True
            if TEST_FILE.search(file):
                out["has_tests"] = True
            lang = _language(file)
            if lang:
                counts[lang] = counts.get(lang, 0) + 1

    out["languages"] = dict(sorted(counts.items(), key=lambda kv: -kv[1]))
    code_langs = {k: v for k, v in counts.items() if k not in MARKUP}
    if code_langs or counts:
        pool = code_langs or counts
        out["primary_language"] = max(pool, key=pool.get)
    return out


def plagiarism_score(repo: str) -> float:
    """Percentage of duplicated code, measured by jscpd (npm install -g jscpd)."""
    exe = shutil.which("jscpd")  # resolves jscpd.cmd on Windows
    if not exe:
        return 0.0
    out_dir = tempfile.mkdtemp(prefix="jscpd_")
    try:
        run_shell([exe, repo, "--reporters", "json", "--output", out_dir, "--silent",
                   "--ignore", "**/.git/**,**/node_modules/**,**/dist/**,**/build/**,**/*.min.js,**/vendor/**,**/venv/**"],
                  timeout=60)
        with open(os.path.join(out_dir, "jscpd-report.json"), encoding="utf-8") as f:
            return float(json.load(f)["statistics"]["total"]["percentage"])
    except (OSError, ValueError, KeyError):
        return 0.0
    finally:
        safe_rmtree(out_dir)


async def generate_markdown_mentor(desc: str, result: dict) -> str:
    system = (
        "You are a senior software architect.\n"
        "Return STRICT MARKDOWN in this structure:\n\n"
        "# <Project Title> – Code Review Analysis\n\n"
        "## Code Logic\n"
        "###  Problems\n"
        "- ...\n\n"
        "###  How to Fix\n"
        "- ...\n\n"
        "---\n\n"
        "## Code Quality\n"
        "###  Problems\n"
        "- ...\n\n"
        "###  How to Fix\n"
        "- ...\n\n"
        "---\n\n"
        "## Structure\n"
        "### Problems\n"
        "- ...\n\n"
        "###  How to Fix\n"
        "- ...\n\n"
        "---\n\n"
        "## Plagiarism\n"
        "###  Problems\n"
        "- ...\n\n"
        "###  How to Fix\n"
        "- ...\n\n"
        "---\n\n"
        "## Risk & Next Steps\n"
        "- Overall risk level\n"
        "- Concrete next actions\n\n"
        "---\n\n"
        "## Conclusion\n"
        "<final summary>\n"
    )

    system += (
        "\nRules:\n"
        "- The JSON holds tool measurements (measured_checks, warnings) and AI scores. "
        "Only state problems those support. Don't invent issues.\n"
        "- Recommend tools for the project's own language (`language`), "
        "e.g. ESLint/Jest for JavaScript, pytest/ruff for Python.\n"
        "- If a check scored well, you may mention it as a strength.\n"
    )
    user = f"Project: {desc}\nEvaluation JSON:\n{json.dumps(result, indent=2)}"

    res = await llm.chat.completions.create(
        model=LLM_MODEL,
        temperature=0,
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": user}
        ]
    )

    return res.choices[0].message.content


async def generate_rewrite_suggestions(desc: str, chunks: List[str], code_smells: Dict[str, Any]) -> str:
    focus = "\n\n".join(chunks[:3])

    system = (
        "You are a senior engineer. Suggest BETTER code, not theory.\n"
        "Output STRICT MARKDOWN:\n\n"
        "## AI-Powered Rewrite Suggestions\n\n"
        "### Area 1\n"
        "**Problem:** ...\n\n"
        "**Better Approach (pseudo / snippet):**\n"
        "```language\n"
        "// improved code idea\n"
        "```\n\n"
        "### Area 2\n"
        "**Problem:** ...\n"
        "**Better Approach:** ...\n"
        "\n"
        "Only give 2–4 focused rewrite suggestions based on smells + code.\n"
    )

    user = (
        f"Project: {desc}\n\n"
        f"Code Smells JSON:\n{json.dumps(code_smells, indent=2)}\n\n"
        f"CODE SNIPPETS:\n{focus}"
    )

    res = await llm.chat.completions.create(
        model=LLM_MODEL,
        temperature=0,
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": user}
        ]
    )

    return res.choices[0].message.content


def rubric_from_score(score: float) -> Dict[str, Any]:
    if score >= 90:
        grade = "A+"
        summary = "Outstanding engineering quality, architecture, and hygiene."
    elif score >= 80:
        grade = "A"
        summary = "Strong codebase with minor improvements needed."
    elif score >= 70:
        grade = "B"
        summary = "Decent project, but notable issues in structure or quality."
    elif score >= 60:
        grade = "C"
        summary = "Mediocre quality; several important issues need fixing."
    else:
        grade = "D"
        summary = "High risk / weak quality; major refactors and tests required."

    return {
        "grade": grade,
        "summary": summary,
        "bands": {
            "A+": "90–100",
            "A": "80–89",
            "B": "70–79",
            "C": "60–69",
            "D": "<60"
        }
    }


def generate_pdf_report(result: Dict[str, Any]) -> bytes:
    """A compact one-page summary of the evaluation."""
    tmp_fd, tmp_path = tempfile.mkstemp(suffix=".pdf")
    os.close(tmp_fd)
    c = canvas.Canvas(tmp_path, pagesize=A4)
    _, height = A4
    y = height - 50
    c.setFont("Helvetica-Bold", 16)
    c.drawString(40, y, "HackEval - Code Evaluation Report")
    y -= 30
    c.setFont("Helvetica", 10)

    scoring = result.get("scoring") or {}
    measured = scoring.get("measured") or {}
    ai = scoring.get("ai") or {}
    lines = [
        f"Final score: {result.get('final_score')} / 100   Grade: {result.get('rubric', {}).get('grade', '-')}",
        f"Main language: {result.get('language') or '-'}   Risk: {result.get('risk_score')}",
        "",
        f"Measured by tools ({round(measured.get('weight', 0) * 100)}% of the score): {measured.get('score')}",
    ]
    for chk in measured.get("checks", []):
        value = "n/a" if chk.get("score") is None else chk["score"]
        lines.append(f"  {chk.get('group', '')} - {chk['label']}: {value}  ({chk.get('detail', '')})")
    lines += ["", f"AI review ({round(ai.get('weight', 0) * 100)}% of the score): {ai.get('score')}"]
    for part in ai.get("parts", []):
        lines.append(f"  {part['label']}: {part.get('score')}")
    if result.get("flags"):
        lines += ["", "Warnings:"] + [f"  - {f}" for f in result["flags"]]

    for line in lines:
        if y < 60:
            c.showPage()
            y = height - 50
            c.setFont("Helvetica", 10)
        c.drawString(40, y, line[:110])
        y -= 14
    c.showPage()
    c.save()
    with open(tmp_path, "rb") as f:
        data = f.read()
    os.remove(tmp_path)
    return data
