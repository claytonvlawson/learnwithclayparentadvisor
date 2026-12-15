"""Chat: composer, the request that goes out, and how the answer is rendered.

The advisor API is stubbed, so these assert the front end's contract: what it
sends, and that an answer plus its citations reach the transcript instead of
being swallowed by a render error.
"""
import json

from conftest import API_GLOB, sign_on, wait_for_text


def ask(app_page, text):
    sign_on(app_page)
    app_page.fill("#chatInput", text)
    app_page.click("#sendBtn")


def test_composer_sends_the_question_and_the_language(app_page, stub_advisor):
    ask(app_page, "my son just failed his hearing test, what now")
    app_page.wait_for_selector(".mline[data-who='advisor']", timeout=30000)
    assert stub_advisor, "no request reached the API"
    body = stub_advisor[0]
    assert "hearing test" in body["question"]
    assert body["language"] == "en"
    assert body["sessionId"]


def test_answer_text_reaches_the_transcript(app_page, stub_advisor):
    ask(app_page, "what are the first steps")
    app_page.wait_for_selector(".mline[data-who='advisor']", timeout=30000)
    wait_for_text(app_page, "first 90 days")


def test_citations_render_as_links(app_page, stub_advisor):
    ask(app_page, "what are the first steps")
    app_page.wait_for_selector("a.doi-link", timeout=30000)
    href = app_page.get_attribute("a.doi-link", "href")
    assert href == "https://doi.org/10.1093/deafed/enz012"
    assert app_page.get_attribute("a.doi-link", "rel") == "noopener noreferrer"
    assert app_page.get_attribute("a.doi-link", "target") == "_blank"


def test_non_english_question_carries_an_english_hint(app_page, stub_advisor):
    sign_on(app_page)
    # The sign-on picker is behind the overlay after sign-in; the buddy-list
    # picker drives the same i18n runtime.
    app_page.select_option("#langPickBuddy", "es")
    app_page.fill("#chatInput", "cuales son los primeros pasos")
    app_page.click("#sendBtn")
    app_page.wait_for_selector(".mline[data-who='advisor']", timeout=30000)
    body = stub_advisor[0]
    assert "Answer in" in body["question"]
    assert body["language"] == "es"


def test_failed_request_falls_back_instead_of_hanging(app_page, stub_advisor):
    # Replace the stub with a hard failure: the preview answer must appear.
    app_page.unroute(API_GLOB)
    app_page.route(API_GLOB, lambda route: route.abort())
    ask(app_page, "what are the first steps")
    # wait_for_text polls in-page, so this is one condition rather than a loop
    wait_for_text(app_page, "could not be reached", timeout=20, selector="#chatTranscript")


def test_sanitizer_strips_a_dangerous_link_from_the_api(app_page):
    app_page.unroute(API_GLOB)
    app_page.route(API_GLOB, lambda route: route.fulfill(
        status=200,
        content_type="application/json",
        body='{"answer":"See the note.","citations":['
             '{"title":"bad","url":"javascript:alert(1)"}]}'))
    ask(app_page, "show me the note")
    app_page.wait_for_selector(".mline[data-who='advisor']", timeout=30000)
    hrefs = app_page.eval_on_selector_all("a", "els => els.map(e => e.getAttribute('href'))")
    assert not any(h and h.lower().startswith("javascript:") for h in hrefs)


# A citation url is a link a reader clicks, so it must not be able to leave the
# origin through a value the URL parser reads as a delimiter rather than as
# data. "\" is a path separator to a special scheme, so "/\evil.com" is parsed
# as "//evil.com": safeHref's site-relative branch tested only for a second
# character that is not "/", and a backslash passed that test. The listed
# cases are the parser forms that fold, plus the schemes already refused.
FOLDING_URLS = [
    "/\\evil.com",
    "\\\\evil.com",
    "/\\/evil.com",
    "java\tscript:alert(1)",
    "java\nscript:alert(1)",
    " javascript:alert(1)",
    "//evil.com/x",
    "data:text/html,<script>alert(1)</script>",
]


def test_a_citation_url_cannot_resolve_to_another_origin(app_page):
    # First: the hazard is real, not hypothetical. If any of these values
    # reached a rendered href, the browser would resolve it off-origin.
    resolved = app_page.evaluate(
        """(values) => values.map(v => {
             try { return new URL(v, document.baseURI).href; }
             catch (e) { return ''; }
           })""",
        FOLDING_URLS,
    )
    origin = app_page.evaluate("location.origin")
    # "/\evil.com" and its relatives do resolve to evil.com, which is exactly
    # why the renderer has to refuse them instead of trusting the parser.
    assert resolved[0].startswith("https://evil.com") or resolved[0].startswith("http://evil.com")
    assert any(not r.startswith(origin) for r in resolved), \
        "no candidate would leave the origin; the regression below proves nothing"

    # Then: none of them survives into a citation link. The controlled link
    # goes first because the panel renders at most eight rows.
    payload = json.dumps({
        "answer": "See the note.",
        "citations": [{"title": "good", "url": "https://doi.org/10.1093/deafed/enz012"}] +
                     [{"title": "note %d" % i, "url": u}
                      for i, u in enumerate(FOLDING_URLS[:7])],
    })
    app_page.unroute(API_GLOB)
    app_page.route(API_GLOB, lambda route: route.fulfill(
        status=200, content_type="application/json", body=payload))
    ask(app_page, "show me the note")
    app_page.wait_for_selector(".mline[data-who='advisor']", timeout=30000)
    app_page.wait_for_selector("a.doi-link", timeout=30000)

    hrefs = app_page.eval_on_selector_all(
        "a.doi-link", "els => els.map(e => new URL(e.href, document.baseURI).href)")
    assert hrefs, "no links rendered at all"
    assert all(h.startswith(origin) or h.startswith("https://doi.org/") for h in hrefs), hrefs
    # The controlled link still renders: the guard must not have closed the
    # feature it protects.
    assert any(h == "https://doi.org/10.1093/deafed/enz012" for h in hrefs), hrefs
    # And the bad rows are still shown, as plain text rather than as a link.
    wait_for_text(app_page, "note 0", selector="#chatTranscript")


def test_a_site_relative_citation_url_still_renders(app_page):
    # The guard on the site-relative branch must reject off-origin values
    # without rejecting the on-origin ones the branch exists for.
    app_page.unroute(API_GLOB)
    app_page.route(API_GLOB, lambda route: route.fulfill(
        status=200,
        content_type="application/json",
        body=json.dumps({
            "answer": "See the note.",
            "citations": [{"title": "local note", "url": "/docs/im-window.png"}],
        })))
    ask(app_page, "show me the note")
    app_page.wait_for_selector("a.doi-link", timeout=30000)
    href = app_page.get_attribute("a.doi-link", "href")
    assert href == "/docs/im-window.png", href
    assert app_page.get_attribute("a.doi-link", "rel") == "noopener noreferrer"


def test_pasted_html_is_not_trusted(app_page):
    sign_on(app_page)
    # Drive the real paste path: a ClipboardEvent carrying both text/html and
    # text/plain. The composer forces plain text, so no markup reaches the
    # transcript and nothing in the payload runs.
    app_page.evaluate("""() => {
        const dt = new DataTransfer();
        dt.setData('text/html', '<b>hello</b><img src=x onerror="window.__pwned=1">');
        dt.setData('text/plain', 'hello');
        const ev = new ClipboardEvent('paste', {clipboardData: dt, bubbles: true, cancelable: true});
        document.getElementById('chatInput').dispatchEvent(ev);
    }""")
    pasted = app_page.eval_on_selector("#chatInput", "el => el.innerHTML")
    assert "<img" not in pasted.lower()
    assert "<b>" not in pasted.lower()
    app_page.click("#sendBtn")
    app_page.wait_for_timeout(1500)
    assert app_page.evaluate("window.__pwned === undefined")
    transcript = app_page.inner_html("#chatTranscript")
    assert "<img" not in transcript.lower()


def test_dropped_html_is_not_trusted(app_page):
    # Same guard for drag-and-drop, which used to insert markup directly.
    sign_on(app_page)
    app_page.evaluate("""() => {
        const dt = new DataTransfer();
        dt.setData('text/html', '<img src=x onerror="window.__dropped=1">dropped');
        dt.setData('text/plain', 'dropped');
        const ev = new DragEvent('drop', {dataTransfer: dt, bubbles: true, cancelable: true});
        document.getElementById('chatInput').dispatchEvent(ev);
    }""")
    app_page.wait_for_timeout(800)
    dropped = app_page.eval_on_selector("#chatInput", "el => el.innerHTML")
    assert "<img" not in dropped.lower()
    assert app_page.evaluate("window.__dropped === undefined")

