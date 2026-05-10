"""arXiv Atom API research agent (runs fetch inside an isolated sandbox)."""

from __future__ import annotations

import json
import re
import textwrap

from agents.research_agent import ResearchAgent
from memory.state import ResearchFinding


def _topic_to_arxiv_all_query(topic: str) -> str:
    """
    Turn free text into a conservative arXiv `search_query` (keyword AND across fields).

    Examples:
        "research for TSLA stock" -> all:TSLA+AND+all:stock
        "quantum error correction" -> all:quantum+AND+all:error+AND+all:correction
    """
    t = topic.strip()
    if not t:
        return "cat:cs.AI"
    lower = t.lower()
    for prefix in (
        "research for ",
        "research on ",
        "find papers on ",
        "find papers about ",
        "papers on ",
        "papers about ",
        "arxiv ",
    ):
        if lower.startswith(prefix):
            t = t[len(prefix) :].strip()
            lower = t.lower()
            break
    # Keep alphanumerics and common symbols; split into tokens
    tokens = [w for w in re.split(r"[\s,;]+", t) if w and len(w) <= 64]
    if not tokens:
        return "cat:cs.AI"
    return "+AND+".join(f"all:{w}" for w in tokens)


# Stdlib-only runner inside the sandbox (no extra pip deps in the VM).
_ARXIV_RUNNER = textwrap.dedent(
    r'''
import json
import sys
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET


def strip_tag(tag: str) -> str:
    if "}" in tag:
        return tag.split("}", 1)[1]
    return tag


def main() -> None:
    with open("/workspace/job.json", encoding="utf-8") as f:
        job = json.load(f)
    query = job["query"]
    max_results = int(job.get("max_results", 5))
    q = urllib.parse.quote(query, safe="")
    url = (
        "http://export.arxiv.org/api/query?"
        f"search_query={q}&start=0&max_results={max_results}&sortBy=submittedDate"
    )
    req = urllib.request.Request(url, headers={"User-Agent": "ResearchSentinel/0.1"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        body = resp.read()
    root = ET.fromstring(body)
    findings = []
    for entry in root.iter():
        if strip_tag(entry.tag) != "entry":
            continue
        title = link = summary = ""
        for child in entry:
            t = strip_tag(child.tag)
            if t == "title" and child.text:
                title = " ".join(child.text.split())
            elif t == "id" and child.text:
                link = child.text.strip()
            elif t == "summary" and child.text:
                summary = " ".join(child.text.split())[:500]
        if title:
            findings.append(
                {
                    "source": "arxiv",
                    "title": title,
                    "url": link,
                    "summary": summary,
                    "raw": {"arxiv_id": link},
                }
            )
    print(json.dumps(findings, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(json.dumps({"error": str(e)}), file=sys.stderr)
        sys.exit(1)
'''
).lstrip()


class PaperResearchAgent(ResearchAgent):
    """
    Fetches recent arXiv entries for a configured search query.
    Only scheduled when enable_paper_agent is true.
    """

    @property
    def agent_id(self) -> str:
        return "arxiv"

    async def execute(self) -> list[ResearchFinding]:
        topic = (self._settings.research_topic or "").strip()
        if topic:
            query = _topic_to_arxiv_all_query(topic)
        else:
            query = (self._settings.arxiv_query or "").strip() or "cat:cs.AI"

        job = {
            "query": query,
            "max_results": self._settings.arxiv_max_results,
        }

        files = {
            "/workspace/job.json": json.dumps(job).encode("utf-8"),
            "/workspace/run_arxiv.py": _ARXIV_RUNNER.encode("utf-8"),
        }
        stdout = await self._run_ephemeral(
            files=files,
            # Many Tensorlake images expose `python3` on PATH but not `python`.
            argv=["python3", "/workspace/run_arxiv.py"],
        )
        findings = self.parse_json_stdout(stdout)
        meta = {
            "user_topic": topic or None,
            "arxiv_search_query": query,
        }
        return [
            f.model_copy(update={"raw": {**(f.raw or {}), **meta}}) for f in findings
        ]
