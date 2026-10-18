"""Fetch a repository's README, used to write the AI viva questions.

GitHub repositories are read through GitHub's API (no clone, no key needed;
60 requests an hour per IP). Other hosts, or GitHub when it refuses, fall back
to a shallow clone.
"""
import asyncio
import os
import re
import shutil
import stat
import tempfile

import httpx
from fastapi import HTTPException
from git import GitCommandError, Repo

MAX_README_CHARS = 15000  # enough for any real README; keeps prompts small
MIN_README_CHARS = 150

_GITHUB = re.compile(r"^https?://(?:www\.)?github\.com/([\w.-]+)/([\w.-]+?)(?:\.git)?(?:/.*)?$", re.I)
_README_NAMES = re.compile(r"^readme(\.(md|markdown|rst|txt))?$", re.I)


def _clean(text: str) -> str:
    """Drop what doesn't help write questions: badges, images, HTML tags, extra blank lines."""
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", text)  # markdown images and badges
    text = re.sub(r"<[^>]+>", "", text)  # HTML tags (keeps their text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()[:MAX_README_CHARS]


async def _from_github(owner: str, name: str) -> str | None:
    """README text, "" if the repo has none, or None if GitHub couldn't answer (try a clone)."""
    url = f"https://api.github.com/repos/{owner}/{name}/readme"
    headers = {"Accept": "application/vnd.github.raw", "User-Agent": "HackEval"}
    token = os.getenv("GITHUB_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    try:
        async with httpx.AsyncClient(timeout=20, follow_redirects=True) as client:
            res = await client.get(url, headers=headers)
    except httpx.HTTPError:
        return None
    if res.status_code == 200:
        return res.text
    if res.status_code == 404:
        # Either no README or the repo doesn't exist / is private: tell them apart.
        async with httpx.AsyncClient(timeout=20) as client:
            repo = await client.get(f"https://api.github.com/repos/{owner}/{name}", headers=headers)
        if repo.status_code == 404:
            raise HTTPException(400, "Couldn't find that repository. Check the link and that the repository is public.")
        return "" if repo.status_code == 200 else None
    return None  # 403 rate limit, 5xx: fall back to cloning


def _from_clone(url: str) -> str:
    path = tempfile.mkdtemp(prefix="hackeval_readme_")
    try:
        try:
            Repo.clone_from(url, path, depth=1, env={"GIT_TERMINAL_PROMPT": "0"}).close()
        except GitCommandError as exc:
            raise HTTPException(
                400, "Couldn't open that repository. Check the link and that the repository is public."
            ) from exc
        for entry in sorted(os.listdir(path)):
            if _README_NAMES.match(entry) and os.path.isfile(os.path.join(path, entry)):
                with open(os.path.join(path, entry), encoding="utf-8", errors="replace") as fh:
                    return fh.read()
        return ""
    finally:
        # .git files are read-only on Windows; clear the flag so they can be deleted.
        shutil.rmtree(path, onerror=lambda f, p, _: (os.chmod(p, stat.S_IWRITE), f(p)))


async def fetch_readme(repo_url: str) -> str:
    """Cleaned README text of a public repository. Raises HTTPException(400) with a readable reason."""
    repo_url = repo_url.strip().removesuffix("/")
    if not repo_url.startswith(("https://", "http://")):
        raise HTTPException(400, "Enter the repository's https:// link, e.g. https://github.com/team/project")

    text = None
    m = _GITHUB.match(repo_url)
    if m:
        text = await _from_github(m.group(1), m.group(2))
    if text is None:
        text = await asyncio.to_thread(_from_clone, repo_url)

    text = _clean(text)
    if not text:
        raise HTTPException(400, "That repository has no README. Add a README.md describing the project, then start the viva.")
    if len(text) < MIN_README_CHARS:
        raise HTTPException(
            400,
            "The README is too short to ask questions from. Describe what the project does, how it "
            "works and the tech used, then start the viva.",
        )
    return text
