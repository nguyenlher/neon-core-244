from optibot.converter import (
    add_url_under_h2,
    clean_html,
    collapse_blank_lines,
    slugify,
    to_markdown,
)

ARTICLE_URL = "https://support.optisigns.com/hc/en-us/articles/123-How-to-add-a-YouTube-video"


def test_slugify_normalizes_accents_and_symbols():
    assert slugify("  Héllo, World!  ") == "hello-world"
    assert slugify("***") == ""
    assert slugify("中文标题") == ""


def test_clean_html_removes_chrome_resolves_urls_and_handles_video_source():
    html = """
    <script>alert('x')</script>
    <nav>Home</nav>
    <p><a href="/hc/en-us/articles/456">Guide</a></p>
    <img src="/attachments/image.png" alt="Image">
    <iframe src="//www.youtube.com/embed/abc"></iframe>
    <video><source src="https://example.com/video.mp4"></video>
    """
    cleaned = clean_html(html, "https://support.optisigns.com/hc/en-us/articles/123-Test")

    assert "alert" not in cleaned
    assert "Home" not in cleaned
    assert 'href="https://support.optisigns.com/hc/en-us/articles/456"' in cleaned
    assert 'src="https://support.optisigns.com/attachments/image.png"' in cleaned
    assert 'href="https://www.youtube.com/embed/abc"' in cleaned
    assert 'href="https://example.com/video.mp4"' in cleaned


def test_to_markdown_preserves_headings_links_tables_and_code():
    article = {
        "id": 123,
        "title": "How to add a YouTube video",
        "html_url": ARTICLE_URL,
        "body": """
            <h2>Steps</h2>
            <p>See <a href="/hc/en-us/articles/456">the guide</a> and
            <a href="#tips">tips</a>.</p>
            <p>line one<br>line two</p>
            <table><tr><th>Name</th><th>Value</th></tr>
            <tr><td>A</td><td>B</td></tr></table>
            <pre><code>line 1

line 2</code></pre>
        """,
    }

    markdown = to_markdown(article)

    assert markdown.startswith("# How to add a YouTube video\n")
    assert f"Article URL: {ARTICLE_URL}" in markdown
    assert f"## Steps\n\nArticle URL: {ARTICLE_URL}" in markdown
    assert "[the guide](https://support.optisigns.com/hc/en-us/articles/456)" in markdown
    assert f"[tips]({ARTICLE_URL}#tips)" in markdown
    assert "line one  \nline two" in markdown
    assert "| Name | Value |" in markdown
    assert "```\nline 1\n\nline 2\n```" in markdown


def test_url_is_not_inserted_inside_code_fence():
    markdown = "## Section\n\n```python\n## not a heading\n```\n"
    result = add_url_under_h2(markdown, "https://example.com/a")

    assert result.count("Article URL:") == 1
    assert "## not a heading" in result


def test_collapse_blank_lines_keeps_code_blocks_unchanged():
    markdown = "a\n\n\n\nb\n\n```\ncode\n\n\n\ncode 2\n```\n\n\nc"
    result = collapse_blank_lines(markdown)

    assert result.startswith("a\n\nb")
    assert "```\ncode\n\n\n\ncode 2\n```" in result
    assert result.endswith("c")
