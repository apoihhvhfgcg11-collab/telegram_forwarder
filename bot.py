import os
import requests
import hashlib
import re
from flask import Flask, request, jsonify

app = Flask(__name__)

BOT_TOKEN = os.environ["BOT_TOKEN"]
ADMIN_ID = int(os.environ["ADMIN_ID"])

CHANNEL_1_ID = int(os.environ["CHANNEL_1_ID"])
MOVIE_CHANNEL_ID = int(os.environ["MOVIE_CHANNEL_ID"])

DESTINATION_IDS = [
    int(os.environ["CHANNEL_2_ID"]),
    int(os.environ["CHANNEL_3_ID"]),
    int(os.environ["CHANNEL_4_ID"])
]

SUPABASE_URL = os.environ["SUPABASE_URL"].rstrip("/")
SUPABASE_KEY = os.environ["SUPABASE_SERVICE_ROLE_KEY"]

API = f"https://api.telegram.org/bot{BOT_TOKEN}"
DB_URL = f"{SUPABASE_URL}/rest/v1/movie_files"

DB_HEADERS = {
    "apikey": SUPABASE_KEY,
    "Authorization": f"Bearer {SUPABASE_KEY}",
    "Content-Type": "application/json"
}

WEBHOOK_SECRET = hashlib.sha256(
    BOT_TOKEN.encode()
).hexdigest()

BOT_USERS = set()


def movie_name_clean(name):
    name = (name or "").strip().splitlines()[0].strip()

    name = re.sub(
        r"\.(mkv|mp4|avi|mov|webm|m4v|wmv)$",
        "",
        name,
        flags=re.IGNORECASE
    )

    return " ".join(name.lower().split())


def save_movie(movie_name, file_id, file_type):
    try:
        result = requests.get(
            DB_URL,
            headers=DB_HEADERS,
            params={
                "movie_name": f"eq.{movie_name}",
                "select": "id",
                "limit": "1"
            },
            timeout=30
        )

        result.raise_for_status()
        rows = result.json()

        payload = {
            "movie_name": movie_name,
            "file_id": file_id,
            "file_type": file_type
        }

        if rows:
            requests.patch(
                DB_URL,
                headers=DB_HEADERS,
                params={"id": f"eq.{rows[0]['id']}"},
                json=payload,
                timeout=30
            ).raise_for_status()
        else:
            requests.post(
                DB_URL,
                headers=DB_HEADERS,
                json=payload,
                timeout=30
            ).raise_for_status()

        print("Movie saved:", movie_name)

    except Exception as error:
        print("Supabase save error:", error)


def get_movie(movie_name):
    try:
        response = requests.get(
            DB_URL,
            headers=DB_HEADERS,
            params={
                "movie_name": f"eq.{movie_name}",
                "select": "movie_name,file_id,file_type",
                "limit": "1"
            },
            timeout=30
        )

        response.raise_for_status()
        rows = response.json()

        return rows[0] if rows else None

    except Exception as error:
        print("Movie search error:", error)
        return None


def send_message(chat_id, text):
    return requests.post(
        f"{API}/sendMessage",
        json={
            "chat_id": chat_id,
            "text": text
        },
        timeout=30
    )


def answer_callback(callback_id, text, show_alert=False):
    requests.post(
        f"{API}/answerCallbackQuery",
        json={
            "callback_query_id": callback_id,
            "text": text,
            "show_alert": show_alert
        },
        timeout=30
    )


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

    # START AND STATS
    message = data.get("message")

    if message:
        text = message.get("text", "")
        chat = message.get("chat", {})
        chat_id = chat.get("id")
        user = message.get("from", {})

        command = text.split()[0].split("@")[0] if text else ""

        if command == "/start":
            if chat.get("type") == "private":
                BOT_USERS.add(user.get("id"))

            send_message(chat_id, "Welcome")
            return jsonify({"ok": True})

        if command == "/stats":
            if user.get("id") == ADMIN_ID:
                send_message(
                    chat_id,
                    f"📊 BOT STATISTICS\n\n👥 Total Users: {len(BOT_USERS)}"
                )

            return jsonify({"ok": True})

    # DOWNLOAD BUTTON CLICK
    callback = data.get("callback_query")

    if callback:
        callback_id = callback.get("id")
        callback_data = callback.get("data")
        user_id = callback.get("from", {}).get("id")
        callback_message = callback.get("message", {})

        if callback_data == "movie_download":

            title = (
                callback_message.get("caption")
                or callback_message.get("text")
                or ""
            )

            movie_name = movie_name_clean(title)
            movie = get_movie(movie_name)

            if not movie:
                answer_callback(
                    callback_id,
                    "ಈ Movie ಫೈಲ್ Private Channel ನಲ್ಲಿ ಸಿಗಲಿಲ್ಲ.",
                    True
                )
                return jsonify({"ok": True})

            file_type = movie["file_type"]

            methods = {
                "document": "sendDocument",
                "video": "sendVideo",
                "audio": "sendAudio",
                "animation": "sendAnimation"
            }

            method = methods.get(file_type, "sendDocument")

            response = requests.post(
                f"{API}/{method}",
                json={
                    "chat_id": user_id,
                    file_type: movie["file_id"]
                },
                timeout=60
            )

            result = response.json()

            if result.get("ok"):
                answer_callback(
                    callback_id,
                    "ಫೈಲ್ ಕಳುಹಿಸಲಾಗಿದೆ 👍"
                )
            else:
                print("File send error:", result)
                answer_callback(
                    callback_id,
                    "ಮೊದಲು ಬಾಟ್‌ಗೆ /start ಕಳುಹಿಸಿ. ನಂತರ ಮತ್ತೆ ಪ್ರಯತ್ನಿಸಿ.",
                    True
                )

        return jsonify({"ok": True})

    # CHANNEL POSTS
    message = data.get("channel_post")

    if not message:
        return jsonify({"ok": True})

    source_id = message.get("chat", {}).get("id")

    # SAVE FILES FROM PRIVATE MOVIE CHANNEL
    if source_id == MOVIE_CHANNEL_ID:

        file_type = None
        file_info = None

        for kind in ["document", "video", "audio", "animation"]:
            if message.get(kind):
                file_type = kind
                file_info = message[kind]
                break

        if file_info:
            file_name = (
                file_info.get("file_name")
                or message.get("caption")
                or ""
            )

            movie_name = movie_name_clean(file_name)
            file_id = file_info.get("file_id")

            if movie_name and file_id:
                save_movie(
                    movie_name,
                    file_id,
                    file_type
                )

        return jsonify({"ok": True})

    # SOURCE CHANNEL POST
    if source_id != CHANNEL_1_ID:
        return jsonify({"ok": True})

    title = (
        message.get("caption")
        or message.get("text")
        or ""
    )

    if title.strip():

        keyboard = {
            "inline_keyboard": [
                [
                    {
                        "text": "🔻 400MB Download",
                        "callback_data": "movie_download"
                    }
                ],
                [
                    {
                        "text": "🔻 700MB Download",
                        "callback_data": "movie_download"
                    }
                ],
                [
                    {
                        "text": "🔻 1.2GB 720P Download",
                        "callback_data": "movie_download"
                    }
                ],
                [
                    {
                        "text": "🔻 2.5GB 1080P Download",
                        "callback_data": "movie_download"
                    }
                ]
            ]
        }

        response = requests.post(
            f"{API}/editMessageReplyMarkup",
            json={
                "chat_id": CHANNEL_1_ID,
                "message_id": message.get("message_id"),
                "reply_markup": keyboard
            },
            timeout=30
        )

        print("Button result:", response.text)

    # EXISTING DESTINATION FORWARDING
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
                "secret_token": WEBHOOK_SECRET,
                "allowed_updates": [
                    "message",
                    "channel_post",
                    "callback_query"
                ]
            },
            timeout=30
        )

        print("Webhook setup:", response.text)

    app.run(
        host="0.0.0.0",
        port=int(os.environ.get("PORT", 10000))
    )
