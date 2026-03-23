"""DSPy agent: extract structured experience fields (including skills) from free-form text."""

from __future__ import annotations

import json
import re
from typing import Any

from app.config import settings
from app.services.dspy_debug import log_lm_history


EXTRACTOR_SIGNATURE = "raw_experience_text -> title, company, dates, content, skills_json"

EXTRACTOR_INSTRUCTIONS = """
First reason step-by-step in `reasoning`: identify what kind of experience this is, where dates/title/company appear, and what facts support each resume bullet. Then fill the fields.
Extract from the raw experience text (job, project, competition, certificate, education, or other).
- title: role/project/degree name (e.g. "Security Engineer", "BSc Computer Science").
- company: organization/institution if mentioned, else empty string.
- dates: time period if mentioned (e.g. "2020-2023", "Jan 2022 - Present"), else empty string.
- content: format as resume-ready bullet points (NOT a prose paragraph). Rules:
  * Each line is ONE bullet, starting with "• " (bullet + space).
  * Use 3–8 bullets when there is enough substance; fewer for very short inputs.
  * Start bullets with strong action verbs where possible; include metrics, tech, and outcomes from the source.
  * One idea per line; keep each line concise (roughly how it would appear on a CV).
  * Do not wrap the whole thing in a single paragraph.
- skills_json: a JSON array of strings. Each string is ONE skill/tool/concept explicitly mentioned or clearly implied. Include ALL types:
  * Programming languages: Python, C, Java, Bash, etc.
  * Tools & software: Wireshark, GNS3, Docker, Elastic Stack, FortiGate, etc.
  * Concepts & domains: Threat Detection, Incident Response, Network Security, RAG, Anomaly Detection, etc.
  * Cloud & systems: AWS EC2, Linux, Virtualization, SDN, etc.
  * Data & AI: TensorFlow, Keras, Neo4j, Graph Databases, etc.
  * Cybersecurity: SIEM, NIDS, IDS, etc.
Output ONLY valid JSON for skills_json, e.g. ["Python", "Wireshark", "Threat Detection"]. No other text. Extract every relevant skill from the text.
""".strip()


def _parse_skills(skills_json: str) -> list[str]:
    """Parse skills from LM output (JSON array or comma/newline list)."""
    if not skills_json or not str(skills_json).strip():
        return []
    s = str(skills_json).strip()
    # Try JSON array first
    try:
        out = json.loads(s)
        if isinstance(out, list):
            return [str(x).strip() for x in out if x]
        return []
    except json.JSONDecodeError:
        pass
    # Try bracketed content
    m = re.search(r"\[([^\]]*)\]", s, re.DOTALL)
    if m:
        inner = m.group(1)
        parts = re.split(r"[,;\n]", inner)
        return [p.strip().strip('"').strip("'") for p in parts if p.strip()]
    # Comma or newline separated
    parts = re.split(r"[,;\n]", s)
    return [p.strip().strip('"').strip("'") for p in parts if p.strip()]


def extract_experience(raw_text: str) -> dict[str, Any]:
    """
    Run DSPy ChainOfThought to extract title, company, dates, content, skills from free-form text.
    Returns dict with keys: title, company, dates, content, skills (list[str]), type (inferred).
    """
    import dspy

    lm = dspy.LM(
        f"openai/{settings.openai_model}",
        api_key=settings.openai_api_key,
    )
    dspy.configure(lm=lm)

    extractor = dspy.ChainOfThought(dspy.Signature(EXTRACTOR_SIGNATURE, EXTRACTOR_INSTRUCTIONS))
    result = extractor(raw_experience_text=raw_text)
    log_lm_history(lm, "extract_experience")

    title = (getattr(result, "title", None) or "").strip()
    company = (getattr(result, "company", None) or "").strip()
    dates = (getattr(result, "dates", None) or "").strip()
    content = (getattr(result, "content", None) or "").strip()
    skills_raw = getattr(result, "skills_json", None) or ""
    skills = _parse_skills(skills_raw)

    # If content is empty, use a truncated raw text
    if not content and raw_text:
        content = raw_text[:2000].strip() if len(raw_text) > 2000 else raw_text.strip()

    # Infer type from title/content heuristics (optional)
    exp_type = "job"
    t = (title + " " + content).lower()
    if any(x in t for x in ["project", "side project", "open source"]):
        exp_type = "project"
    elif any(x in t for x in ["hackathon", "competition", "contest"]):
        exp_type = "competition"
    elif any(x in t for x in ["certificate", "certification", "certified"]):
        exp_type = "certificate"
    elif any(x in t for x in ["degree", "bsc", "msc", "phd", "university", "college", "education"]):
        exp_type = "education"

    return {
        "title": title,
        "company": company,
        "dates": dates,
        "content": content,
        "skills": skills,
        "type": exp_type,
    }
