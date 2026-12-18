"""Sanity check: query OptiBot via the Responses API + file_search."""
from __future__ import annotations

import os
import sys

from dotenv import load_dotenv
from openai import OpenAI

SYSTEM_PROMPT = """You are OptiBot, the customer-support bot for OptiSigns.com.
- Tone: helpful, factual, concise.
- Only answer using the uploaded docs.
- Max 5 bullet points; else link to the doc.
- Cite up to 3 "Article URL:" lines per reply."""


def _resolve_vector_store_id(client: OpenAI) -> str:
    vs_id = os.getenv("VECTOR_STORE_ID", "").strip()
    if vs_id:
        return vs_id
    vs_name = os.getenv("VECTOR_STORE_NAME", "optibot-support-docs").strip()
    for vs in client.vector_stores.list(limit=100):
        if vs.name == vs_name:
            return vs.id
    raise RuntimeError(
        f"Vector store not found (VECTOR_STORE_ID unset and no store named {vs_name!r}). Run main.py first."
    )


def main() -> None:
    load_dotenv()
    question = " ".join(sys.argv[1:]) or "How do I add a YouTube video?"
    client = OpenAI(api_key=os.getenv("API_KEY") or os.getenv("OPENAI_API_KEY"))
    vs_id = _resolve_vector_store_id(client)
    resp = client.responses.create(
        model=os.getenv("OPENAI_MODEL", "gpt-4.1-mini"),
        instructions=SYSTEM_PROMPT,
        input=question,
        tools=[{
            "type": "file_search",
            "vector_store_ids": [vs_id],
            "max_num_results": 6,
        }],
        tool_choice="required",
    )
    print(resp.output_text)
    print("\n--- file citations ---")
    for item in resp.output:
        if item.type == "message":
            for part in item.content:
                for ann in getattr(part, "annotations", None) or []:
                    if ann.type == "file_citation":
                        print("-", ann.filename)


if __name__ == "__main__":
    main()
