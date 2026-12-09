import pytest

pytest.importorskip("httpx")  # starlette's TestClient needs it

from starlette.applications import Starlette
from starlette.responses import PlainTextResponse
from starlette.routing import Route, WebSocketRoute
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from src import dashboard_server as ds


async def _websocket(websocket):
    await websocket.accept()
    await websocket.send_text("hello")
    await websocket.close()


_DASHBOARDS = Starlette(
    routes=[
        Route("/", lambda request: PlainTextResponse("finance")),
        Route("/net-worth/", lambda request: PlainTextResponse("net worth")),
        WebSocketRoute("/ws", _websocket),
    ]
)


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(ds, "FAILED_LOGIN_DELAY_SECONDS", 0)
    return TestClient(ds.PasswordGate(_DASHBOARDS, "s3cret"), follow_redirects=False)


def _log_in(client, password="s3cret", target="/net-worth/"):
    return client.post(f"/login?next={target}", data={"password": password})


class TestPasswordGate:
    def test_every_path_redirects_to_login_without_the_cookie(self, client):
        for path in ("/", "/net-worth/"):
            response = client.get(path)
            assert response.status_code == 303
            assert response.headers["location"] == f"/login?next={path}"

    def test_login_page_is_served_without_the_cookie(self, client):
        response = client.get("/login?next=/net-worth/")
        assert response.status_code == 200
        assert 'type="password"' in response.text
        assert 'action="/login?next=/net-worth/"' in response.text

    def test_wrong_password_is_refused(self, client):
        response = _log_in(client, "nope")
        assert response.status_code == 401
        assert "Wrong password" in response.text
        assert ds.COOKIE_NAME not in response.cookies

    def test_one_login_covers_every_dashboard(self, client):
        response = _log_in(client)
        assert response.status_code == 303
        assert response.headers["location"] == "/net-worth/"
        assert "HttpOnly" in response.headers["set-cookie"]
        assert client.get("/net-worth/").text == "net worth"
        assert client.get("/").text == "finance"

    def test_heartbeat_needs_the_cookie_and_is_not_passed_on(self, client):
        assert client.get("/heartbeat", follow_redirects=False).status_code == 303
        _log_in(client)
        response = client.get("/heartbeat")
        assert response.status_code == 204
        assert response.content == b""

    def test_login_lasts_a_day(self, client):
        assert "Max-Age=86400" in _log_in(client).headers["set-cookie"]

    def test_expired_cookie_is_rejected_even_if_the_browser_keeps_it(
        self, client, monkeypatch
    ):
        _log_in(client)
        monkeypatch.setattr(ds, "COOKIE_MAX_AGE", -1)
        assert client.get("/").status_code == 303

    def test_cookie_is_secure_behind_https(self, client):
        response = client.post(
            "/login?next=/", data={"password": "s3cret"},
            headers={"x-forwarded-proto": "https"},
        )  # fmt: skip
        assert "Secure" in response.headers["set-cookie"]

    def test_only_same_site_redirects_after_login(self, client):
        for target in ("//evil.example", "https://evil.example", "/\\evil.example"):
            assert _log_in(client, target=target).headers["location"] == "/"

    def test_a_cookie_signed_for_another_password_is_rejected(self, client):
        other = TestClient(
            ds.PasswordGate(_DASHBOARDS, "different"), follow_redirects=False
        )
        _log_in(other, "different")
        client.cookies.set(ds.COOKIE_NAME, other.cookies[ds.COOKIE_NAME])
        assert client.get("/").status_code == 303

    def test_websockets_need_the_cookie_too(self, client):
        with pytest.raises(WebSocketDisconnect) as closed:
            with client.websocket_connect("/ws") as ws:
                ws.receive_text()
        assert closed.value.code == 1008

        _log_in(client)
        with client.websocket_connect("/ws") as ws:
            assert ws.receive_text() == "hello"


class TestCreateApp:
    def test_refuses_to_start_without_a_password(self, monkeypatch):
        monkeypatch.delenv(ds.PASSWORD_ENV_VAR, raising=False)
        with pytest.raises(RuntimeError, match=ds.PASSWORD_ENV_VAR):
            ds.create_app()

    def test_mounts_the_dashboards_behind_the_gate(self, monkeypatch):
        monkeypatch.setenv(ds.PASSWORD_ENV_VAR, "s3cret")
        client = TestClient(ds.create_app(), follow_redirects=False)
        assert (
            client.get("/net-worth/").headers["location"] == "/login?next=/net-worth/"
        )


def test_both_notebooks_load_the_heartbeat_script():
    from pathlib import Path

    src = Path(ds.__file__).parent
    head = (src / "heartbeat_head.html").read_text()
    assert ds.HEARTBEAT_PATH in head
    for notebook in (
        "finance_dashboard.py",
        "net_worth_dashboard.py",
        "investments_dashboard.py",
        "spending_dashboard.py",
        "planner_dashboard.py",
    ):
        assert 'html_head_file="heartbeat_head.html"' in (src / notebook).read_text()


class TestPwa:
    def test_manifest_and_icons_need_no_login(self, client):
        response = client.get("/manifest.webmanifest")
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("application/manifest+json")
        manifest = response.json()
        assert manifest["display"] == "standalone"
        assert manifest["start_url"] == "/"
        for icon in manifest["icons"]:
            icon_response = client.get(icon["src"])
            assert icon_response.status_code == 200
            assert icon_response.headers["content-type"] == "image/png"

    def test_marimos_own_manifest_links_get_ours(self, client):
        for path in (
            "/manifest.json",
            "/net-worth/manifest.json",
            "/investments/manifest.json",
            "/spending/manifest.json",
            "/planner/manifest.json",
        ):
            assert client.get(path).json()["short_name"] == "FinDash"

    def test_service_worker_is_public_and_never_cached(self, client):
        response = client.get("/sw.js")
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/javascript")
        assert response.headers["cache-control"] == "no-cache"

    def test_every_public_file_exists(self):
        for name, _ in ds.PUBLIC_FILES.values():
            assert (ds._PWA / name).is_file()

    def test_notebooks_link_the_manifest_and_register_the_worker(self):
        head = (ds._SRC / "heartbeat_head.html").read_text()
        assert 'register("/sw.js"' in head


class TestDemoMode:
    def test_the_real_app_is_unchanged_without_the_flag(self, client, monkeypatch):
        monkeypatch.delenv("DEMO_MODE", raising=False)
        manifest = client.get("/manifest.webmanifest").json()
        assert manifest["name"] == "FinDash"
        assert manifest["theme_color"] == "#0a0c0f"
        real = client.get("/pwa/icon-512.png").content
        assert real == (ds._PWA / "icon-512.png").read_bytes()
        assert b"<title>FinDash</title>" in client.get("/login").content

    def test_demo_manifest_is_named_and_coloured_apart(self, client, monkeypatch):
        monkeypatch.setenv("DEMO_MODE", "1")
        manifest = client.get("/manifest.webmanifest").json()
        assert manifest["name"] == manifest["short_name"] == "FinDash Demo"
        assert manifest["theme_color"] == ds.DEMO_THEME_COLOR
        assert manifest["start_url"] == "/" and manifest["display"] == "standalone"
        for path in (
            "/manifest.json",
            "/net-worth/manifest.json",
            "/investments/manifest.json",
            "/spending/manifest.json",
            "/planner/manifest.json",
        ):
            assert client.get(path).json()["short_name"] == "FinDash Demo"

    def test_demo_serves_its_own_icons_at_the_same_paths(self, client, monkeypatch):
        monkeypatch.setenv("DEMO_MODE", "1")
        for icon in client.get("/manifest.webmanifest").json()["icons"]:
            served = client.get(icon["src"]).content
            name = icon["src"].rsplit("/", 1)[1]
            assert served == (ds._PWA / f"demo-{name}").read_bytes()
            assert served != (ds._PWA / name).read_bytes()
        touch = client.get("/pwa/apple-touch-icon.png").content
        assert touch == (ds._PWA / "demo-apple-touch-icon.png").read_bytes()

    def test_login_page_says_demo(self, client, monkeypatch):
        monkeypatch.setenv("DEMO_MODE", "yes")
        assert b"<title>FinDash Demo</title>" in client.get("/login").content

    def test_every_demo_icon_exists(self):
        for name, content_type in ds.PUBLIC_FILES.values():
            if content_type == b"image/png":
                assert (ds._PWA / f"demo-{name}").is_file()
