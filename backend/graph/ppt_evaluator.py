"""Pitch deck evaluation.

60% of the score is measured straight from the .pptx (no AI): text density,
readability, font sizes, font/colour consistency, visuals, slide titles and
which key sections the deck covers. 40% comes from ONE Gemini call for the
whole deck, which judges storytelling, clarity of message and relevance, and
writes the feedback.
"""
import io
import json
import re
from typing import Any, Dict, List, Optional, TypedDict

import httpx
import openai
from fastapi import HTTPException
from pptx import Presentation
from pptx.enum.dml import MSO_COLOR_TYPE
from pptx.enum.shapes import MSO_SHAPE_TYPE

from utils.llm import LLM_MODEL, llm_client
from utils.scoring import check, clamp, combine, scale

HTTP_TIMEOUT = 30
MAX_SLIDES = 10
MEASURED_WEIGHT = 0.6

# Sections a hackathon pitch is expected to cover, found by keywords anywhere in the deck.
SECTIONS = {
    "Problem": r"\bproblem|pain ?points?|challenges?|struggl",
    "Solution": r"\bsolution|our (approach|product|idea)|introducing|we (built|propose|created)",
    "Target users / market": r"\bmarket|\btam\b|target (users|audience|customers)|\busers?\b|customers?|audience",
    "Competition": r"competit|alternatives|existing solutions|comparison|\bvs\.?\b",
    "Business model": r"business model|revenue|pricing|monetiz|subscription|\bcost",
    "How it works / tech": r"architecture|tech(nology)? stack|how it works|workflow|tech used|built with",
    "Demo": r"\bdemo\b|screenshots?|prototype|walkthrough",
    "Impact": r"\bimpact|benefits?|results|outcomes?",
    "Team": r"\bteam\b|about us|founders|members",
    "Future / roadmap": r"roadmap|future (scope|work|plans?)|next steps|milestones|timeline",
}
SECTIONS_FOR_FULL_MARKS = 7


class State(TypedDict, total=False):
    file_path: str
    content: str
    output: Optional[dict]


# --------------------------------------------------------------------- reading

async def load_presentation(source: str) -> Presentation:
    if source.startswith(("http://", "https://")):
        async with httpx.AsyncClient(timeout=HTTP_TIMEOUT, follow_redirects=True) as c:
            r = await c.get(source)
        if r.status_code != 200:
            raise HTTPException(400, f"Couldn't download the deck (status {r.status_code}).")
        return Presentation(io.BytesIO(r.content))
    return Presentation(source)


def _shapes(shapes):
    for sh in shapes:
        if sh.shape_type == MSO_SHAPE_TYPE.GROUP:
            yield from _shapes(sh.shapes)
        else:
            yield sh


def _is_visual(sh) -> bool:
    if sh.shape_type in (MSO_SHAPE_TYPE.PICTURE, MSO_SHAPE_TYPE.MEDIA, MSO_SHAPE_TYPE.CHART, MSO_SHAPE_TYPE.TABLE):
        return True
    if getattr(sh, "has_chart", False) or getattr(sh, "has_table", False):
        return True
    try:
        return sh.is_placeholder and sh.image is not None  # picture placeholder with an image
    except (AttributeError, ValueError, KeyError):
        return False


def _color_key(font) -> str | None:
    try:
        color = font.color
        if color.type == MSO_COLOR_TYPE.RGB:
            return str(color.rgb)
        if color.type == MSO_COLOR_TYPE.SCHEME:
            return f"theme:{color.theme_color}"
    except (AttributeError, ValueError, TypeError):
        pass
    return None


def read_deck(prs: Presentation) -> List[Dict[str, Any]]:
    """Per slide: text, title, word count, visuals, and explicit font sizes/names/colours."""
    height = prs.slide_height or 1
    slides = []
    for idx, slide in enumerate(prs.slides, 1):
        title_shape = slide.shapes.title
        title = (title_shape.text_frame.text.strip() if title_shape is not None and title_shape.has_text_frame else "")
        texts, sizes, fonts, colors = [], [], set(), set()
        has_visual = False
        for sh in _shapes(slide.shapes):
            if _is_visual(sh):
                has_visual = True
            if getattr(sh, "has_table", False):
                for row in sh.table.rows:
                    for cell in row.cells:
                        if cell.text.strip():
                            texts.append(cell.text.strip())
                continue
            if not getattr(sh, "has_text_frame", False) or not sh.text_frame.text.strip():
                continue
            text = sh.text_frame.text.strip()
            texts.append(text)
            is_title = title_shape is not None and sh.shape_id == title_shape.shape_id
            if not title and not is_title and sh.top is not None and sh.top < height * 0.22 and len(text.split()) <= 12:
                title, is_title = text, True  # a short text box at the top works as a title
            for p in sh.text_frame.paragraphs:
                for run in p.runs:
                    chars = len(run.text.strip())
                    if not chars:
                        continue
                    size = run.font.size or p.font.size
                    if size is not None and not is_title:
                        sizes.append((size.pt, chars))
                    if run.font.name:
                        fonts.add(run.font.name)
                    key = _color_key(run.font)
                    if key:
                        colors.add(key)
        body = "\n".join(texts)
        slides.append({
            "index": idx,
            "title": title,
            "text": body,
            "words": len(re.findall(r"[A-Za-z0-9][\w'’-]*", body)),
            "has_visual": has_visual,
            "sizes": sizes,
            "fonts": fonts,
            "colors": colors,
        })
    return slides


# ------------------------------------------------------------------ measuring

def _syllables(word: str) -> int:
    word = word.lower()
    groups = re.findall(r"[aeiouy]+", word)
    count = len(groups) - (1 if word.endswith("e") and len(groups) > 1 else 0)
    return max(1, count)


def flesch_reading_ease(text: str) -> float | None:
    """Flesch Reading Ease (higher = easier). Each line/bullet counts as a sentence."""
    sentences = [s for s in re.split(r"[.!?\n]+", text) if re.search(r"[A-Za-z]", s)]
    words = re.findall(r"[A-Za-z][A-Za-z'’-]*", text)
    if len(words) < 40 or not sentences:
        return None
    syllables = sum(_syllables(w) for w in words)
    return 206.835 - 1.015 * (len(words) / len(sentences)) - 84.6 * (syllables / len(words))


def measure_deck(slides: List[Dict[str, Any]]) -> tuple[list[dict], dict, list[str]]:
    """The measured checks, raw numbers for the AI/UI, and the missing sections."""
    n = len(slides) or 1
    words = [s["words"] for s in slides]
    all_text = "\n".join(s["text"] for s in slides)
    lower = all_text.lower()

    # Text density: 40 words or fewer per slide is ideal, 120+ is a wall of text.
    density = sum(scale(w, 120, 40) for w in words) / n
    densest = max(slides, key=lambda s: s["words"]) if slides else None
    density_detail = f"{round(sum(words) / n)} words per slide on average"
    if densest and densest["words"] > 70:
        density_detail += f"; slide {densest['index']} has {densest['words']}"

    fre = flesch_reading_ease(all_text)
    readability = None if fre is None else scale(fre, 10, 60)

    sizes = [sz for s in slides for sz in s["sizes"]]
    if sizes:
        total = sum(c for _, c in sizes)
        small = sum(c for pt, c in sizes if pt < 18) / total
        font_score = scale(small, 0.6, 0.1)
        font_detail = f"{round(small * 100)}% of body text is under 18pt; smallest {min(pt for pt, _ in sizes):g}pt"
    else:
        font_score, font_detail = None, "sizes come from the theme, so not measured"

    fonts = set().union(*(s["fonts"] for s in slides)) if slides else set()
    colors = set().union(*(s["colors"] for s in slides)) if slides else set()
    font_part = {0: 100, 1: 100, 2: 100, 3: 85, 4: 65, 5: 45}.get(len(fonts), 25)
    color_part = 100 if len(colors) <= 4 else 75 if len(colors) <= 6 else 50 if len(colors) <= 8 else 30
    consistency = (font_part + color_part) / 2
    consistency_detail = (
        f"{len(fonts) or 'theme'} font{'s' if len(fonts) != 1 else ''}, "
        f"{len(colors) or 'theme'} text colour{'s' if len(colors) != 1 else ''}"
    )

    visual_share = sum(1 for s in slides if s["has_visual"]) / n
    titled_share = sum(1 for s in slides if s["title"]) / n

    found = [name for name, pattern in SECTIONS.items() if re.search(pattern, lower)]
    missing = [name for name in SECTIONS if name not in found]
    sections_score = min(100.0, len(found) / SECTIONS_FOR_FULL_MARKS * 100)

    checks = [
        check("Words per slide", density, 20, density_detail),
        check("Readability", readability, 10,
              "not enough text to measure" if fre is None else f"reading ease {round(fre)} (60+ is easy)"),
        check("Font size", font_score, 15, font_detail),
        check("Consistency", consistency, 10, consistency_detail),
        check("Visuals", scale(visual_share, 0, 0.5), 15,
              f"{sum(1 for s in slides if s['has_visual'])} of {len(slides)} slides have an image, chart or table"),
        check("Slide titles", titled_share * 100, 10, f"{sum(1 for s in slides if s['title'])} of {len(slides)} slides"),
        check("Key sections", sections_score, 20, f"{len(found)} of {len(SECTIONS)} found"),
    ]
    raw = {
        "slide_count": len(slides),
        "words_per_slide": round(sum(words) / n, 1),
        "reading_ease": None if fre is None else round(fre, 1),
        "fonts": sorted(fonts),
        "text_colors": len(colors),
        "slides_with_visuals": sum(1 for s in slides if s["has_visual"]),
        "slides_with_titles": sum(1 for s in slides if s["title"]),
        "sections_found": found,
    }
    return checks, raw, missing


# ------------------------------------------------------------------ AI review

AI_PROMPT = """You are judging a hackathon pitch deck. Design, text density, readability and
section coverage are measured separately by code, so judge ONLY these three, each 0-100:
- storytelling: does the deck as a whole flow problem -> solution -> how it works -> impact?
  (Judge the whole deck. A team or thank-you slide doesn't need to tell the story.)
- clarity: is the main idea easy to grasp? Are claims specific rather than vague?
- relevance: how well does the project fit the event below?

Then write feedback for the team. Return ONLY JSON:
{
  "storytelling": <0-100>,
  "clarity": <0-100>,
  "relevance": <0-100>,
  "strengths": [<up to 3 short strings>],
  "weaknesses": [<up to 3 short strings>],
  "feedback_markdown": "<markdown: '## Overall' (2-3 lines), '## Slide by slide' (one bullet per slide: '- **Slide N:** what works / what to fix'), '## Top 3 fixes' (numbered)>"
}

EVENT: {event}

MEASURED BY CODE (mention in feedback where useful, don't re-score):
{measured}

DECK:
{deck}
"""


async def ai_deck_review(event: str, slides: List[Dict[str, Any]], measured_checks: list[dict]) -> dict:
    deck = "\n\n".join(f"Slide {s['index']}" + (f" - {s['title']}" if s["title"] else "") + f":\n{s['text'] or '(no text)'}"
                       for s in slides)
    measured = "\n".join(f"- {c['label']}: {c['detail']}" for c in measured_checks)
    prompt = AI_PROMPT.replace("{event}", event).replace("{measured}", measured).replace("{deck}", deck)
    for _ in range(2):  # retry once if the JSON comes back malformed
        res = await llm_client.chat.completions.create(
            model=LLM_MODEL,
            temperature=0.2,
            response_format={"type": "json_object"},
            messages=[{"role": "user", "content": prompt}],
        )
        try:
            data = json.loads(res.choices[0].message.content or "")
            for key in ("storytelling", "clarity", "relevance"):
                data[key] = clamp(float(data[key]))
            return data
        except (ValueError, KeyError, TypeError):
            continue
    raise HTTPException(502, "The AI review of the deck came back unreadable. Submit the deck again.")


# ------------------------------------------------------------------- pipeline

async def analyze_ppt_with_gpt(state: State) -> State:
    """Evaluate a deck. state: {"file_path": url or path, "content": event description}."""
    prs = await load_presentation(state["file_path"])
    slides = read_deck(prs)[:MAX_SLIDES]  # uploads are checked too; this is a backstop
    if not slides:
        raise HTTPException(400, "This deck has no slides.")

    checks, raw, missing = measure_deck(slides)
    try:
        ai = await ai_deck_review(state.get("content") or "Hackathon project", slides, checks)
    except openai.APIError:
        raise  # the caller turns these into a readable message

    ai_parts = [
        {"label": "Storytelling", "score": round(ai["storytelling"], 1)},
        {"label": "Clarity of message", "score": round(ai["clarity"], 1)},
        {"label": "Relevance to the event", "score": round(ai["relevance"], 1)},
    ]
    scoring = combine(checks, ai_parts, MEASURED_WEIGHT)

    output = {
        "scoring": scoring,
        "measures": raw,
        "slides": [
            {"slide_number": s["index"], "title": s["title"], "words": s["words"], "has_visual": s["has_visual"]}
            for s in slides
        ],
        "deck_summary": {
            "strengths": [str(x) for x in (ai.get("strengths") or [])][:3],
            "weaknesses": [str(x) for x in (ai.get("weaknesses") or [])][:3],
            "missing_critical_sections": missing,
        },
        "score": {"overall_score": scoring["final"]},
        "mentor_summary": str(ai.get("feedback_markdown") or "").strip(),
    }
    return {**state, "output": output}
