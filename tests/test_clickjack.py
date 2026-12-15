"""Clickjacking protection on the host that cannot send headers.

GitHub Pages sends no security response headers, and a meta-delivered CSP cannot
carry frame-ancestors, so the deploy's only frame control is the client-side
guard: `<html class="fg-locked">` keeps the page unpainted and
assets/frame-guard.js unlocks it when the document is the top window, breaking
out of a frame where it can.

These tests serve the staged site with a bare static server on purpose. The
conftest server sends the deploy's Content-Security-Policy as a header, which
would hide a missing client-side control: the page would look protected under
test and be frameable in production. Staging the site also proves the guard is
in the deploy rather than only in the repository.
"""
import http.server
import os
import socket
import subprocess
import threading

import pytest
from conftest import ROOT

# A decoy page on the same origin as the preview. Same-origin is the weaker form
# of the attack, so a guard that breaks out here breaks out anywhere.
PARENT = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>decoy</title>
<style>
  .decoy { position: relative; width: 900px; height: 700px; }
  .decoy iframe { position: absolute; inset: 0; width: 900px; height: 700px; border: 0; }
  .bait { position: absolute; top: 330px; left: 220px; width: 140px; height: 40px;
          background: rgba(255,0,0,.35); z-index: 2; }
</style></head>
<body>
  <div class="decoy">
    <div class="bait">Overlay bait</div>
    <iframe id="victim" src="/" __SANDBOX__></iframe>
  </div>
</body></html>
"""


@pytest.fixture(scope="module")
def deploy(tmp_path_factory):
    """The staged deploy, served with no response headers at all."""
    out = tmp_path_factory.mktemp("deploy") / "site"
    subprocess.run(["sh", os.path.join(ROOT, "tools", "stage_site.sh"), str(out)],
                   check=True, capture_output=True)
    (out / "decoy.html").write_text(PARENT.replace("__SANDBOX__", ""), encoding="utf-8")
    (out / "decoy-sandboxed.html").write_text(
        PARENT.replace("__SANDBOX__", 'sandbox="allow-scripts"'), encoding="utf-8")

    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()

    def handler(*args, **kwargs):
        return http.server.SimpleHTTPRequestHandler(*args, directory=str(out), **kwargs)

    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", port), handler)
    httpd.daemon_threads = True
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        yield out, "http://127.0.0.1:%d" % port
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join(timeout=5)


@pytest.fixture
def fresh(browser):
    context = browser.new_context(viewport={"width": 1280, "height": 900})
    page = context.new_page()
    errors = []
    page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.console_errors = errors
    try:
        yield page
    finally:
        context.close()


def test_the_deploy_ships_the_guard(deploy):
    out, _ = deploy
    assert (out / "assets" / "frame-guard.js").is_file(), "the guard is not staged into the deploy"
    html = (out / "index.html").read_text(encoding="utf-8")
    assert 'class="fg-locked"' in html, "the page no longer starts locked"
    assert '<script src="assets/frame-guard.js"></script>' in html, "the guard is not loaded synchronously"


def test_the_served_page_sends_no_frame_header(deploy, fresh):
    # Not an endorsement: this is the platform condition the guard exists for.
    # If a future host starts sending one, this test is the reminder to re-check
    # the guard instead of assuming it is still load-bearing.
    _, base = deploy
    response = fresh.goto(base + "/")
    headers = {k.lower(): v for k, v in response.headers.items()}
    assert "x-frame-options" not in headers
    assert "frame-ancestors" not in headers.get("content-security-policy", "")


def test_a_top_level_visit_is_visible(deploy, fresh):
    _, base = deploy
    fresh.goto(base + "/", wait_until="load")
    fresh.wait_for_selector("#signon", state="visible", timeout=10000)
    assert fresh.evaluate("document.documentElement.classList.contains('fg-locked')") is False
    assert fresh.evaluate("getComputedStyle(document.documentElement).display") != "none"


def test_a_framed_page_breaks_out_to_the_top_window(deploy, fresh):
    _, base = deploy
    fresh.goto(base + "/decoy.html", wait_until="load")
    # the guard reloads the top window as the preview, so the decoy is replaced
    fresh.wait_for_url(base + "/", timeout=10000)
    fresh.wait_for_selector("#signon", state="visible", timeout=10000)


def test_a_sandboxed_frame_that_cannot_break_out_paints_nothing(deploy, fresh):
    # sandbox="allow-scripts" runs the guard but forbids navigating the top
    # window, so the break-out throws and the frame has to stay blank: that is
    # the property that leaves nothing to redress, not the redirect itself.
    _, base = deploy
    fresh.goto(base + "/decoy-sandboxed.html", wait_until="load")
    frame = next(f for f in fresh.frames if f.url.rstrip("/") == base)
    fresh.wait_for_timeout(500)
    assert fresh.url.endswith("decoy-sandboxed.html"), "the sandboxed frame escaped anyway"
    assert frame.evaluate("document.documentElement.classList.contains('fg-locked')") is True
    assert frame.evaluate("getComputedStyle(document.documentElement).display") == "none"


def test_no_console_errors_from_the_guard(deploy, fresh):
    _, base = deploy
    fresh.goto(base + "/", wait_until="load")
    fresh.wait_for_selector("#signon", state="visible", timeout=10000)
    assert [e for e in fresh.console_errors if "frame-guard" in e] == [], fresh.console_errors
