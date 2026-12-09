import os
import requests
from flask import Flask, request, jsonify

app = Flask(name)

BOT_TOKEN = os.environ["BOT_TOKEN"]
CHANNEL_1_ID = int(os.environ["CHANNEL_1_ID"])
CHANNEL_2_ID = int(os.environ["CHANNEL_2_ID"])
CHANNEL_3_ID = int(os.environ["CHANNEL_3_ID"])

WEBHOOK_SECRET = os.environ.get(
    "WEBHOOK_SECRET",
    BOT_TOKEN.split(":")[0]
)

API = f"https://api.telegram.org/bot{BOT_TOKEN}"


@app.route("/", methods=["GET"])
def home():
    return "Telegram Forwarder is Running!"


@app.route("/webhook", methods=["POST"])
def webhook():
    secret = request.headers.get(
        "X-Telegram-Bot-Api-Secret-Token"
    )

    if secret != WEBHOOK_SECRET:
        return jsonify({"error": "Unauthorized"}), 403

    data = request.get_json(silent=True) or {}
    message = data.get("channel_post")

    if not message:
        return jsonify({"ok": True})

    source_id = message.get("chat", {}).get("id")

    if source_id != CHANNEL_1_ID:
        return jsonify({"ok": True})

    message_id = message.get("message_id")

    for destination in [CHANNEL_2_ID, CHANNEL_3_ID]:
        try:
            response = requests.post(
                f"{API}/copyMessage",
                json={
                    "chat_id": destination,
                    "from_chat_id": CHANNEL_1_ID,
                    "message_id": message_id
                },
                timeout=30
            )
            response.raise_for_status()
        except Exception as e:
            print("Copy error:", e)

    return jsonify({"ok": True})


def setup_webhook():
    render_url = os.environ.get("RENDER_EXTERNAL_URL")

    if render_url:
        response = requests.post(
            f"{API}/setWebhook",
            json={
                "url": render_url.rstrip("/") + "/webhook",
                "secret_token": WEBHOOK_SECRET
            },
            timeout=30
        )
        print("Webhook:", response.text)


if name == "main":
    setup_webhook()
    app.run(
        host="0.0.0.0",
        port=int(os.environ.get("PORT", 10000))
    )
