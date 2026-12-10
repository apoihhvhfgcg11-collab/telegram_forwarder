import os
import re
import time
import hashlib
import requests
from flask import Flask, request, jsonify

app = Flask(__name__)

# --------------------------------
# ENVIRONMENT VARIABLES
# --------------------------------

BOT_TOKEN = os.environ["BOT_TOKEN"]

CHANNEL_1_ID = int(os.environ["CHANNEL_1_ID"])

DESTINATION_IDS = [
    int(os.environ["CHANNEL_2_ID"]),
    int(os.environ["CHANNEL_3_ID"]),
    int(os.environ["CHANNEL_4_ID"])
]

MOVIE_CHANNEL_ID = int(os.environ["MOVIE_CHANNEL_ID"])
POSTER_CHANNEL_ID = int(os.environ["POSTER_CHANNEL_ID"])
ADMIN_ID = int(os.environ["ADMIN_ID"])

SUPABASE_URL = os.environ["SUPABASE_URL"].rstrip("/")
SUPABASE_KEY = os.environ["SUPABASE_SERVICE_ROLE_KEY"]

BOT_USERNAME = os.environ.get("BOT_USERNAME", "").replace("@", "")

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
# NAME NORMALIZATION
# --------------------------------

VOWELS = {
    "ಅ": "a", "ಆ": "aa", "ಇ": "i", "ಈ": "ii",
    "ಉ": "u", "ಊ": "uu", "ಋ": "ru", "ಎ": "e",
    "ಏ": "ee", "ಐ": "ai", "ಒ": "o", "ಓ": "oo",
    "ಔ": "au"
}

CONSONANTS = {
    "ಕ": "k", "ಖ": "kh", "ಗ": "g", "ಘ": "gh",
    "ಙ": "ng", "ಚ": "ch", "ಛ": "chh", "ಜ": "j",
    "ಝ": "jh", "ಞ": "ny", "ಟ": "t", "ಠ": "th",
    "ಡ": "d", "ಢ": "dh", "ಣ": "n", "ತ": "t",
    "ಥ": "th", "ದ": "d", "ಧ": "dh", "ನ": "n",
    "ಪ": "p", "ಫ": "ph", "ಬ": "b", "ಭ": "bh",
    "ಮ": "m", "ಯ": "y", "ರ": "r", "ಲ": "l",
    "ವ": "v", "ಶ": "sh", "ಷ": "sh", "ಸ": "s",
    "ಹ": "h", "ಳ": "l"
}

SIGNS = {
    "ಾ": "aa", "ಿ": "i", "ೀ": "ii",
    "ು": "u", "ೂ": "uu", "ೃ": "ru",
    "ೆ": "e", "ೇ": "ee", "ೈ": "ai",
    "ೊ": "o", "ೋ": "oo", "ೌ": "au"
}


def clean_name(name):
    name = str(name or "").strip()
    name = name.split("\n")[0].strip()

    name = re.sub(
        r"\.(mkv|mp4|avi|mov|wmv|webm|m4v)$",
        "",
        name,
        flags=re.IGNORECASE
    )

    name = re.sub(r"[_\-]+", " ", name)
    name = re.sub(r"\s+", " ", name)

    return name.strip()


def transliterate(text):
    result = []
    i = 0

    while i < len(text):
        ch = text[i]

        if ch in VOWELS:
            result.append(VOWELS[ch])

        elif ch in CONSONANTS:
            value = CONSONANTS[ch]

            if i + 1 < len(text) and text[i + 1] == "್":
                result.append(value)
                i += 1

            elif i + 1 < len(text) and text[i + 1] in SIGNS:
                result.append(value + SIGNS[text[i + 1]])
                i += 1

            else:
                result.append(value + "a")

        elif ch == "ಂ":
            result.append("n")

        elif ch == "ಃ":
            result.append("h")

        else:
            result.append(ch)

        i += 1

    return "".join(result)


def normalize(name):
    name = clean_name(name).lower()
    name = transliterate(name)
    name = re.sub(r"[^a-z0-9]", "", name)
    name = re.sub(r"([aeiou])\1+", r"\1", name)

    return name


def names_match(typed_name, file_name):
    a = normalize(typed_name)
    b = normalize(file_name)

    if not a or not b:
        return False

    if a == b:
        return True

    if len(a) >= 4 and (a in b or b in a):
        return True

    return False


# --------------------------------
# TELEGRAM API
# --------------------------------

def telegram(method, payload):
    try:
        response = requests.post(
            f"{API}/{method}",
            json=payload,
            timeout=60
        )

        result = response.json()
        print(method, result)

        return result

    except Exception as error:
        print("Telegram error:", error)
        return {"ok": False, "description": str(error)}


def send_admin(text):
    return telegram("sendMessage", {
        "chat_id": ADMIN_ID,
        "text": text
    })


def get_bot_username():
    global BOT_USERNAME

    if BOT_USERNAME:
        return BOT_USERNAME

    result = telegram("getMe", {})

    if result.get("ok"):
        BOT_USERNAME = result["result"]["username"]

    return BOT_USERNAME


# --------------------------------
# SUPABASE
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
            print("Supabase GET error:", response.text)
            return []

        return response.json()

    except Exception as error:
        print("Supabase error:", error)
        return []


def get_movie_by_id(movie_id):
    try:
        response = requests.get(
            f"{SUPABASE_URL}/rest/v1/movie_files",
            headers=HEADERS,
            params={
                "select": "id,movie_name,file_id,file_type",
                "id": f"eq.{movie_id}",
                "limit": "1"
            },
            timeout=30
        )

        if response.status_code != 200:
            print("Movie ID lookup error:", response.text)
            return None

        movies = response.json()
        return movies[0] if movies else None

    except Exception as error:
        print("Movie ID error:", error)
        return None


def save_movie(movie_name, file_id, file_type):
    movie_name = clean_name(movie_name)

    if not movie_name:
        return False

    movies = get_movies()

    for movie in movies:
        if normalize(movie.get("movie_name")) == normalize(movie_name):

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

    print("Movie inserted:", response.text)

    return response.status_code in (200, 201)


def find_movie(typed_name):
    movies = get_movies()

    matches = [
        movie for movie in movies
        if names_match(
            typed_name,
            movie.get("movie_name", "")
        )
    ]

    if len(matches) == 1:
        return matches[0]

    if len(matches) > 1:
        print("Multiple movie matches:", typed_name)

    return None


# --------------------------------
# DOWNLOAD BUTTONS
# --------------------------------

def get_buttons():
    return {
        "inline_keyboard": [
            [{
                "text": "🔻400MB Download",
                "callback_data": "download_movie"
            }],
            [{
                "text": "🔻700MB Download",
                "callback_data": "download_movie"
            }],
            [{
                "text": "🔻1.2GB 720P Download",
                "callback_data": "download_movie"
            }],
            [{
                "text": "🔻2.5GB 1080P Download",
                "callback_data": "download_movie"
            }]
        ]
    }


# --------------------------------
# ADMIN POSTER
# --------------------------------

def publish_poster(message):
    user_id = message.get("from", {}).get("id")

    if user_id != ADMIN_ID:
        return

    photos = message.get("photo", [])
    caption = message.get("caption", "").strip()

    if not photos:
        return

    if not caption:
        send_admin(
            "❌ ಫೋಟೋ ಜೊತೆಗೆ Movie ಹೆಸರನ್ನು Caption ನಲ್ಲಿ ಹಾಕಿ ಕಳುಹಿಸಿ."
        )
        return

    result = telegram("sendPhoto", {
        "chat_id": POSTER_CHANNEL_ID,
        "photo": photos[-1]["file_id"],
        "caption": caption,
        "reply_markup": get_buttons()
    })

    if result.get("ok"):
        send_admin(
            "✅ ಪೋಸ್ಟರ್ ಚಾನೆಲ್‌ಗೆ ಹೋಗಿದೆ!\n" + clean_name(caption)
        )
    else:
        send_admin("❌ ಪೋಸ್ಟರ್ ಕಳುಹಿಸಲು ಆಗಲಿಲ್ಲ:\n" + str(result))


# --------------------------------
# PRIVATE MOVIE FILE INDEXING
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
        print("Filename missing")
        return

    success = save_movie(movie_name, file_id, file_type)
    print("INDEX RESULT:", movie_name, success)


# --------------------------------
# DOWNLOAD BUTTON CALLBACK
# --------------------------------

def handle_download(callback):
    callback_id = callback.get("id")

    message = callback.get("message", {})
    caption = message.get("caption", "").strip()

    if not caption:
        telegram("answerCallbackQuery", {
            "callback_query_id": callback_id,
            "text": "Movie ಹೆಸರು ಸಿಗಲಿಲ್ಲ.",
            "show_alert": True
        })
        return

    movie = find_movie(clean_name(caption))

    if not movie:
        telegram("answerCallbackQuery", {
            "callback_query_id": callback_id,
            "text": "Movie ಫೈಲ್ ಸಿಗಲಿಲ್ಲ ಅಥವಾ ಒಂದಕ್ಕಿಂತ ಹೆಚ್ಚು ಮ್ಯಾಚ್ ಇದೆ.",
            "show_alert": True
        })
        return

    username = get_bot_username()

    if not username:
        telegram("answerCallbackQuery", {
            "callback_query_id": callback_id,
            "text": "Bot username ಸಿಗಲಿಲ್ಲ. Admin ಸಂಪರ್ಕಿಸಿ.",
            "show_alert": True
        })
        return

    # Open bot with selected movie ID
    deep_link = (
        f"https://t.me/{username}?start=movie_{movie['id']}"
    )

    result = telegram("answerCallbackQuery", {
        "callback_query_id": callback_id,
        "text": "Join Request ತೆರೆಯಲಾಗುತ್ತಿದೆ...",
        "url": deep_link
    })

    if not result.get("ok"):
        print("Deep link callback error:", result)


# --------------------------------
# START: SHOW JOIN REQUEST BUTTON
# --------------------------------

def handle_start(message):
    chat_id = message["chat"]["id"]
    text = message.get("text", "")

    parts = text.split(maxsplit=1)

    if len(parts) < 2 or not parts[1].startswith("movie_"):
        telegram("sendMessage", {
            "chat_id": chat_id,
            "text": "🎬 Movie Download Bot Ready."
        })
        return

    try:
        movie_id = int(parts[1].replace("movie_", "", 1))
    except ValueError:
        telegram("sendMessage", {
            "chat_id": chat_id,
            "text": "❌ ತಪ್ಪಾದ Movie Link."
        })
        return

    movie = get_movie_by_id(movie_id)

    if not movie:
        telegram("sendMessage", {
            "chat_id": chat_id,
            "text": "❌ Movie ಫೈಲ್ ಸಿಗಲಿಲ್ಲ."
        })
        return

    # Create unique join-request link for this user and movie
    invite_name = f"m{movie_id}u{chat_id}"

    invite = telegram("createChatInviteLink", {
        "chat_id": MOVIE_CHANNEL_ID,
        "name": invite_name[:32],
        "creates_join_request": True,
        "expire_date": int(time.time()) + 3600
    })

    if not invite.get("ok"):
        telegram("sendMessage", {
            "chat_id": chat_id,
            "text": "❌ Join Request Link ರಚಿಸಲು ಆಗಲಿಲ್ಲ.\n"
                    "Bot ಗೆ Movie Channel ನಲ್ಲಿ Invite Users permission ಇರಬೇಕು."
        })
        print("Invite creation failed:", invite)
        return

    invite_url = invite["result"]["invite_link"]

    telegram("sendMessage", {
        "chat_id": chat_id,
        "text": (
            "🎬 " + movie["movie_name"] +
            "\n\nಕೆಳಗಿನ Join Request ಬಟನ್ ಒತ್ತಿ."
        ),
        "reply_markup": {
            "inline_keyboard": [[
                {
                    "text": "🙋 Join Request",
                    "url": invite_url
                }
            ]]
        }
    })


# --------------------------------
# JOIN REQUEST: AUTO APPROVE + SEND FILE
# --------------------------------

def handle_join_request(join_request):
    chat = join_request.get("chat", {})
    user = join_request.get("from", {})
    invite = join_request.get("invite_link") or {}

    if chat.get("id") != MOVIE_CHANNEL_ID:
        return

    user_id = user.get("id")
    invite_name = invite.get("name", "")

    # Read movie ID and user ID from the unique invite link name
    match = re.fullmatch(r"m(\d+)u(\d+)", invite_name)

    if not match:
        print("Unknown join request link:", invite_name)
        return

    movie_id = int(match.group(1))
    expected_user_id = int(match.group(2))

    if user_id != expected_user_id:
        print("Join request user mismatch:", user_id, expected_user_id)
        return

    movie = get_movie_by_id(movie_id)

    if not movie:
        print("Movie not found for join request:", movie_id)
        return

    # Automatically approve the request
    approval = telegram("approveChatJoinRequest", {
        "chat_id": MOVIE_CHANNEL_ID,
        "user_id": user_id
    })

    if not approval.get("ok"):
        print("Join request approval failed:", approval)
        return

    # Send selected movie directly to user's private chat
    if movie.get("file_type") == "video":
        method = "sendVideo"
        file_field = "video"
    else:
        method = "sendDocument"
        file_field = "document"

    result = telegram(method, {
        "chat_id": user_id,
        file_field: movie["file_id"],
        "caption": movie["movie_name"]
    })

    if result.get("ok"):
        print("MOVIE SENT:", movie["movie_name"], "TO:", user_id)
    else:
        print("MOVIE DELIVERY ERROR:", result)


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

    # JOIN REQUEST
    join_request = data.get("chat_join_request")

    if join_request:
        handle_join_request(join_request)
        return jsonify({"ok": True})

    # PRIVATE MESSAGES
    message = data.get("message")

    if message:
        user_id = message.get("from", {}).get("id")
        chat_type = message.get("chat", {}).get("type")
        text = message.get("text", "")

        if text.startswith("/start"):
            handle_start(message)
            return jsonify({"ok": True})

        if user_id == ADMIN_ID and chat_type == "private":
            if message.get("photo"):
                publish_poster(message)

        return jsonify({"ok": True})

    # CHANNEL POSTS
    channel_post = data.get("channel_post")

    if channel_post:
        source_id = channel_post.get("chat", {}).get("id")

        # PRIVATE MOVIE CHANNEL: INDEX FILES
        if source_id == MOVIE_CHANNEL_ID:
            index_movie_file(channel_post)
            return jsonify({"ok": True})

        # OLD FORWARD SYSTEM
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
# WEBHOOK SETUP
# --------------------------------

def setup_webhook():
    render_url = os.environ.get("RENDER_EXTERNAL_URL")

    if not render_url:
        print("RENDER_EXTERNAL_URL not found")
        return

    response = requests.post(
        f"{API}/setWebhook",
        json={
            "url": render_url.rstrip("/") + "/webhook",
            "secret_token": WEBHOOK_SECRET,
            "allowed_updates": [
                "message",
                "channel_post",
                "callback_query",
                "chat_join_request"
            ]
        },
        timeout=30
    )

    print("Webhook setup:", response.text)


setup_webhook()


# --------------------------------
# SERVER
# --------------------------------

if __name__ == "__main__":
    app.run(
        host="0.0.0.0",
        port=int(os.environ.get("PORT", 10000))
    )
