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

DEFAULT_SUPABASE_URL = "https://quxujoevwmnifmzxulbt.supabase.co"

raw_supabase_url = os.environ.get(
    "SUPABASE_URL", ""
).strip().rstrip("/")

if (
    raw_supabase_url.startswith("https://")
    and raw_supabase_url.endswith(".supabase.co")
):
    SUPABASE_URL = raw_supabase_url
else:
    print(
        "WARNING: Invalid SUPABASE_URL. Using configured project URL:",
        DEFAULT_SUPABASE_URL
    )
    SUPABASE_URL = DEFAULT_SUPABASE_URL

SUPABASE_KEY = os.environ[
    "SUPABASE_SERVICE_ROLE_KEY"
].strip()

BOT_USERNAME = os.environ.get(
    "BOT_USERNAME", "im_love_bot_bot"
).replace("@", "").strip()

CHANNEL_INVITE_LINK = "https://t.me/+ymy9RyzlM6sxNDE1"

API = f"https://api.telegram.org/bot{BOT_TOKEN}"

WEBHOOK_SECRET = hashlib.sha256(
    BOT_TOKEN.encode()
).hexdigest()

HEADERS = {
    "apikey": SUPABASE_KEY,
    "Content-Type": "application/json"
}

if not SUPABASE_KEY.startswith("sb_secret_"):
    HEADERS["Authorization"] = f"Bearer {SUPABASE_KEY}"

print("Bot starting...")
print("Movie Channel ID:", MOVIE_CHANNEL_ID)
print("Poster Channel ID:", POSTER_CHANNEL_ID)
print("Supabase URL:", SUPABASE_URL)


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

        try:
            result = response.json()
        except Exception:
            result = {
                "ok": False,
                "description": response.text
            }

        print(
            "TELEGRAM API:",
            method,
            "STATUS:",
            response.status_code,
            "RESULT:",
            result
        )

        return result

    except Exception as error:
        print("TELEGRAM REQUEST ERROR:", method, str(error))

        return {
            "ok": False,
            "description": str(error)
        }


def send_admin(text):
    return telegram("sendMessage", {
        "chat_id": ADMIN_ID,
        "text": text
    })


# --------------------------------
# SUPABASE MOVIES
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
            print(
                "SUPABASE MOVIES GET ERROR:",
                response.status_code,
                response.text
            )
            return None

        return response.json()

    except Exception as error:
        print("SUPABASE MOVIES ERROR:", error)
        return None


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
            print(
                "MOVIE LOOKUP ERROR:",
                response.status_code,
                response.text
            )
            return None

        movies = response.json()
        return movies[0] if movies else None

    except Exception as error:
        print("MOVIE ID ERROR:", error)
        return None


def save_movie(movie_name, file_id, file_type):
    movie_name = clean_name(movie_name)

    if not movie_name:
        return False

    movies = get_movies()

    if movies is None:
        print("DATABASE LOOKUP FAILED.")
        return False

    for movie in movies:
        if normalize(movie.get("movie_name")) == normalize(movie_name):
            try:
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

                print(
                    "MOVIE UPDATED:",
                    response.status_code,
                    response.text
                )

                return response.status_code in (200, 204)

            except Exception as error:
                print("MOVIE UPDATE ERROR:", error)
                return False

    try:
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

        print(
            "MOVIE INSERTED:",
            response.status_code,
            response.text
        )

        return response.status_code in (200, 201)

    except Exception as error:
        print("MOVIE INSERT ERROR:", error)
        return False


def find_movie(typed_name):
    movies = get_movies()

    if movies is None:
        return None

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
        print("MULTIPLE MOVIE MATCHES:", typed_name)

    return None


# --------------------------------
# SUPABASE PENDING DOWNLOADS
# --------------------------------

def save_pending_download(user_id, movie_id):
    try:
        response = requests.post(
            f"{SUPABASE_URL}/rest/v1/pending_downloads",
            headers={
                **HEADERS,
                "Prefer": "resolution=merge-duplicates,return=minimal"
            },
            params={
                "on_conflict": "user_id"
            },
            json={
                "user_id": int(user_id),
                "movie_id": int(movie_id)
            },
            timeout=30
        )

        print(
            "PENDING SAVE:",
            "USER:",
            user_id,
            "MOVIE:",
            movie_id,
            "STATUS:",
            response.status_code,
            "RESPONSE:",
            response.text
        )

        return response.status_code in (200, 201, 204)

    except Exception as error:
        print("PENDING SAVE ERROR:", error)
        return False


def get_pending_download(user_id):
    try:
        response = requests.get(
            f"{SUPABASE_URL}/rest/v1/pending_downloads",
            headers=HEADERS,
            params={
                "select": "user_id,movie_id,created_at",
                "user_id": f"eq.{user_id}",
                "limit": "1"
            },
            timeout=30
        )

        print(
            "PENDING LOOKUP:",
            "USER:",
            user_id,
            "STATUS:",
            response.status_code,
            "RESPONSE:",
            response.text
        )

        if response.status_code != 200:
            return None

        rows = response.json()
        return rows[0] if rows else None

    except Exception as error:
        print("PENDING LOOKUP ERROR:", error)
        return None


def delete_pending_download(user_id):
    try:
        response = requests.delete(
            f"{SUPABASE_URL}/rest/v1/pending_downloads",
            headers=HEADERS,
            params={
                "user_id": f"eq.{user_id}"
            },
            timeout=30
        )

        print(
            "PENDING DELETE:",
            response.status_code,
            response.text
        )

        return response.status_code in (200, 204)

    except Exception as error:
        print("PENDING DELETE ERROR:", error)
        return False


# --------------------------------
# FOUR DOWNLOAD BUTTONS
# --------------------------------

def get_buttons(movie_id):
    deep_link = (
        f"https://t.me/{BOT_USERNAME}?start=movie_{movie_id}"
    )

    return {
        "inline_keyboard": [
            [{
                "text": "🔻400MB Download",
                "url": deep_link
            }],
            [{
                "text": "🔻700MB Download",
                "url": deep_link
            }],
            [{
                "text": "🔻1.2GB 720P Download",
                "url": deep_link
            }],
            [{
                "text": "🔻2.5GB 1080P Download",
                "url": deep_link
            }]
        ]
    }


# --------------------------------
# ADMIN POSTER
# --------------------------------

def publish_poster(message):
    user_id = message.get("from", {}).get("id")

    if user_id != ADMIN_ID:
        print("POSTER IGNORED: NOT ADMIN:", user_id)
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

    movie = find_movie(clean_name(caption))

    if not movie:
        send_admin(
            "❌ ಈ Movie ಫೈಲ್ Database ನಲ್ಲಿ ಸಿಗಲಿಲ್ಲ.\n\n"
            "ಮೊದಲು Movie ಫೈಲ್ ಅನ್ನು Private Movie Channel ಗೆ ಹಾಕಿ.\n"
            "ಫೈಲ್ Index ಆದ ನಂತರ Poster ಕಳುಹಿಸಿ."
        )
        return

    result = telegram("sendPhoto", {
        "chat_id": POSTER_CHANNEL_ID,
        "photo": photos[-1]["file_id"],
        "caption": caption,
        "reply_markup": get_buttons(movie["id"])
    })

    if result.get("ok"):
        send_admin(
            "✅ ಪೋಸ್ಟರ್ ಚಾನೆಲ್‌ಗೆ ಹೋಗಿದೆ!\n"
            + clean_name(caption)
        )
    else:
        send_admin(
            "❌ ಪೋಸ್ಟರ್ ಕಳುಹಿಸಲು ಆಗಲಿಲ್ಲ:\n"
            + str(result)
        )


# --------------------------------
# PRIVATE MOVIE CHANNEL INDEXING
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
        print("INDEX SKIPPED: NO DOCUMENT OR VIDEO")
        return

    if not file_name:
        file_name = message.get("caption", "")

    movie_name = clean_name(file_name)

    if not movie_name:
        print("FILENAME MISSING")
        return

    success = save_movie(movie_name, file_id, file_type)

    print("INDEX RESULT:", movie_name, success)


# --------------------------------
# START: ONLY JOIN REQUEST BUTTON
# --------------------------------

def handle_start(message):
    chat_id = message["chat"]["id"]
    user_id = message.get("from", {}).get("id")
    text = message.get("text", "")

    print(
        "START RECEIVED:",
        "CHAT ID:",
        chat_id,
        "USER ID:",
        user_id,
        "TEXT:",
        text
    )

    parts = text.split(maxsplit=1)

    if len(parts) < 2 or not parts[1].startswith("movie_"):
        telegram("sendMessage", {
            "chat_id": chat_id,
            "text": "🎬 Movie Download Bot Ready."
        })
        return

    try:
        movie_id = int(
            parts[1].replace("movie_", "", 1)
        )

    except ValueError:
        telegram("sendMessage", {
            "chat_id": chat_id,
            "text": "❌ ತಪ್ಪಾದ Movie Link."
        })
        return

    movie = get_movie_by_id(movie_id)

    if not movie:
        print("START ERROR: MOVIE NOT FOUND:", movie_id)

        telegram("sendMessage", {
            "chat_id": chat_id,
            "text": "❌ Movie ಫೈಲ್ ಸಿಗಲಿಲ್ಲ."
        })
        return

    saved = save_pending_download(user_id, movie_id)

    if not saved:
        print("START ERROR: PENDING SAVE FAILED")

        telegram("sendMessage", {
            "chat_id": chat_id,
            "text": "❌ Movie ಆಯ್ಕೆ ಉಳಿಸಲು ಆಗಲಿಲ್ಲ. ಮತ್ತೆ ಪ್ರಯತ್ನಿಸಿ."
        })
        return

    print(
        "MOVIE SELECTION SAVED:",
        "USER:",
        user_id,
        "MOVIE:",
        movie_id,
        "NAME:",
        movie.get("movie_name")
    )

    telegram("sendMessage", {
        "chat_id": chat_id,
        "text": "\u2063",
        "reply_markup": {
            "inline_keyboard": [[
                {
                    "text": "🙋 Join Request",
                    "url": CHANNEL_INVITE_LINK
                }
            ]]
        }
    })


# --------------------------------
# SEND MOVIE TO USER
# --------------------------------

def deliver_movie_to_user(user_id, movie):
    file_id = movie.get("file_id")
    movie_name = movie.get("movie_name", "Movie")
    file_type = movie.get("file_type")

    if not file_id:
        print("DELIVERY FAILED: FILE ID IS EMPTY")

        send_admin(
            "❌ Database ನಲ್ಲಿ Movie File ID ಖಾಲಿಯಾಗಿದೆ.\n"
            f"Movie: {movie_name}"
        )
        return False

    # First try the original file type
    if file_type == "video":
        method = "sendVideo"
        field = "video"
    else:
        method = "sendDocument"
        field = "document"

    result = telegram(method, {
        "chat_id": user_id,
        field: file_id,
        "caption": movie_name
    })

    # If sendVideo fails, retry the same file as a document
    if not result.get("ok") and method == "sendVideo":
        print(
            "SEND VIDEO FAILED. RETRYING AS DOCUMENT:",
            result
        )

        result = telegram("sendDocument", {
            "chat_id": user_id,
            "document": file_id,
            "caption": movie_name
        })

    if result.get("ok"):
        print(
            "MOVIE SENT SUCCESSFULLY:",
            movie_name,
            "TO USER:",
            user_id
        )
        return True

    print("MOVIE DELIVERY FAILED:", result)

    send_admin(
        "❌ Movie ಕಳುಹಿಸಲು ಆಗಲಿಲ್ಲ.\n"
        f"User ID: {user_id}\n"
        f"Movie: {movie_name}\n"
        f"Telegram Error: {result}"
    )

    return False


# --------------------------------
# AUTO APPROVE + SEND MOVIE
# --------------------------------

def handle_join_request(join_request):
    chat = join_request.get("chat", {})
    user = join_request.get("from", {})

    received_channel_id = chat.get("id")
    user_id = user.get("id")

    print("--------------------------------")
    print("JOIN REQUEST RECEIVED")
    print("REQUEST CHANNEL ID:", received_channel_id)
    print("EXPECTED CHANNEL ID:", MOVIE_CHANNEL_ID)
    print("REQUEST USER ID:", user_id)
    print("REQUEST USERNAME:", user.get("username"))
    print("--------------------------------")

    if str(received_channel_id) != str(MOVIE_CHANNEL_ID):
        print(
            "JOIN REQUEST IGNORED: CHANNEL ID DOES NOT MATCH",
            received_channel_id,
            MOVIE_CHANNEL_ID
        )
        return

    if not user_id:
        print("JOIN REQUEST ERROR: USER ID MISSING")
        return

    pending = get_pending_download(user_id)

    if not pending:
        print("NO PENDING MOVIE FOR USER:", user_id)

        send_admin(
            "⚠️ Join Request ಬಂದಿದೆ, ಆದರೆ Pending Movie ಸಿಗಲಿಲ್ಲ.\n"
            f"User ID: {user_id}\n"
            "Download ಬಟನ್ ಒತ್ತಿ ಮತ್ತೆ ಪ್ರಯತ್ನಿಸಿ."
        )
        return

    movie_id = pending.get("movie_id")

    if not movie_id:
        print("PENDING ROW HAS NO MOVIE ID:", pending)
        return

    print(
        "PENDING MOVIE FOUND:",
        "USER:",
        user_id,
        "MOVIE:",
        movie_id
    )

    movie = get_movie_by_id(movie_id)

    if not movie:
        print("MOVIE NOT FOUND IN DATABASE:", movie_id)

        send_admin(
            "❌ Pending Movie Database ನಲ್ಲಿ ಸಿಗಲಿಲ್ಲ.\n"
            f"User ID: {user_id}\n"
            f"Movie ID: {movie_id}"
        )
        return

    print(
        "MOVIE FOUND:",
        movie.get("movie_name"),
        "FILE TYPE:",
        movie.get("file_type"),
        "FILE ID EXISTS:",
        bool(movie.get("file_id"))
    )

    # Approve join request
    approval = telegram("approveChatJoinRequest", {
        "chat_id": MOVIE_CHANNEL_ID,
        "user_id": user_id
    })

    if not approval.get("ok"):
        print("APPROVAL FAILED:", approval)

        send_admin(
            "❌ Join Request Approve ಆಗಲಿಲ್ಲ.\n"
            f"User ID: {user_id}\n"
            + str(approval)
        )
        return

    print("JOIN REQUEST APPROVED:", user_id)

    # Send the movie file to the user's private bot chat
    delivered = deliver_movie_to_user(user_id, movie)

    if delivered:
        delete_pending_download(user_id)

        send_admin(
            "✅ Movie ಕಳುಹಿಸಲಾಗಿದೆ!\n"
            f"Movie: {movie['movie_name']}\n"
            f"User ID: {user_id}"
        )
    else:
        print(
            "MOVIE NOT DELIVERED. PENDING ROW KEPT FOR RETRY:",
            user_id
        )


# --------------------------------
# WEBHOOK
# --------------------------------

@app.route("/", methods=["GET"])
def home():
    return "Telegram Movie Bot is Running!"


@app.route("/webhook", methods=["POST"])
def webhook():

    print("WEBHOOK REQUEST ARRIVED")

    secret = request.headers.get(
        "X-Telegram-Bot-Api-Secret-Token"
    )

    if secret != WEBHOOK_SECRET:
        print("WEBHOOK ERROR: SECRET TOKEN DOES NOT MATCH")
        return jsonify({"ok": False}), 403

    data = request.get_json(silent=True) or {}

    print("WEBHOOK UPDATE RECEIVED. KEYS:", list(data.keys()))

    # JOIN REQUEST
    join_request = data.get("chat_join_request")

    if join_request:
        print("WEBHOOK: CHAT JOIN REQUEST UPDATE FOUND")

        try:
            handle_join_request(join_request)
        except Exception as error:
            print("JOIN REQUEST HANDLER CRASH:", repr(error))

            send_admin(
                "❌ Join Request Handler Error:\n" + str(error)
            )

        return jsonify({"ok": True})

    # PRIVATE MESSAGES
    message = data.get("message")

    if message:
        user_id = message.get("from", {}).get("id")
        chat_type = message.get("chat", {}).get("type")
        text = message.get("text", "")

        print(
            "PRIVATE MESSAGE:",
            "USER:",
            user_id,
            "CHAT TYPE:",
            chat_type,
            "TEXT:",
            text
        )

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

        print("CHANNEL POST RECEIVED:", source_id)

        # INDEX PRIVATE MOVIE CHANNEL FILES
        if str(source_id) == str(MOVIE_CHANNEL_ID):
            print("MOVIE CHANNEL FILE RECEIVED")
            index_movie_file(channel_post)
            return jsonify({"ok": True})

        # PRESERVE OLD FORWARD SYSTEM
        if str(source_id) == str(CHANNEL_1_ID):
            message_id = channel_post.get("message_id")

            for destination in DESTINATION_IDS:
                telegram("copyMessage", {
                    "chat_id": destination,
                    "from_chat_id": CHANNEL_1_ID,
                    "message_id": message_id
                })

            return jsonify({"ok": True})

    print("WEBHOOK UPDATE: NO MATCHING HANDLER")
    return jsonify({"ok": True})


# --------------------------------
# WEBHOOK SETUP
# --------------------------------

def setup_webhook():
    render_url = os.environ.get("RENDER_EXTERNAL_URL")

    if not render_url:
        print("RENDER_EXTERNAL_URL NOT FOUND")
        return

    try:
        response = requests.post(
            f"{API}/setWebhook",
            json={
                "url": render_url.rstrip("/") + "/webhook",
                "secret_token": WEBHOOK_SECRET,
                "allowed_updates": [
                    "message",
                    "channel_post",
                    "chat_join_request"
                ]
            },
            timeout=30
        )

        print("WEBHOOK SETUP:", response.text)

        info = requests.get(
            f"{API}/getWebhookInfo",
            timeout=30
        )

        print("WEBHOOK INFO:", info.text)

    except Exception as error:
        print("WEBHOOK SETUP ERROR:", error)


setup_webhook()


# --------------------------------
# SERVER
# --------------------------------

if __name__ == "__main__":
    app.run(
        host="0.0.0.0",
        port=int(os.environ.get("PORT", 10000))
    )
