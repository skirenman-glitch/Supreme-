import json
import os
from pathlib import Path
from aiohttp import web

CATALOG_PATH = Path(os.getenv("CATALOG_PATH", "catalog.json"))
ADMIN_TOKEN = os.getenv("ADMIN_TOKEN", "")
MAX_BODY_BYTES = 100 * 1024 * 1024  # ~100 MB


def _cors_headers() -> dict[str, str]:
    return {
        "Access-Control-Allow-Origin": "*",
        "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
        "Access-Control-Allow-Headers": "Content-Type, Authorization, X-Admin-Token",
    }


def _load_catalog() -> list[dict]:
    if not CATALOG_PATH.exists():
        return []
    with CATALOG_PATH.open("r", encoding="utf-8") as f:
        data = json.load(f)
    if isinstance(data, list):
        return data
    if isinstance(data, dict) and isinstance(data.get("items"), list):
        return data["items"]
    return []


def _save_catalog(items: list[dict]) -> None:
    CATALOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = CATALOG_PATH.with_suffix(".json.tmp")
    with tmp_path.open("w", encoding="utf-8") as f:
        json.dump(items, f, ensure_ascii=False, indent=2)
    tmp_path.replace(CATALOG_PATH)


async def options_handler(request: web.Request) -> web.Response:
    return web.Response(status=204, headers=_cors_headers())


async def health_handler(request: web.Request) -> web.Response:
    return web.json_response({"ok": True}, headers=_cors_headers())


async def get_catalog(request: web.Request) -> web.Response:
    items = _load_catalog()
    return web.json_response({"ok": True, "items": items}, headers=_cors_headers())


async def publish_catalog(request: web.Request) -> web.Response:
    if ADMIN_TOKEN:
        header_token = request.headers.get("X-Admin-Token", "")
        auth = request.headers.get("Authorization", "")
        bearer = auth.removeprefix("Bearer ").strip() if auth.startswith("Bearer ") else ""
        if ADMIN_TOKEN not in (header_token, bearer):
            return web.json_response(
                {"ok": False, "error": "unauthorized"},
                status=401,
                headers=_cors_headers(),
            )

    try:
        payload = await request.json()
    except Exception:
        return web.json_response(
            {"ok": False, "error": "invalid_json"},
            status=400,
            headers=_cors_headers(),
        )

    if isinstance(payload, dict) and isinstance(payload.get("items"), list):
        items = payload["items"]
    elif isinstance(payload, list):
        items = payload
    else:
        return web.json_response(
            {"ok": False, "error": "expected_list_or_items"},
            status=400,
            headers=_cors_headers(),
        )

    _save_catalog(items)
    return web.json_response({"ok": True, "count": len(items)}, headers=_cors_headers())


def create_app() -> web.Application:
    app = web.Application(client_max_size=MAX_BODY_BYTES)
    app.router.add_route("OPTIONS", "/{tail:.*}", options_handler)
    app.router.add_get("/", health_handler)
    app.router.add_get("/api/catalog", get_catalog)
    app.router.add_post("/api/publish", publish_catalog)
    return app
