"""Ask OptiBot questions using the Gemini File Search Store."""

import re
import sys

from google.genai import types

from .uploader import create_client, get_or_create_store

MODEL = "gemini-3.5-flash-lite"
MAX_CITATIONS = 3
ARTICLE_URL_PATTERN = re.compile(r"Article URL:\s*(https?://[^\s)\]>]+)")

SYSTEM_PROMPT = (
    "You are OptiBot, the customer-support bot for OptiSigns.com.\n"
    "• Tone: helpful, factual, concise.\n"
    "• Only answer using the uploaded docs.\n"
    "• Max 5 bullet points; else link to the doc.\n"
    '• Cite up to 3 "Article URL:" lines per reply.'
)


def cited_urls(response):
    """Collect up to three source URLs from File Search grounding metadata."""
    urls = []
    for candidate in getattr(response, "candidates", None) or []:
        metadata = getattr(candidate, "grounding_metadata", None)
        for chunk in getattr(metadata, "grounding_chunks", None) or []:
            context = getattr(chunk, "retrieved_context", None)
            if not context:
                continue
            text = "\n".join(filter(None, [context.text, context.uri]))
            for url in ARTICLE_URL_PATTERN.findall(text):
                url = url.rstrip(".,")
                if url not in urls:
                    urls.append(url)
                    if len(urls) == MAX_CITATIONS:
                        return urls
    return urls


def format_answer(text, urls):
    """Keep the reply text and guarantee standalone Article URL lines."""
    text = (text or "").strip()
    if not urls or re.search(r"(?m)^Article URL:\s*https?://", text):
        return text
    citations = "\n".join(f"Article URL: {url}" for url in urls)
    return f"{text}\n\n{citations}" if text else citations


def ask(question, client=None, store_name=None):
    """Answer a support question from the uploaded File Search documents."""
    question = question.strip()
    if not question:
        raise ValueError("question must not be empty")
    if client is None:
        client = create_client()
    if store_name is None:
        store_name = get_or_create_store(client).name

    response = client.models.generate_content(
        model=MODEL,
        contents=question,
        config=types.GenerateContentConfig(
            system_instruction=SYSTEM_PROMPT,
            tools=[
                types.Tool(
                    file_search=types.FileSearch(
                        file_search_store_names=[store_name]
                    )
                )
            ],
        ),
    )
    return format_answer(response.text, cited_urls(response))


def main():
    question = " ".join(sys.argv[1:]).strip()
    if not question:
        question = "How do I add a YouTube video?"
    print(ask(question))


if __name__ == "__main__":
    main()
