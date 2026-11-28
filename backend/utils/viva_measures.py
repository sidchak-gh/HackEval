"""Measured part of the AI viva (50% of its score), from the local transcripts.

- Answered fully (40): enough words (~30+) and speaking time per answer.
- Pace and pauses (25): speaking speed, and how much of each recording is speech.
- Knows the project (35): how many of the README's own terms (tech stack,
  feature names) come up in the answers to the project questions.
"""
import re
from collections import Counter
from difflib import SequenceMatcher

from utils.scoring import check, scale

MEASURED_WEIGHT = 0.5

TECH_TERMS = {
    "react", "next.js", "nextjs", "vue", "angular", "svelte", "node", "node.js", "express", "fastapi", "flask",
    "django", "spring", "laravel", "mongodb", "mongoose", "postgres", "postgresql", "mysql", "sqlite", "firebase",
    "supabase", "redis", "docker", "kubernetes", "aws", "azure", "gcp", "vercel", "netlify", "tailwind", "bootstrap",
    "typescript", "javascript", "python", "java", "kotlin", "flutter", "dart", "swift", "golang", "rust",
    "tensorflow", "pytorch", "keras", "scikit-learn", "sklearn", "opencv", "pandas", "numpy", "langchain", "openai",
    "gemini", "llm", "gpt", "whisper", "huggingface", "socket.io", "websocket", "websockets", "graphql", "rest",
    "jwt", "oauth", "stripe", "razorpay", "cloudinary", "prisma", "vite", "webpack", "redux", "api", "blockchain",
    "solidity", "ethereum", "arduino", "raspberry", "iot", "chatbot", "rag", "embeddings", "vector",
}
STOPWORDS = set("""
about above after again also although always among another anyone anything around because been before being below
between both build built can cannot could does doing done down each either else enough even every example feel
file files first following from further get gets getting give goes going good have having here herself himself
however into itself just know like local made make makes many more most much must need needs never next only other
ours over please really same see should show since some something such sure than that their them then there these
they thing things this those though through together under until upon used uses using very want well were what
when where whether which while will with within without would your yours install installed installation run
running clone cloned repository repo github http https www com license contributing readme open create folder
directory project projects code start started setup step steps command commands available version note
""".split())


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9][a-z0-9.+#-]*[a-z0-9+#]|[a-z0-9]", text.lower())


def readme_terms(readme: str, limit: int = 60) -> set[str]:
    """Distinctive words of the README: tech names plus its most repeated meaningful words."""
    words = _words(readme)
    counts = Counter(w for w in words if len(w) >= 4 and w not in STOPWORDS and not w.isdigit())
    common = {w for w, c in counts.most_common(limit) if c >= 2}
    tech = {w for w in words if w in TECH_TERMS}
    headings = {w for line in readme.splitlines() if line.lstrip().startswith("#")
                for w in _words(line) if len(w) >= 4 and w not in STOPWORDS}
    # Capitalised names (Werkzeug, Jinja, UniThrift...) count even if mentioned once.
    names = {m.lower() for m in re.findall(r"(?<![.!?]\s)(?<!^)\b[A-Z][a-zA-Z0-9]{3,}\b", readme, re.M)
             if m.lower() not in STOPWORDS}
    return common | tech | headings | names


def _heard(term: str, spoken: set[str]) -> bool:
    """Exact match, or close enough for speech-to-text spellings (Werkzeug -> "werksug")."""
    if term in spoken:
        return True
    if len(term) < 5:
        return False
    return any(abs(len(w) - len(term)) <= 2 and SequenceMatcher(None, term, w).ratio() >= 0.75 for w in spoken)


def measure_viva(questions: list[str], answers: list[str], stats: list[dict | None], readme: str) -> list[dict]:
    n = len(answers) or 1
    word_counts = [len(_words(a or "")) for a in answers]

    # Answered fully: ~35+ words and ~25+ s of speech is a real answer; under ~8 words is none.
    per_answer = []
    for words, st in zip(word_counts, stats):
        parts = [scale(words, 5, 30)]
        if st and st.get("speech") is not None:
            parts.append(scale(st["speech"], 5, 25))
        per_answer.append(sum(parts) / len(parts))
    full = sum(1 for w in word_counts if w >= 30)
    answered = check("Answered fully", sum(per_answer) / n, 40,
                     f"{full} of {len(answers)} answers were full (30+ words); "
                     f"{round(sum(word_counts) / n)} words on average")

    # Pace and pauses, only when the recordings' timing is known.
    timed = [(w, st) for w, st in zip(word_counts, stats) if st and st.get("duration") and st.get("speech")]
    if timed:
        speech = sum(st["speech"] for _, st in timed)
        duration = sum(st["duration"] for _, st in timed)
        wpm = sum(w for w, _ in timed) / (speech / 60) if speech else 0
        pace = 100.0 if 100 <= wpm <= 180 else scale(wpm, 40, 100) if wpm < 100 else scale(wpm, 260, 180)
        talk_share = speech / duration if duration else 0
        pace_score = (pace + scale(talk_share, 0.35, 0.75)) / 2
        pace_check = check("Pace and pauses", pace_score, 25,
                           f"{round(wpm)} words per minute; speaking for {round(talk_share * 100)}% of the recording")
    else:
        pace_check = check("Pace and pauses", None, 25, "recording timing not available")

    # Knows the project: README terms used in the answers to questions 2+ (not the introduction).
    terms = readme_terms(readme)
    spoken = set(_words(" ".join(answers[1:])))
    used = sorted(t for t in terms if _heard(t, spoken))
    target = min(8, max(3, len(terms) // 4))  # a short README has fewer terms to use
    knows = check("Knows the project", scale(len(used), 0, target) if terms else None, 35,
                  (f"used {len(used)} terms from the README" + (f" ({', '.join(used[:6])})" if used else ""))
                  if terms else "README too short to compare")

    return [answered, pace_check, knows]
