"""Getting a page: the plain request, the browser when that fails, and waiting until the page is filled in."""
import sys
import types

import pytest

from scrapers import base
from scrapers.base import FetchError


SHELL = "<html><body>page shell</body></html>"


RENDERED = "<html><body>page shell + chapter list</body></html>"


def _ready(html):
    return "chapter list" in html


class _Resp:
    def __init__(self, text, status=200):
        self.text, self.status_code = text, status


def _plain(monkeypatch, text, status=200):
    import requests
    monkeypatch.setattr(requests, "get", lambda *a, **k: _Resp(text, status))


# plain request stage

def test_plain_response_that_is_ready_is_used_without_a_browser(monkeypatch):
    _plain(monkeypatch, RENDERED)
    monkeypatch.setattr(base, "_browser_fetch", lambda *a, **k: pytest.fail("browser must not start"))
    assert base.fetch_html("https://x.test/", ready=_ready) == RENDERED


def test_plain_response_that_is_not_ready_goes_to_the_browser(monkeypatch):
    _plain(monkeypatch, SHELL)
    seen = {}

    def fake_browser(url, must_contain=None, json_url=None, ready=None):
        seen.update(url=url, ready=ready)
        return RENDERED

    monkeypatch.setattr(base, "_browser_fetch", fake_browser)
    assert base.fetch_html("https://x.test/", ready=_ready) == RENDERED
    assert seen == {"url": "https://x.test/", "ready": _ready}


def test_not_ready_without_browser_fallback_is_an_error(monkeypatch):
    _plain(monkeypatch, SHELL)
    with pytest.raises(FetchError, match="JavaScript"):
        base.fetch_html("https://x.test/", ready=_ready, use_browser_fallback=False)


def test_without_ready_nothing_changes(monkeypatch):
    _plain(monkeypatch, SHELL)
    monkeypatch.setattr(base, "_browser_fetch", lambda *a, **k: pytest.fail("browser must not start"))
    assert base.fetch_html("https://x.test/") == SHELL
    _plain(monkeypatch, SHELL, status=503)
    monkeypatch.setattr(base, "_browser_fetch", lambda *a, **k: "from browser")
    assert base.fetch_html("https://x.test/") == "from browser"


# browser stage (fake Playwright)

class _Page:
    def __init__(self, contents):
        self.contents, self.calls = list(contents), 0

    def goto(self, *a, **k):
        pass

    def content(self):
        i = min(self.calls, len(self.contents) - 1)     # keeps returning the last one
        self.calls += 1
        return self.contents[i]

    def wait_for_timeout(self, ms):
        pass


class _Browser:
    def __init__(self, page):
        self.page = page

    def new_context(self, **k):
        return types.SimpleNamespace(new_page=lambda: self.page)

    def close(self):
        pass


@pytest.fixture
def fake_browser(monkeypatch):
    def install(contents):
        page = _Page(contents)

        class _PW:
            def __enter__(self):
                return object()

            def __exit__(self, *a):
                return False

        mod = types.ModuleType("playwright.sync_api")
        mod.sync_playwright = lambda: _PW()
        monkeypatch.setitem(sys.modules, "playwright", types.ModuleType("playwright"))
        monkeypatch.setitem(sys.modules, "playwright.sync_api", mod)
        monkeypatch.setattr(base, "_launch_browser", lambda p: _Browser(page))
        return page
    return install


def test_browser_waits_until_the_page_is_ready(fake_browser):
    page = fake_browser([SHELL, SHELL, RENDERED])
    assert base._browser_fetch("https://x.test/", ready=_ready) == RENDERED
    assert page.calls == 3


def test_browser_uses_a_loaded_page_that_never_becomes_ready(fake_browser):
    # e.g. a series with a single chapter: the list never reaches the "ready" bar
    page = fake_browser([SHELL])
    assert base._browser_fetch("https://x.test/", ready=_ready) == SHELL
    assert page.calls == 16          # 15 polls, then one last read


def test_browser_still_fails_on_a_bot_check_even_with_ready(fake_browser):
    fake_browser(["<html><title>Just a moment...</title></html>"])
    with pytest.raises(FetchError, match="bot check"):
        base._browser_fetch("https://x.test/", ready=_ready)


def test_browser_without_ready_keeps_the_old_strictness(fake_browser):
    fake_browser([SHELL])
    with pytest.raises(FetchError, match="bot check"):
        base._browser_fetch("https://x.test/", must_contain="chapter list")
    fake_browser([SHELL, RENDERED])
    assert base._browser_fetch("https://x.test/", must_contain="chapter list") == RENDERED


# The browser as a fallback

class _Answer:
    def __init__(self, text, status=200):
        self.text, self.status_code = text, status

    def json(self):
        import json
        return json.loads(self.text)


def test_fetch_html_uses_plain_request_when_it_works(monkeypatch):
    import requests
    monkeypatch.setattr(requests, "get", lambda *a, **k: _Answer("<html>ok __NEXT_DATA__</html>"))
    monkeypatch.setattr(base, "_browser_fetch", lambda *a, **k: pytest.fail("browser not needed"))
    assert "ok" in base.fetch_html("https://x.test/p", must_contain="__NEXT_DATA__")


@pytest.mark.parametrize("resp", [
    _Answer("<title>Just a moment...</title>", 200),        # Cloudflare challenge page
    _Answer("forbidden", 403),                                # blocked
    _Answer("<html>unexpected page</html>", 200),             # marker missing
])
def test_fetch_html_falls_back_to_browser(monkeypatch, resp):
    import requests
    monkeypatch.setattr(requests, "get", lambda *a, **k: resp)
    monkeypatch.setattr(base, "_browser_fetch", lambda url, must_contain=None, json_url=None: "<html>real header-stats</html>")
    assert "real" in base.fetch_html("https://x.test/p", must_contain="header-stats")


def test_fetch_json_falls_back_to_browser(monkeypatch):
    import requests
    monkeypatch.setattr(requests, "get", lambda *a, **k: _Answer("<title>Just a moment...</title>", 503))
    seen = {}

    def fake_browser(url, must_contain=None, json_url=None):
        seen.update(url=url, json_url=json_url)
        return '{"totalChapters": 7}'

    monkeypatch.setattr(base, "_browser_fetch", fake_browser)
    data = base.fetch_json("https://x.test/novel/a", {"ajax": "chapters", "page": 1}, "https://x.test/novel/a")
    assert data == {"totalChapters": 7}
    assert seen["url"] == "https://x.test/novel/a" and seen["json_url"].endswith("?ajax=chapters&page=1")


# One browser per batch

def test_browser_session_reuses_one_browser(monkeypatch):
    import sys
    import types
    from scrapers import base
    launches, closed = [], []

    class _Ctx:
        def new_page(self):
            return types.SimpleNamespace(goto=lambda *a, **k: None, content=lambda: "<html>ok page</html>",
                                         wait_for_timeout=lambda ms: None)

        def close(self):
            pass

    class _Browser:
        def new_context(self, **k):
            return _Ctx()

        def close(self):
            closed.append(1)

    class _PW:
        def __enter__(self):
            return object()

        def __exit__(self, *a):
            return False

    mod = types.ModuleType("playwright.sync_api")
    mod.sync_playwright = lambda: _PW()
    monkeypatch.setitem(sys.modules, "playwright", types.ModuleType("playwright"))
    monkeypatch.setitem(sys.modules, "playwright.sync_api", mod)
    monkeypatch.setattr(base, "_launch_browser", lambda p: launches.append(1) or _Browser())
    with base.browser_session():
        for _ in range(3):
            assert "ok page" in base._browser_fetch("https://x.test/")
    assert launches == [1] and closed == [1]
    base._browser_fetch("https://x.test/")          # outside a session: its own browser
    assert launches == [1, 1] and closed == [1, 1]
