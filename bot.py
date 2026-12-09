import os
import re
import hashlib
import requests
from urllib.parse import quote
from flask import Flask, request, jsonify

app = Flask(__name__)

BOT_TOKEN = os.environ["BOT_TOKEN"]
CHANNEL_1_ID = int(os.environ["CHANNEL_1_ID"])

DESTINATION_IDS = [
    int(os.environ["CHANNEL_2_ID"]),
    int(os.environ["CHANNEL_3_ID"]),
    int(os.environ["CHANNEL_4_ID"])
]

ADMIN_ID = int(os.environ["ADMIN_ID"])
MOVIE_CHANNEL_ID = int(os.environ["MOVIE_CHANNEL_ID"])

SUPABASE_URL = os.environ["SUPABASE_URL"].rstrip("/")
SUPABASE_KEY = os.environ["SUPABASE_SERVICE_ROLE_KEY"]

API = f"https://api.telegram.org/bot{BOT_TOKEN}"

WEBHOOK_SECRET = hashlib.sha256(
    BOT_TOKEN.encode()
).hexdigest()

HEADERS = {
    "apikey": SUPABASE_KEY,
    "Authorization": f"Bearer {SUPABASE_KEY}",
    "Content-Type": "application/json"
}


# --------------------------------
# MOVIE NAME NORMALIZATION
# --------------------------------

def clean_name(name):
    name = str(name or "").split("\n")[0].strip()
    name = re.sub(
        r"\.(mkv|mp4|avi|mov|wmv|webm|m4v)$",
        "",
        name,
        flags=re.IGNORECASE
    )
    name = re.sub(r"[_\-]+", " ", name)
    name = re.sub(r"\s+", " ", name)
    return name.strip()


# Kannada to English transliteration
KANNADA = {
    "ಅ":"a", "ಆ":"aa", "ಇ":"i", "ಈ":"ii",
    "ಉ":"u", "ಊ":"uu", "ಋ":"ru", "ಎ":"e",
    "ಏ":"ee", "ಐ":"ai", "ಒ":"o", "ಓ":"oo",
    "ಔ":"au",

    "ಕ":"k", "ಖ":"kh", "ಗ":"g", "ಘ":"gh", "ಙ":"ng",
    "ಚ":"ch", "ಛ":"chh", "ಜ":"j", "ಝ":"jh", "ಞ":"ny",
    "ಟ":"t", "ಠ":"th", "ಡ":"d", "ಢ":"dh", "ಣ":"n",
    "ತ":"t", "ಥ":"th", "ದ":"d", "ಧ":"dh", "ನ":"n",
    "ಪ":"p", "ಫ":"ph", "ಬ":"b", "ಭ":"bh", "ಮ":"m",
    "ಯ":"y", "ರ":"r", "ಲ":"l", "ವ":"v",
    "ಶ":"sh", "ಷ":"sh", "ಸ":"s", "ಹ":"h", "ಳ":"l",
    "ೞ":"zh",

    "ಾ":"aa", "ಿ":"i", "ೀ":"ii", "ು":"u", "ೂ":"uu",
    "ೃ":"ru", "ೆ":"e", "ೇ":"ee", "ೈ":"ai",
    "ೊ":"o", "ೋ":"oo", "ೌ":"au",
    "ಂ":"m", "ಃ":"h"
}


def transliterate(text):
    result = []
    i = 0

    while i < len(text):
        ch = text[i]

        if ch in KANNADA:
            value = KANNADA[ch]

            # Consonant with vowel sign or virama
            if ch in "ಕಖಗಘಙಚಛಜಝಞಟಠಡಢಣತಥದಧನಪಫಬಭಮಯರಲವಶಷಸಹಳೞ":
                if i + 1 < len(text):
                    nxt = text[i + 1]

                    if nxt == "್":
                        result.append(value)
                        i += 2
                        continue

                    if nxt in KANNADA and nxt in "ಾಿೀುೂೃೆೇೈೊೋೌ":
                        result.append(value + KANNADA[nxt])
                        i += 2
                        continue

                result.append(value + "a")
            else:
                result.append(value)

        elif ch == "್":
            pass
        else:
            result.append(ch)

        i += 1

    return "".join(result)


def normalize_for_match(name):
    name = clean_name(name).lower()
    name = transliterate(name)
    name = re.sub(r"[^a-z0-9]", "", name)

    # Kannada long vowels and English spellings
    name = re.sub(r"([aeiou])\1+", r"\1", name)

    return name


def names_match(first, second):
    a = clean_name(first).lower()
    b = clean_name(second).lower()

    if not a or not b:
        return False

    if a == b:
        return True

    return normalize_for_match(a) == normalize_for_match(b)


# --------------------------------
# TELEGRAM HELPERS
# --------------------------------

def telegram(method, payload):
    try:
        response = requests.post(
            f"{API}/{method}",
            json=payload,
            timeout=60
        )
        print(method, response.text)
        return response.json()
    except Exception as error:
        print("Telegram error:", error)
        return {"ok": False}


def admin_message(text):
    telegram("sendMessage", {
        "chat_id": ADMIN_ID,
        "text": text
    })


# --------------------------------
# SUPABASE MOVIE DATABASE
# --------------------------------

def get_movies():
    try:
        response = requests.get(
            f"{SUPABASE_URL}/rest/v1/movie_files",
            headers=HEADERS,
            params={
                "select": "id,movie_name,file_id,file_type",
                "limit": "10000"
            },
            timeout=30
        )

        if response.status_code != 200:
            print("Supabase read error:", response.text)
            return []

        return response.json()

    except Exception as error:
        print("Supabase error:", error)
        return []


def save_movie(movie_name, file_id, file_type):
    movie_name = clean_name(movie_name)

    if not movie_name:
        return False

    movies = get_movies()

    for movie in movies:
        if names_match(movie.get("movie_name"), movie_name):
            response = requests.patch(
                f"{SUPABASE_URL}/rest/v1/movie_files",
                headers=HEADERS,
                params={"id": f"eq.{movie['id']}"},
                json={
                    "movie_name": movie_name,
                    "file_id": file_id,
                    "file_type": file_type
                },
                timeout=30
            )

            print("Movie updated:", response.text)
            return response.status_code in (200, 204)

    response = requests.post(
        f"{SUPABASE_URL}/rest/v1/movie_files",
        headers=HEADERS,
        json={
            "movie_name": movie_name,
            "file_id": file_id,
            "file_type": file_type
        },
        timeout=30
    )

    print("Movie saved:", response.text)
    return response.status_code in (200, 201)


def find_movie(title):
    movies = get_movies()

    for movie in movies:
        if names_match(title, movie.get("movie_name")):
            return movie

    return None


# --------------------------------
# DOWNLOAD BUTTONS
# --------------------------------

def movie_buttons():
    return {
        "inline_keyboard": [
            [
                {
                    "text": "🔻400MB Download",
                    "callback_data": "download_movie"
                }
            ],
            [
                {
                    "text": "🔻700MB Download",
                    "callback_data": "download_movie"
                }
            ],
            [
                {
                    "text": "🔻1.2GB 720P Download",
                    "callback_data": "download_movie"
                }
            ],
            [
                {
                    "text": "🔻2.5GB 1080P Download",
                    "callback_data": "download_movie"
                }
            ]
        ]
    }


# --------------------------------
# ADMIN POSTER TO CHANNEL 1
# --------------------------------

def publish_poster(message):
    user = message.get("from", {})

    if user.get("id") != ADMIN_ID:
        return

    photos = message.get("photo", [])
    caption = message.get("caption", "").strip()

    if not photos:
        return

    if not caption:
        admin_message(
            "❌ ಫೋಟೋ ಜೊತೆಗೆ Movie ಹೆಸರನ್ನು Caption ನಲ್ಲಿ ಹಾಕಿ ಕಳುಹಿಸಿ."
        )
        return

    movie_name = clean_name(caption)

    result = telegram("sendPhoto", {
        "chat_id": CHANNEL_1_ID,
        "photo": photos[-1]["file_id"],
        "caption": caption,
        "reply_markup": movie_buttons()
    })

    if result.get("ok"):
        admin_message(
            "✅ Movie ಪೋಸ್ಟ್ Channel 1 ಗೆ ಯಶಸ್ವಿಯಾಗಿ ಕಳುಹಿಸಲಾಗಿದೆ!\n"
            f"Movie: {movie_name}"
        )
    else:
        admin_message(
            "❌ Channel 1 ಗೆ ಪೋಸ್ಟ್ ಕಳುಹಿಸಲು ಆಗಲಿಲ್ಲ.\n"
            + str(result)
        )


# --------------------------------
# PRIVATE MOVIE CHANNEL FILE INDEX
# --------------------------------

def index_movie_file(message):
    document = message.get("document")
    video = message.get("video")

    if document:
        file_id = document.get("file_id")
        file_name = document.get("file_name", "")
        file_type = "document"

    elif video:
        file_id = video.get("file_id")
        file_name = video.get("file_name", "")
        file_type = "video"

    else:
        return

    if not file_name:
        file_name = message.get("caption", "")

    movie_name = clean_name(file_name)

    if not movie_name:
        print("Movie filename missing")
        return

    success = save_movie(movie_name, file_id, file_type)

    print(
        "Movie indexed:",
        movie_name,
        success
    )


# --------------------------------
# BUTTON CLICK - SEND MOVIE
# --------------------------------

def handle_download(callback):
    callback_id = callback.get("id")
    user_id = callback.get("from", {}).get("id")

    message = callback.get("message", {})
    caption = message.get("caption", "").strip()

    if not caption:
        telegram("answerCallbackQuery", {
            "callback_query_id": callback_id,
            "text": "Movie ಹೆಸರು ಸಿಗಲಿಲ್ಲ.",
            "show_alert": True
        })
        return

    movie_name = clean_name(caption)

    movie = find_movie(movie_name)

    if not movie:
        telegram("answerCallbackQuery", {
            "callback_query_id": callback_id,
            "text": "ಈ Movie ಫೈಲ್ Private Channel ನಲ್ಲಿ ಸಿಗಲಿಲ್ಲ.",
            "show_alert": True
        })
        return

    telegram("answerCallbackQuery", {
        "callback_query_id": callback_id,
        "text": "ಫೈಲ್ ಕಳುಹಿಸಲಾಗುತ್ತಿದೆ..."
    })

    method = (
        "sendVideo"
        if movie.get("file_type") == "video"
        else "sendDocument"
    )

    result = telegram(method, {
        "chat_id": user_id,
        method.replace("send", "").lower(): movie["file_id"]
    })

    if not result.get("ok"):
        print("Delivery failed:", result)

        if "chat not found" in str(result).lower():
            telegram("answerCallbackQuery", {
                "callback_query_id": callback_id,
                "text": "ಮೊದಲು ಬಾಟ್‌ಗೆ /start ಮಾಡಿ.",
                "show_alert": True
            })


# --------------------------------
# WEBHOOK
# --------------------------------

@app.route("/", methods=["GET"])
def home():
    return "Telegram Movie Bot is Running!"


@app.route("/webhook", methods=["POST"])
def webhook():

    secret = request.headers.get(
        "X-Telegram-Bot-Api-Secret-Token"
    )

    if secret != WEBHOOK_SECRET:
        return jsonify({"ok": False}), 403

    data = request.get_json(silent=True) or {}

    # BUTTON CLICK
    callback = data.get("callback_query")

    if callback:
        if callback.get("data") == "download_movie":
            handle_download(callback)

        return jsonify({"ok": True})

    # PRIVATE MESSAGE
    message = data.get("message")

    if message:
        user_id = message.get("from", {}).get("id")
        chat_type = message.get("chat", {}).get("type")
        text = message.get("text", "")

        if text.startswith("/start"):
            telegram("sendMessage", {
                "chat_id": message["chat"]["id"],
                "text": "Welcome! Movie Download Bot is Ready."
            })
            return jsonify({"ok": True})

        # Admin poster
        if user_id == ADMIN_ID and chat_type == "private":
            if message.get("photo"):
                publish_poster(message)
                return jsonify({"ok": True})

        return jsonify({"ok": True})

    # CHANNEL POSTS
    channel_post = data.get("channel_post")

    if channel_post:
        source_id = channel_post.get("chat", {}).get("id")

        # Private movie channel - save files
        if source_id == MOVIE_CHANNEL_ID:
            index_movie_file(channel_post)
            return jsonify({"ok": True})

        # Channel 1 - copy to destination channels
        if source_id == CHANNEL_1_ID:
            message_id = channel_post.get("message_id")

            for destination in DESTINATION_IDS:
                telegram("copyMessage", {
                    "chat_id": destination,
                    "from_chat_id": CHANNEL_1_ID,
                    "message_id": message_id
                })

            return jsonify({"ok": True})

    return jsonify({"ok": True})


# --------------------------------
# START SERVER AND SET WEBHOOK
# --------------------------------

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
