import os
import requests
import hashlib
from flask import Flask, request, jsonify

app = Flask(__name__)

BOT_TOKEN = os.environ["BOT_TOKEN"]
ADMIN_ID = int(os.environ["ADMIN_ID"])

CHANNEL_1_ID = int(os.environ["CHANNEL_1_ID"])

DESTINATION_IDS = [
    int(os.environ["CHANNEL_2_ID"]),
    int(os.environ["CHANNEL_3_ID"]),
    int(os.environ["CHANNEL_4_ID"])
]

API = f"https://api.telegram.org/bot{BOT_TOKEN}"

WEBHOOK_SECRET = hashlib.sha256(
    BOT_TOKEN.encode()
).hexdigest()

# USER COUNT
BOT_USERS = set()


@app.route("/", methods=["GET"])
def home():
    return "Telegram Forwarder is Running!"


@app.route("/webhook", methods=["POST"])
def webhook():

    secret = request.headers.get(
        "X-Telegram-Bot-Api-Secret-Token"
    )

    if secret != WEBHOOK_SECRET:
        return jsonify({"ok": False}), 403

    data = request.get_json(silent=True) or {}

    # START COMMAND AND USER COUNT
    message = data.get("message")

    if message:
        text = message.get("text", "")
        chat = message.get("chat", {})
        chat_id = chat.get("id")
        user = message.get("from", {})

        if text.startswith("/start") and chat.get("type") == "private":
            user_id = user.get("id")

            if user_id:
                BOT_USERS.add(user_id)

            requests.post(
                f"{API}/sendMessage",
                json={
                    "chat_id": chat_id,
                    "text": "Welcome"
                },
                timeout=30
            )

            return jsonify({"ok": True})

        # ADMIN STATS COMMAND
        if text.startswith("/stats"):
            if user.get("id") != ADMIN_ID:
                return jsonify({"ok": True})

            requests.post(
                f"{API}/sendMessage",
                json={
                    "chat_id": chat_id,
                    "text": (
                        "📊 BOT STATISTICS\n\n"
                        f"👥 Total Users: {len(BOT_USERS)}"
                    )
                },
                timeout=30
            )

            return jsonify({"ok": True})

    message = data.get("channel_post")

    if not message:
        return jsonify({"ok": True})

    source_id = message.get("chat", {}).get("id")

    if source_id != CHANNEL_1_ID:
        return jsonify({"ok": True})

    message_id = message.get("message_id")

    for destination in DESTINATION_IDS:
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

            print("Copy result:", response.text)

        except Exception as error:
            print("Copy error:", error)

    return jsonify({"ok": True})


if __name__ == "__main__":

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

        print("Webhook setup:", response.text)

    app.run(
        host="0.0.0.0",
        port=int(os.environ.get("PORT", 10000))
    )
