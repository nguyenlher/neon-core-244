from types import SimpleNamespace

import optibot.assistant as assistant
from optibot.uploader import STORE_DISPLAY_NAME


class FakeFileSearchStores:
    def list(self):
        return [
            SimpleNamespace(
                name="fileSearchStores/test-store",
                display_name=STORE_DISPLAY_NAME,
            )
        ]


class FakeModels:
    def __init__(self, text, candidates=None):
        self.text = text
        self.candidates = candidates
        self.calls = []

    def generate_content(self, **kwargs):
        self.calls.append(kwargs)
        return SimpleNamespace(text=self.text, candidates=self.candidates)


class FakeClient:
    def __init__(self, text="Mock answer", candidates=None):
        self.file_search_stores = FakeFileSearchStores()
        self.models = FakeModels(text, candidates)


def test_ask_uses_verbatim_prompt_and_file_search_store():
    client = FakeClient(
        "To add a YouTube video:\n\nArticle URL: https://support.optisigns.com/hc/en-us/articles/360051014713"
    )

    answer = assistant.ask("How do I add a YouTube video?", client=client)

    assert answer.startswith("To add a YouTube video:")
    call = client.models.calls[0]
    assert call["model"] == assistant.MODEL
    assert call["contents"] == "How do I add a YouTube video?"
    config = call["config"]
    assert config.system_instruction == (
        "You are OptiBot, the customer-support bot for OptiSigns.com.\n"
        "• Tone: helpful, factual, concise.\n"
        "• Only answer using the uploaded docs.\n"
        "• Max 5 bullet points; else link to the doc.\n"
        '• Cite up to 3 "Article URL:" lines per reply.'
    )
    tool = config.tools[0]
    assert tool.file_search.file_search_store_names == [
        "fileSearchStores/test-store"
    ]


def test_ask_uses_explicit_store_and_handles_empty_response():
    client = FakeClient(None)

    assert assistant.ask("Hello", client=client, store_name="stores/custom") == ""
    tool = client.models.calls[0]["config"].tools[0]
    assert tool.file_search.file_search_store_names == ["stores/custom"]


def test_ask_appends_unique_grounded_article_url_citations():
    chunk_text = "\n".join(
        [
            "Article URL: https://support.optisigns.com/a",
            "Article URL: https://support.optisigns.com/a",
            "Article URL: https://support.optisigns.com/b",
            "Article URL: https://support.optisigns.com/c",
            "Article URL: https://support.optisigns.com/d",
        ]
    )
    candidates = [
        SimpleNamespace(
            grounding_metadata=SimpleNamespace(
                grounding_chunks=[
                    SimpleNamespace(
                        retrieved_context=SimpleNamespace(
                            text=chunk_text, uri=None
                        )
                    )
                ]
            )
        )
    ]
    client = FakeClient("You can add a YouTube video from Apps.", candidates)

    answer = assistant.ask("How do I add a YouTube video?", client=client)

    assert answer == (
        "You can add a YouTube video from Apps.\n\n"
        "Article URL: https://support.optisigns.com/a\n"
        "Article URL: https://support.optisigns.com/b\n"
        "Article URL: https://support.optisigns.com/c"
    )


def test_format_answer_keeps_existing_article_url_lines():
    text = "Answer.\n\nArticle URL: https://support.optisigns.com/a"

    assert assistant.format_answer(text, ["https://support.optisigns.com/a"]) == text


def test_ask_rejects_empty_question():
    try:
        assistant.ask("   ", client=FakeClient())
    except ValueError:
        pass
    else:
        raise AssertionError("expected ValueError")
