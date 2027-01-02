import json
import os
import tempfile
from flask import Flask, request, jsonify
from flask_cors import CORS

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 100 * 1024 * 1024  # 100 MB for up to ~300 products with photos
CORS(app)

CATALOG_FILE = os.environ.get("CATALOG_FILE", "catalog.json")


def load_catalog():
    if os.path.exists(CATALOG_FILE):
        try:
            with open(CATALOG_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {
        "products": [],
        "stock": {},
        "ownerCard": "",
        "statusBotUsername": "@supreme_suport_bot",
        "supportUsername": "@managersupremeshop",
    }


def save_catalog(data):
    directory = os.path.dirname(os.path.abspath(CATALOG_FILE)) or "."
    os.makedirs(directory, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(dir=directory, prefix=".catalog_", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
        os.replace(tmp_path, CATALOG_FILE)
    finally:
        if os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass


@app.route("/api/catalog", methods=["GET"])
def get_catalog():
    return jsonify(load_catalog()), 200


@app.route("/api/catalog", methods=["POST"])
def update_catalog():
    payload = request.get_json(silent=True) or {}
    if not isinstance(payload.get("products"), list):
        return jsonify({"ok": False, "error": "products list required"}), 400
    save_catalog(payload)
    return jsonify({"ok": True, "count": len(payload["products"])}), 200


@app.route("/health", methods=["GET"])
def health():
    return jsonify({"ok": True}), 200


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 10000))
    app.run(host="0.0.0.0", port=port)
