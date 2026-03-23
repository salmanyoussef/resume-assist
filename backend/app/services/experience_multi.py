"""Multi-experience pipeline: count and segment raw text into N experiences, then extract each with the single-experience agent."""

from __future__ import annotations

import json
import re
from typing import Any

from app.config import settings
from app.services.dspy_debug import log_lm_history


SEGMENTER_SIGNATURE = "raw_text -> num_experiences, segments_json"

SEGMENTER_INSTRUCTIONS = """
You are given a text snippet that may describe ONE or MULTIPLE distinct experiences (jobs, projects, certificates, education, competitions, or other roles).

Use `reasoning` first: think step-by-step about how many separate roles/degrees/projects are described and which sentences belong together.
Then decide how many DISTINCT experiences are described. An experience is one role, one project, one degree, one certificate, one competition, etc. If the same job has multiple bullet points, that is still ONE experience. If the text mentions "Security Engineer at Acme" and "BSc at MIT", that is TWO experiences.

Then, for each experience, extract ALL parts of the input text that refer to that experience (sentences, bullet points, fragments) and combine them into one continuous text block. Preserve the original wording as much as possible; only combine and order so that each block is self-contained.

Output:
- num_experiences: a single integer (1 or more). If the text describes only one experience, output 1.
- segments_json: a JSON array of exactly num_experiences strings. Segment i (0-indexed) is the combined text for the i-th experience, in order of appearance in the original text. Each string should contain everything from the input that talks about that one experience—nothing more, nothing less. Do not add headers or labels; just the raw combined text for that experience.

Example: if the input says "Security Engineer at Acme 2021-2023. Did X. Also BSc CS at MIT 2017-2021. Thesis on Y." then num_experiences=2 and segments_json = ["Security Engineer at Acme 2021-2023. Did X.", "BSc CS at MIT 2017-2021. Thesis on Y."]

Output ONLY valid JSON for segments_json. No markdown, no extra text.
""".strip()


def _parse_num(s: str) -> int:
    """Parse integer from LM output (digits only or JSON)."""
    if s is None:
        return 1
    s = str(s).strip()
    # Just digits
    m = re.search(r"\d+", s)
    if m:
        return max(1, int(m.group(0)))
    try:
        x = json.loads(s)
        return max(1, int(x)) if isinstance(x, (int, float)) else 1
    except Exception:
        return 1


def _parse_segments_json(s: str) -> list[str]:
    """Parse segments from LM output (JSON array of strings)."""
    if not s or not str(s).strip():
        return []
    raw = str(s).strip()
    # Strip markdown code fence if present
    if raw.startswith("```"):
        raw = re.sub(r"^```\w*\n?", "", raw)
        raw = re.sub(r"\n?```\s*$", "", raw)
    try:
        out = json.loads(raw)
        if isinstance(out, list):
            return [str(x).strip() for x in out if x and str(x).strip()]
        return []
    except json.JSONDecodeError:
        pass
    # Try to find a JSON array in the string
    m = re.search(r"\[\s*\[", raw) or re.search(r"\[\s*\"", raw)
    if m:
        start = m.start()
        depth = 0
        for i, c in enumerate(raw[start:], start=start):
            if c == "[":
                depth += 1
            elif c == "]":
                depth -= 1
                if depth == 0:
                    try:
                        arr = json.loads(raw[start : i + 1])
                        if isinstance(arr, list):
                            return [str(x).strip() for x in arr if x and str(x).strip()]
                    except Exception:
                        pass
                    break
    return []


def count_and_segment_experiences(raw_text: str) -> tuple[int, list[str]]:
    """
    DSPy agent: determine how many distinct experiences are in the text and split the text
    into one segment per experience. Returns (num_experiences, list of segment strings).
    """
    import dspy

    lm = dspy.LM(
        f"openai/{settings.openai_model}",
        api_key=settings.openai_api_key,
    )
    dspy.configure(lm=lm)

    segmenter = dspy.ChainOfThought(dspy.Signature(SEGMENTER_SIGNATURE, SEGMENTER_INSTRUCTIONS))
    result = segmenter(raw_text=raw_text)
    log_lm_history(lm, "count_and_segment_experiences")

    num = _parse_num(getattr(result, "num_experiences", None))
    segments_raw = getattr(result, "segments_json", None) or ""
    segments = _parse_segments_json(segments_raw)

    # If we got fewer segments than num, pad with full text or split naively
    if len(segments) < num and segments:
        # Repeat last segment or use full text for missing
        while len(segments) < num:
            segments.append(segments[-1] if segments else raw_text)
    elif len(segments) > num:
        segments = segments[:num]
    # If no segments parsed, treat whole text as one experience
    if not segments:
        segments = [raw_text.strip()]
        num = 1

    return (num, segments)


def segment_and_extract_many(raw_text: str) -> list[dict[str, Any]]:
    """
    Run segmenter then extractor for each segment. Returns list of extracted dicts
    (title, company, dates, content, skills, type). Does NOT index; caller does embed + index.
    """
    from app.services.experience_extractor import extract_experience

    _num, segments = count_and_segment_experiences(raw_text)
    extracted_list = []
    for seg in segments:
        if not seg.strip():
            continue
        extracted = extract_experience(seg)
        extracted["_content_for_embed"] = extracted["content"] or seg[:10000]
        extracted_list.append(extracted)
    return extracted_list
