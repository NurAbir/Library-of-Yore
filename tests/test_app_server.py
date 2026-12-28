"""The app's local server, which the browser extension talks to."""
import http.client
import json
import socket
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import HTTPServer, ThreadingHTTPServer

import pytest

import api_server as api
from database.models import Novel, NovelRepository


@pytest.fixture(scope="module")
def server():
    srv = HTTPServer(("127.0.0.1", 0), api.Handler)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


def _post(base, path, body, content_type="application/json", origin=None):
    req = urllib.request.Request(base + path, data=body.encode(), method="POST")
    req.add_header("Content-Type", content_type)
    if origin:
        req.add_header("Origin", origin)
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, dict(r.headers), json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), json.loads(e.read())


def test_progress_requires_json_content_type(server):
    repo = NovelRepository()
    nid = repo.insert(Novel(title="CT test"))
    status, _, _ = _post(server, "/progress", json.dumps({"novel_id": nid, "chapter": 5}), "text/plain")
    assert status == 415
    assert repo.get_by_id(nid).current_chapter is None   # not started

    status, _, body = _post(server, "/progress", json.dumps({"novel_id": nid, "chapter": 5}))
    assert status == 200 and body["updated"] is True
    assert repo.get_by_id(nid).current_chapter == "5"


def test_foreign_origin_gets_no_cors_header(server):
    repo = NovelRepository()
    nid = repo.insert(Novel(title="CORS test"))
    _, headers, _ = _post(server, "/progress", json.dumps({"novel_id": nid, "chapter": 1}),
                          origin="http://localhost.attacker.example")
    assert "Access-Control-Allow-Origin" not in headers
    _, headers, _ = _post(server, "/progress", json.dumps({"novel_id": nid, "chapter": 2}),
                          origin="chrome-extension://abcdefghijklmnop")
    assert headers.get("Access-Control-Allow-Origin") == "chrome-extension://abcdefghijklmnop"


def test_find_reports_match_type(server):
    repo = NovelRepository()
    repo.insert(Novel(title="Match Type Novel", source_url="https://novelfire.net/book/match-type-novel"))
    q = urllib.parse.urlencode({"url": "https://novelfire.net/book/match-type-novel/chapter-3",
                                "title": "Match Type Novel"})
    with urllib.request.urlopen(f"{server}/find?{q}") as r:
        body = json.loads(r.read())
    assert body["found"] and body["match"] == "url"

    q = urllib.parse.urlencode({"url": "https://novelfire.net/book/renamed-slug/chapter-3",
                                "title": "Match Type Novel"})
    with urllib.request.urlopen(f"{server}/find?{q}") as r:
        body = json.loads(r.read())
    assert body["found"] and body["match"] == "title"


def test_bad_json_is_rejected_not_crashing(server):
    status, _, body = _post(server, "/progress", "{not json")
    assert status == 400 and "invalid JSON" in body["error"]


# Saving progress

def _progress(base, body):
    req = urllib.request.Request(base + "/progress", data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req) as r:
        return json.loads(r.read())


def test_api_decimal_progress_and_forward_only(server):
    repo = NovelRepository()
    nid = repo.insert(Novel(title="Decimal API", latest_chapter="3", chapter_list="0,1,2,2.5,3"))
    assert _progress(server, {"novel_id": nid, "chapter": "0"})["updated"]        # 0 from not started
    assert _progress(server, {"novel_id": nid, "chapter": "2"})["current"] == "2"
    r = _progress(server, {"novel_id": nid, "chapter": 2.5})
    assert r["updated"] and r["current"] == "2.5" and r["novel"]["next_chapter"] == "3"
    assert not _progress(server, {"novel_id": nid, "chapter": "2"})["updated"]    # never backwards
    assert repo.get_by_id(nid).current_chapter == "2.5"


def test_api_ambiguous_url_number_snaps_to_whole(server):
    repo = NovelRepository()
    nid = repo.insert(Novel(title="Ambiguous API", latest_chapter="10", chapter_list="1-10"))
    r = _progress(server, {"novel_id": nid, "chapter": "4.5", "ambiguous": True})
    assert r["current"] == "4"       # list has no 4.5 -> whole chapter
    nid2 = repo.insert(Novel(title="Ambiguous API 2", latest_chapter="10", chapter_list="1-4,4.5,5-10"))
    assert _progress(server, {"novel_id": nid2, "chapter": "4.5", "ambiguous": True})["current"] == "4.5"


def test_api_rejects_non_numeric_chapter(server):
    repo = NovelRepository()
    nid = repo.insert(Novel(title="Bad chapter"))
    req = urllib.request.Request(server + "/progress", data=json.dumps({"novel_id": nid, "chapter": "Prologue"}).encode(),
                                 method="POST", headers={"Content-Type": "application/json"})
    with pytest.raises(urllib.error.HTTPError) as e:
        urllib.request.urlopen(req)
    assert e.value.code == 400


def test_find_title_fallback_respects_type(server):
    repo = NovelRepository()
    repo.insert(Novel(title="Twin Title Story", content_type="novel",
                      source_url="https://flamecomics.xyz/novel/901"))
    repo.insert(Novel(title="Twin Title Story", content_type="manga",
                      source_url="https://flamecomics.xyz/series/902"))

    def find(**q):
        with urllib.request.urlopen(f"{server}/find?{urllib.parse.urlencode(q)}") as r:
            return json.loads(r.read())

    # URL match: exact entry, regardless of the shared title
    r = find(url="https://flamecomics.xyz/series/902/abcdef0123456789", title="Twin Title Story", type="manga")
    assert r["match"] == "url" and r["novel"]["content_type"] == "manga"
    # URL unknown (e.g. entry saved without a URL match), title + type decides
    r = find(url="https://flamecomics.xyz/series/999/abcdef0123456789", title="Twin Title Story", type="novel")
    assert r["match"] == "title" and r["novel"]["content_type"] == "novel"
    # Without a type the shared title is ambiguous: no guess
    r = find(url="https://flamecomics.xyz/series/999/abcdef0123456789", title="Twin Title Story")
    assert r["found"] is False


# Requests that are refused

@pytest.fixture()
def api_srv():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), api.Handler)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield srv.server_address[1]
    srv.shutdown()
    srv.server_close()


def _req(port, method, path, body=None, host=None, content_type="application/json"):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    headers = {"Host": host or f"127.0.0.1:{port}"}
    if body is not None:
        headers["Content-Type"] = content_type
        body = json.dumps(body)
    c.request(method, path, body=body, headers=headers)
    r = c.getresponse()
    data = json.loads(r.read() or b"null")
    c.close()
    return r.status, data


def test_foreign_host_header_is_refused(api_srv):
    repo = NovelRepository()
    nid = repo.insert(Novel(title="Host check secret"))
    status, _ = _req(api_srv, "GET", "/novels", host=f"evil.example:{api_srv}")
    assert status == 403
    status, _ = _req(api_srv, "POST", "/progress", {"novel_id": nid, "chapter": "9"},
                     host=f"evil.example:{api_srv}")
    assert status == 403
    assert repo.get_by_id(nid).current_chapter is None
    assert _req(api_srv, "GET", "/health", host=f"localhost:{api_srv}")[0] == 200
    assert _req(api_srv, "GET", "/health", host="127.0.0.1:1")[0] == 403   # wrong port


def test_host_allowed_parsing():
    assert api._host_allowed("127.0.0.1:7337") and api._host_allowed("localhost")
    assert api._host_allowed("[::1]:7337")
    assert not api._host_allowed("") and not api._host_allowed("127.0.0.1.evil.example:7337")


def test_stalled_client_does_not_block_others(api_srv):
    s = socket.create_connection(("127.0.0.1", api_srv))
    s.sendall(b"POST /progress HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Type: application/json\r\n"
              b"Content-Length: 50\r\n\r\n{")
    time.sleep(0.2)
    assert _req(api_srv, "GET", "/health")[0] == 200
    s.close()


def test_negative_content_length_is_rejected(api_srv):
    s = socket.create_connection(("127.0.0.1", api_srv), timeout=5)
    s.sendall(f"POST /progress HTTP/1.1\r\nHost: 127.0.0.1:{api_srv}\r\n"
              "Content-Type: application/json\r\nContent-Length: -1\r\n\r\n{}".encode())
    assert b" 400 " in s.recv(200)
    s.close()


# Add to Library

def test_add_creates_entry_and_refuses_duplicates(api_srv, monkeypatch):
    added = []
    monkeypatch.setattr(api, "_added_callback", added.append)
    url = "https://novelfire.net/book/add-test-novel/chapter-12"
    status, data = _req(api_srv, "POST", "/add", {"url": url, "title": "Add Test Novel", "chapter": "12"})
    assert status == 201 and data["added"]
    novel = NovelRepository().get_by_id(data["novel"]["id"])
    assert novel.source_url == "https://novelfire.net/book/add-test-novel"   # series page, not the chapter
    assert novel.current_chapter == "12" and novel.last_read is not None
    assert novel.source_name == "novelfire" and added == [novel._id]

    status, data = _req(api_srv, "POST", "/add", {"url": url, "title": "Add Test Novel"})
    assert status == 409 and data["duplicate"] == "link"

    other_site = "https://freewebnovel.com/novel/add-test-novel"
    status, data = _req(api_srv, "POST", "/add", {"url": other_site, "title": "Add Test Novel"})
    assert status == 409 and data["duplicate"] == "title"
    status, data = _req(api_srv, "POST", "/add", {"url": other_site, "title": "Add Test Novel", "force": True})
    assert status == 201


def test_add_rejects_unsupported_site_and_missing_title(api_srv):
    assert _req(api_srv, "POST", "/add", {"url": "https://example.com/x", "title": "X"})[0] == 400
    assert _req(api_srv, "POST", "/add", {"url": "https://novelfire.net/book/x"})[0] == 400
    assert _req(api_srv, "POST", "/add", {"url": "https://novelfire.net/book/x", "title": "X"},
                content_type="text/plain")[0] == 415


def test_add_manga_type_from_site(api_srv):
    status, data = _req(api_srv, "POST", "/add", {"url": "https://mangafire.to/title/zz9x1-some-manga",
                                                   "title": "Some Manga"})
    assert status == 201 and data["novel"]["content_type"] == "manga"


def test_add_endpoint_types_flame_series_as_manga_and_floors_ambiguous(api_srv):
    status, data = _req(api_srv, "POST", "/add", {"url": "https://flamecomics.xyz/series/77", "title": "Flame Manhwa"})
    assert status == 201 and data["novel"]["content_type"] == "manga"
    status, data = _req(api_srv, "POST", "/add", {"url": "https://flamecomics.xyz/novel/78", "title": "Flame Novel"})
    assert data["novel"]["content_type"] == "novel"
    status, data = _req(api_srv, "POST", "/add", {"url": "https://novelfire.net/book/amb-x/chapter-2-5",
                                                   "title": "Ambiguous X", "chapter": "2.5", "ambiguous": True})
    assert status == 201 and data["novel"]["current_chapter"] == "2"


@pytest.mark.parametrize("chapter_page, novel_page, title, chapter", [
    ("https://www.mvlempyr.io/novel/served-game-life", "https://www.mvlempyr.io/novel/served-game-life",
     "Served Game Life", "12"),
    ("https://www.novelhall.com/Served-Master2022-990001/4256789.html",
     "https://www.novelhall.com/Served-Master2022-990001/", "Served Master", "700"),
])
def test_new_sites_through_the_local_server(monkeypatch, chapter_page, novel_page, title, chapter):
    import threading
    import urllib.error
    import urllib.parse
    import urllib.request
    from http.server import ThreadingHTTPServer

    import api_server

    # Windows that other tests made are gone by now
    monkeypatch.setattr(api_server, "_added_callback", None)
    monkeypatch.setattr(api_server, "_progress_callback", None)

    server = ThreadingHTTPServer(("127.0.0.1", 0), api_server.Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}"

    def ask(path, body=None):
        request = urllib.request.Request(base + path, data=json.dumps(body).encode() if body else None,
                                         headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(request, timeout=5) as answer:
                return answer.status, json.loads(answer.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    try:
        page = {"url": chapter_page, "title": title, "chapter": chapter, "content_type": "novel"}
        status, answer = ask("/add", page)
        assert status == 201 and answer["novel"]["source_url"] == novel_page
        assert ask("/add", page)[0] == 409           # not twice
        found = ask("/find?" + urllib.parse.urlencode({"url": chapter_page, "title": "Other"}))[1]
        assert found["match"] == "url"
        later = str(int(chapter) + 1)
        saved = ask("/progress", {"novel_id": found["novel"]["id"], "chapter": later})[1]
        assert saved["current"] == later
    finally:
        server.shutdown()
        server.server_close()


# Another program or another version

def test_api_start_reports_port_in_use(monkeypatch):
    monkeypatch.setattr(api, "_server_instance", None)

    def boom(*args, **kwargs):
        raise OSError("address already in use")

    monkeypatch.setattr(api, "ThreadingHTTPServer", boom)
    with pytest.raises(OSError):
        api.start()


def test_running_app_version_reads_health(api_srv, monkeypatch):
    import main
    import urllib.request
    real = urllib.request.urlopen
    monkeypatch.setattr(urllib.request, "urlopen",
                        lambda url, timeout=None: real(url.replace(":7337", f":{api_srv}"), timeout=timeout))
    from config import APP_VERSION
    assert main.running_app_version() == APP_VERSION
