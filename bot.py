import os
import re
import time
import hashlib
import threading
import requests
import unicodedata
from datetime import datetime, timezone, timedelta
from urllib.parse import quote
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

SOURCE_MOVIE_CHANNEL_ID = int(
    os.environ.get("SOURCE_MOVIE_CHANNEL_ID", "-1006026282209")
)

# SECOND PRIVATE MOVIE SOURCE CHANNEL
SOURCE_MOVIE_CHANNEL_2_ID = int(
    os.environ.get("SOURCE_MOVIE_CHANNEL_2_ID", "0")
)

SOURCE_MOVIE_CHANNEL_IDS = [SOURCE_MOVIE_CHANNEL_ID]

if SOURCE_MOVIE_CHANNEL_2_ID:
    SOURCE_MOVIE_CHANNEL_IDS.append(SOURCE_MOVIE_CHANNEL_2_ID)

MOVIE_CHANNEL_ID = int(os.environ["MOVIE_CHANNEL_ID"])
POSTER_CHANNEL_ID = int(os.environ["POSTER_CHANNEL_ID"])
ADMIN_ID = int(os.environ["ADMIN_ID"])

DEFAULT_SUPABASE_URL = "https://quxujoevwmnifmzxulbt.supabase.co"
raw_supabase_url = os.environ.get("SUPABASE_URL", "").strip().rstrip("/")

if raw_supabase_url.startswith("https://") and raw_supabase_url.endswith(".supabase.co"):
    SUPABASE_URL = raw_supabase_url
else:
    print("WARNING: Invalid SUPABASE_URL. Using default:", DEFAULT_SUPABASE_URL)
    SUPABASE_URL = DEFAULT_SUPABASE_URL

SUPABASE_KEY = os.environ["SUPABASE_SERVICE_ROLE_KEY"].strip()

HEADERS = {
    "apikey": SUPABASE_KEY,
    "Content-Type": "application/json"
}

if not SUPABASE_KEY.startswith("sb_secret_"):
    HEADERS["Authorization"] = f"Bearer {SUPABASE_KEY}"

BOT_USERNAME = os.environ.get(
    "BOT_USERNAME", "im_love_bot_bot"
).replace("@", "").strip()

CHANNEL_INVITE_LINK = "https://t.me/+EB30IZBLq6BiYWVl"
API = f"https://api.telegram.org/bot{BOT_TOKEN}"
WEBHOOK_SECRET = hashlib.sha256(BOT_TOKEN.encode()).hexdigest()
AUTO_DELETE_SECONDS = 300

print("Bot starting...")
print("Source Movie Channel ID:", SOURCE_MOVIE_CHANNEL_ID)
print("Second Source Movie Channel ID:", SOURCE_MOVIE_CHANNEL_2_ID)
print("All Source Movie Channel IDs:", SOURCE_MOVIE_CHANNEL_IDS)
print("Join Request Channel ID:", MOVIE_CHANNEL_ID)
print("Poster Channel ID:", POSTER_CHANNEL_ID)
print("Supabase URL:", SUPABASE_URL)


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
            result = {"ok": False, "description": response.text}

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
        return {"ok": False, "description": str(error)}


def send_admin(text):
    return telegram("sendMessage", {
        "chat_id": ADMIN_ID,
        "text": text
    })


# --------------------------------
# AUTO DELETE
# --------------------------------

def delete_telegram_message(chat_id, message_id):
    if not chat_id or not message_id:
        return

    try:
        result = telegram("deleteMessage", {
            "chat_id": chat_id,
            "message_id": message_id
        })
        print("AUTO DELETE RESULT:", chat_id, message_id, result)

    except Exception as error:
        print("AUTO DELETE ERROR:", error)


def schedule_delete(chat_id, message_id):
    if not chat_id or not message_id:
        return

    timer = threading.Timer(
        AUTO_DELETE_SECONDS,
        delete_telegram_message,
        args=(chat_id, message_id)
    )
    timer.daemon = True
    timer.start()


def schedule_delete_result(result, chat_id):
    if result and result.get("ok"):
        message_id = result.get("result", {}).get("message_id")
        if message_id:
            schedule_delete(chat_id, message_id)


# --------------------------------
# EXPIRED JOIN MESSAGE CLEANUP
# --------------------------------

def cleanup_expired_join_messages():
    try:
        cutoff = (
            datetime.now(timezone.utc)
            - timedelta(seconds=AUTO_DELETE_SECONDS)
        ).isoformat()

        response = requests.get(
            f"{SUPABASE_URL}/rest/v1/pending_downloads",
            headers=HEADERS,
            params={
                "select": "user_id,join_chat_id,join_message_id,created_at",
                "created_at": f"lt.{cutoff}",
                "join_message_id": "not.is.null"
            },
            timeout=30
        )

        if response.status_code != 200:
            print(
                "EXPIRED JOIN MESSAGE LOOKUP ERROR:",
                response.status_code,
                response.text
            )
            return

        for row in response.json():
            chat_id = row.get("join_chat_id")
            message_id = row.get("join_message_id")
            user_id = row.get("user_id")

            if chat_id and message_id:
                delete_telegram_message(chat_id, message_id)

                requests.delete(
                    f"{SUPABASE_URL}/rest/v1/pending_downloads",
                    headers=HEADERS,
                    params={"user_id": f"eq.{user_id}"},
                    timeout=30
                )

    except Exception as error:
        print("EXPIRED JOIN CLEANUP ERROR:", error)


# --------------------------------
# KANNADA / ENGLISH TRANSLITERATION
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
    name = unicodedata.normalize("NFKC", str(name or "")).strip()
    name = name.split("\n", 1)[0].strip()

    name = re.sub(
        r"@[A-Za-z0-9_]{2,}",
        " ",
        name
    )

    name = re.sub(
        r"\.(mkv|mp4|avi|mov|wmv|webm|m4v)$",
        "",
        name,
        flags=re.IGNORECASE
    )

    cleaned = []

    for ch in name:
        category = unicodedata.category(ch)

        if category.startswith(("L", "N", "M")):
            cleaned.append(ch)
        else:
            cleaned.append(" ")

    return re.sub(r"\s+", " ", "".join(cleaned)).strip()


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


# --------------------------------
# REMOVE FILE DETAILS / NOISE
# --------------------------------

def remove_movie_details(name):
    name = unicodedata.normalize("NFKC", str(name or "")).strip()
    name = name.split("\n", 1)[0].strip()

    name = re.sub(
        r"@[A-Za-z0-9_]{2,}",
        " ",
        name
    )

    name = re.sub(
        r"\.(mkv|mp4|avi|mov|wmv|webm|m4v)$",
        " ",
        name,
        flags=re.IGNORECASE
    )

    name = re.sub(
        r"(?i)\b[a-z0-9_.]+\s+file\s+group\b",
        " ",
        name
    )

    name = re.sub(
        r"[\(\[]\s*(?:19|20)\d{2}\s*[\)\]]",
        " ",
        name
    )

    name = re.sub(
        r"\b\d+(?:\.\d+)?\s*(?:kb|mb|gb|tb)\b",
        " ",
        name,
        flags=re.IGNORECASE
    )

    name = re.sub(
        r"\b(?:"
        r"360p|480p|540p|720p|1080p|1440p|2160p|4k|8k|"
        r"hdrip|brrip|bdrip|webrip|web\s*dl|bluray|"
        r"hdtv|dvdrip|hdr|hevc|x264|x265|h264|h265|"
        r"aac|ddp|dts|proper|repack|uncut|"
        r"predvd|pre\s*dvd|dvd|"
        r"amzn|nf|sunxt|zee5|hotstar|"
        r"kannada|english|hindi|tamil|telugu|malayalam|"
        r"ಕನ್ನಡ|ಇಂಗ್ಲಿಷ್|ಹಿಂದಿ|ತಮಿಳು|ತೆಲುಗು|ಮಲಯಾಳಂ|"
        r"kr|filmy|kan|hq|hd|fullhd|"
        r"original|sample|movie|movies"
        r")\b",
        " ",
        name,
        flags=re.IGNORECASE
    )

    name = re.sub(r"\b(?:19|20)\d{2}\b", " ", name)

    cleaned = []

    for ch in name:
        category = unicodedata.category(ch)

        if category.startswith(("L", "N", "M")):
            cleaned.append(ch)
        else:
            cleaned.append(" ")

    name = re.sub(r"\s+", " ", "".join(cleaned)).strip()
    name = re.sub(r"\s+v$", "", name, flags=re.IGNORECASE).strip()

    return name


# --------------------------------
# CANONICAL MOVIE TITLE
# --------------------------------

def movie_title_key(name):
    name = remove_movie_details(name).casefold()
    name = transliterate(name)

    name = re.sub(r"\bchapter\b", "adhyaya", name)

    name = re.sub(r"oo", "u", name)
    name = re.sub(r"aa", "a", name)
    name = re.sub(r"ii", "i", name)
    name = re.sub(r"ee", "e", name)
    name = re.sub(r"uu", "u", name)

    name = re.sub(r"chh", "ch", name)
    name = re.sub(r"kh", "k", name)
    name = re.sub(r"gh", "g", name)
    name = re.sub(r"jh", "j", name)
    name = re.sub(r"th", "t", name)
    name = re.sub(r"dh", "d", name)
    name = re.sub(r"ph", "f", name)
    name = re.sub(r"bh", "b", name)

    name = name.replace("v", "w")

    name = re.sub(r"[^a-z0-9]+", " ", name)

    words = []

    for word in name.split():
        word = re.sub(r"([aeiou])\1+", r"\1", word)
        words.append(word)

    return " ".join(words).strip()


# --------------------------------
# MOVIE NAME MATCHING
# --------------------------------

def movie_names_match(name1, name2):
    a = movie_title_key(name1)
    b = movie_title_key(name2)

    if not a or not b:
        return False

    if a == b:
        return True

    has_kannada = (
        re.search(r"[\u0C80-\u0CFF]", str(name1 or "")) or
        re.search(r"[\u0C80-\u0CFF]", str(name2 or ""))
    )

    # Kannada transliteration K / English C correction
    if has_kannada:
        if a.replace("k", "c") == b.replace("k", "c"):
            return True

    compact_a = re.sub(r"[^a-z0-9]", "", a)
    compact_b = re.sub(r"[^a-z0-9]", "", b)

    if compact_a and compact_a == compact_b:
        return True

    sorted_a = " ".join(sorted(a.split()))
    sorted_b = " ".join(sorted(b.split()))

    if sorted_a == sorted_b:
        return True

    return False


def names_match(typed_name, file_name):
    return movie_names_match(typed_name, file_name)


# --------------------------------
# POSTER TITLE EXTRACTOR
# --------------------------------

def extract_poster_title(caption):
    caption = str(caption or "").strip()
    lines = [line.strip() for line in caption.splitlines() if line.strip()]

    title_match = re.search(
        r"(?im)^[ \t]*(?:🎬[ \t]*)?Title[ \t]*[:：\-][ \t]*(.+?)[ \t]*$",
        caption
    )

    if title_match:
        title = title_match.group(1).strip()
        title = title.lstrip("-–— \u00a0").strip()

        if title and not re.match(
            r"(?i)^(?:year|quality|language|size|file\s*size|channel\s*link)\b",
            title
        ):
            print("POSTER TITLE EXTRACTED:", title)
            return clean_name(title)

    for line in lines:
        line = re.sub(r"^[ \t]*🎬[ \t]*", "", line).strip()

        if re.match(
            r"(?i)^[ \t]*Title[ \t]*[:：\-][ \t]*$",
            line
        ):
            continue

        if re.match(
            r"(?i)^(?:year|quality|language|size|file\s*size|channel\s*link)\b",
            line
        ):
            continue

        if re.match(r"^(?:19|20)\d{2}$", line):
            continue

        title = clean_name(line)

        if title:
            print("POSTER TITLE FALLBACK:", title)
            return title

    print("POSTER TITLE NOT FOUND")
    return ""


# --------------------------------
# USER DATABASE / BROADCAST
# --------------------------------

def register_user(user_id):
    try:
        response = requests.post(
            f"{SUPABASE_URL}/rest/v1/bot_users",
            headers={
                **HEADERS,
                "Prefer": "resolution=ignore-duplicates,return=minimal"
            },
            params={"on_conflict": "user_id"},
            json={"user_id": int(user_id)},
            timeout=30
        )

        print("USER REGISTER:", user_id, response.status_code, response.text)
        return response.status_code in (200, 201, 204)

    except Exception as error:
        print("USER REGISTER ERROR:", error)
        return False


def get_all_users():
    users = []
    offset = 0
    page_size = 1000

    try:
        while True:
            response = requests.get(
                f"{SUPABASE_URL}/rest/v1/bot_users",
                headers=HEADERS,
                params={
                    "select": "user_id",
                    "limit": str(page_size),
                    "offset": str(offset),
                    "order": "user_id.asc"
                },
                timeout=30
            )

            if response.status_code != 200:
                print("GET USERS ERROR:", response.status_code, response.text)
                return None

            rows = response.json()
            users.extend([
                row["user_id"] for row in rows if row.get("user_id")
            ])

            if len(rows) < page_size:
                break

            offset += page_size

        return users

    except Exception as error:
        print("GET USERS ERROR:", error)
        return None


def handle_admin_command(message):
    user_id = message.get("from", {}).get("id")
    text = message.get("text", "").strip()
    command = text.split()[0].split("@")[0] if text else ""

    if user_id != ADMIN_ID or not text:
        return False

    if command == "/users":
        users = get_all_users()

        if users is None:
            send_admin("❌ Users Database ಓದಲು ಆಗಲಿಲ್ಲ.")
        else:
            send_admin(
                "👥 BOT USERS REPORT\n\n"
                f"ಒಟ್ಟು ಬಳಕೆದಾರರು: {len(users)}"
            )

        return True

    if command == "/stats":
        users = get_all_users()
        movies = get_movies()

        if users is None:
            send_admin("❌ Users Database ಓದಲು ಆಗಲಿಲ್ಲ.")
            return True

        if movies is None:
            send_admin("❌ Movie Database ಓದಲು ಆಗಲಿಲ್ಲ.")
            return True

        send_admin(
            "📊 BOT STATISTICS\n\n"
            f"👥 ಒಟ್ಟು Users: {len(users)}\n"
            f"🎬 ಒಟ್ಟು Movie Files: {len(movies)}"
        )

        return True

    if command == "/broadcast":
        parts = text.split(maxsplit=1)

        if len(parts) < 2 or not parts[1].strip():
            send_admin(
                "❌ ಮೆಸೇಜ್ ಬರೆಯಿರಿ.\n\n"
                "ಉದಾಹರಣೆ:\n"
                "/broadcast ಹೊಸ ಸಿನಿಮಾ ಬಂದಿದೆ 🎬"
            )
            return True

        broadcast_text = parts[1].strip()
        users = get_all_users()

        if users is None:
            send_admin("❌ Users Database ಓದಲು ಆಗಲಿಲ್ಲ.")
            return True

        if not users:
            send_admin("ಯಾವುದೇ Users ಇಲ್ಲ.")
            return True

        send_admin(
            "📢 Broadcast ಪ್ರಾರಂಭವಾಗಿದೆ.\n"
            f"ಒಟ್ಟು Users: {len(users)}"
        )

        success = 0
        failed = 0

        for target_id in users:
            result = telegram("sendMessage", {
                "chat_id": target_id,
                "text": broadcast_text
            })

            if result.get("ok"):
                success += 1
            else:
                failed += 1
                print("BROADCAST FAILED:", target_id, result)

            time.sleep(0.05)

        send_admin(
            "✅ BROADCAST COMPLETED\n\n"
            f"👥 ಒಟ್ಟು Users: {len(users)}\n"
            f"✅ ಮೆಸೇಜ್ ಹೋದವರು: {success}\n"
            f"❌ ಮೆಸೇಜ್ ಹೋಗದವರು: {failed}"
        )

        return True

    return False


# --------------------------------
# MEMBERSHIP CHECK
# --------------------------------

def check_user_membership(user_id):
    result = telegram("getChatMember", {
        "chat_id": MOVIE_CHANNEL_ID,
        "user_id": user_id
    })

    if not result.get("ok"):
        print("MEMBERSHIP CHECK FAILED:", result)
        return None

    member = result.get("result", {})
    status = member.get("status")

    if status in ("creator", "administrator", "member"):
        return True

    if status == "restricted" and member.get("is_member"):
        return True

    return False


# --------------------------------
# SUPABASE MOVIES
# --------------------------------

def get_movies():
    all_movies = []
    offset = 0
    page_size = 1000

    try:
        while True:
            response = requests.get(
                f"{SUPABASE_URL}/rest/v1/movie_files",
                headers={
                    **HEADERS,
                    "Range-Unit": "items",
                    "Range": f"{offset}-{offset + page_size - 1}"
                },
                params={
                    "select": "id,movie_name,file_id,file_type,source_message_id,file_size,source_chat_id",
                    "order": "id.asc"
                },
                timeout=30
            )

            if response.status_code not in (200, 206):
                print(
                    "SUPABASE MOVIES GET ERROR:",
                    response.status_code,
                    response.text
                )
                return None

            rows = response.json()

            if not isinstance(rows, list):
                print("SUPABASE MOVIES INVALID RESPONSE:", rows)
                return None

            all_movies.extend(rows)

            if len(rows) < page_size:
                break

            offset += page_size

        print("TOTAL MOVIES LOADED:", len(all_movies))
        return all_movies

    except Exception as error:
        print("SUPABASE MOVIES ERROR:", repr(error))
        return None


def get_movie_by_id(movie_id):
    try:
        response = requests.get(
            f"{SUPABASE_URL}/rest/v1/movie_files",
            headers=HEADERS,
            params={
                "select": "id,movie_name,file_id,file_type,source_message_id,file_size,source_chat_id",
                "id": f"eq.{movie_id}",
                "limit": "1"
            },
            timeout=30
        )

        if response.status_code != 200:
            print("MOVIE LOOKUP ERROR:", response.status_code, response.text)
            return None

        movies = response.json()
        return movies[0] if movies else None

    except Exception as error:
        print("MOVIE ID ERROR:", error)
        return None


# --------------------------------
# SAVE EVERY SOURCE POST SEPARATELY
# --------------------------------

def save_movie(
    movie_name,
    file_id,
    file_type,
    source_message_id,
    file_size=None,
    source_chat_id=None
):
    movie_name = clean_name(movie_name)

    if not movie_name:
        return False

    if not source_message_id:
        print("SAVE MOVIE FAILED: SOURCE MESSAGE ID MISSING")
        return False

    if source_chat_id is None:
        source_chat_id = SOURCE_MOVIE_CHANNEL_ID

    movies = get_movies()

    if movies is None:
        return False

    existing = None

    for movie in movies:
        old_chat_id = movie.get("source_chat_id")

        if old_chat_id is None:
            old_chat_id = SOURCE_MOVIE_CHANNEL_ID

        if (
            str(old_chat_id) == str(source_chat_id)
            and str(movie.get("source_message_id")) == str(source_message_id)
        ):
            existing = movie
            break

    movie_data = {
        "movie_name": movie_name,
        "file_id": file_id,
        "file_type": file_type,
        "source_message_id": source_message_id,
        "file_size": int(file_size) if file_size is not None else None,
        "source_chat_id": int(source_chat_id)
    }

    if existing:
        try:
            response = requests.patch(
                f"{SUPABASE_URL}/rest/v1/movie_files",
                headers=HEADERS,
                params={"id": f"eq.{existing['id']}"},
                json=movie_data,
                timeout=30
            )

            print("MOVIE SOURCE UPDATED:", response.status_code, response.text)
            return response.status_code in (200, 204)

        except Exception as error:
            print("MOVIE UPDATE ERROR:", error)
            return False

    try:
        response = requests.post(
            f"{SUPABASE_URL}/rest/v1/movie_files",
            headers=HEADERS,
            json=movie_data,
            timeout=30
        )

        print("MOVIE INSERTED:", response.status_code, response.text)
        return response.status_code in (200, 201)

    except Exception as error:
        print("MOVIE INSERT ERROR:", error)
        return False


# --------------------------------
# MOVIE SEARCH
# --------------------------------

def find_movies(typed_name):
    movies = get_movies()

    if movies is None:
        return []

    # TEXT-ONLY LINK POSTS MUST NOT CREATE DOWNLOAD BUTTONS
    matches = [
        movie for movie in movies
        if movie.get("file_id")
        and names_match(typed_name, movie.get("movie_name", ""))
    ]

    matches.sort(
        key=lambda movie: (
            int(movie.get("source_message_id") or 0),
            int(movie.get("id") or 0)
        ),
        reverse=True
    )

    print(
        "ALL MOVIE MATCHES:",
        typed_name,
        "COUNT:",
        len(matches),
        [m.get("movie_name") for m in matches]
    )

    return matches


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
            params={"on_conflict": "user_id"},
            json={
                "user_id": int(user_id),
                "movie_id": int(movie_id)
            },
            timeout=30
        )

        print(
            "PENDING SAVE:",
            "USER:", user_id,
            "MOVIE:", movie_id,
            "STATUS:", response.status_code,
            "RESPONSE:", response.text
        )

        return response.status_code in (200, 201, 204)

    except Exception as error:
        print("PENDING SAVE ERROR:", error)
        return False


def update_pending_join_message(user_id, chat_id, message_id):
    try:
        response = requests.patch(
            f"{SUPABASE_URL}/rest/v1/pending_downloads",
            headers=HEADERS,
            params={"user_id": f"eq.{user_id}"},
            json={
                "join_chat_id": int(chat_id),
                "join_message_id": int(message_id)
            },
            timeout=30
        )

        print("JOIN MESSAGE ID SAVE:", response.status_code, response.text)
        return response.status_code in (200, 204)

    except Exception as error:
        print("JOIN MESSAGE SAVE ERROR:", error)
        return False


def get_pending_download(user_id):
    try:
        response = requests.get(
            f"{SUPABASE_URL}/rest/v1/pending_downloads",
            headers=HEADERS,
            params={
                "select": "user_id,movie_id,created_at,join_message_id,join_chat_id",
                "user_id": f"eq.{user_id}",
                "limit": "1"
            },
            timeout=30
        )

        print("PENDING LOOKUP:", user_id, response.status_code, response.text)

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
            params={"user_id": f"eq.{user_id}"},
            timeout=30
        )

        print("PENDING DELETE:", response.status_code, response.text)
        return response.status_code in (200, 204)

    except Exception as error:
        print("PENDING DELETE ERROR:", error)
        return False


# --------------------------------
# DAILY REQUEST TRACKING
# --------------------------------

def has_user_requested_once(user_id):
    try:
        response = requests.get(
            f"{SUPABASE_URL}/rest/v1/user_request_once",
            headers=HEADERS,
            params={
                "select": "user_id,created_at",
                "user_id": f"eq.{user_id}",
                "limit": "1"
            },
            timeout=30
        )

        print(
            "DAILY REQUEST CHECK:",
            user_id,
            response.status_code,
            response.text
        )

        if response.status_code != 200:
            return None

        rows = response.json()

        if not rows:
            return False

        created_at = rows[0].get("created_at")

        if not created_at:
            return None

        created = datetime.fromisoformat(
            created_at.replace("Z", "+00:00")
        )

        if created.tzinfo is None:
            created = created.replace(tzinfo=timezone.utc)

        india_timezone = timezone(timedelta(hours=5, minutes=30))

        created_date = created.astimezone(india_timezone).date()
        today_date = datetime.now(india_timezone).date()

        return created_date == today_date

    except Exception as error:
        print("DAILY REQUEST CHECK ERROR:", error)
        return None


def save_user_request_once(user_id):
    try:
        response = requests.post(
            f"{SUPABASE_URL}/rest/v1/user_request_once",
            headers={
                **HEADERS,
                "Prefer": "resolution=merge-duplicates,return=minimal"
            },
            params={"on_conflict": "user_id"},
            json={
                "user_id": int(user_id),
                "created_at": datetime.now(timezone.utc).isoformat()
            },
            timeout=30
        )

        print(
            "DAILY REQUEST SAVE:",
            user_id,
            response.status_code,
            response.text
        )

        return response.status_code in (200, 201, 204)

    except Exception as error:
        print("DAILY REQUEST SAVE ERROR:", error)
        return False


# --------------------------------
# FILE SIZE - SUPPORT LARGE FILE SIZES
# --------------------------------

FILE_SIZE_CACHE = {}


def get_file_size_bytes(movie):
    if isinstance(movie, dict):
        file_id = movie.get("file_id")
        file_name = movie.get("movie_name", "")

        stored_size = movie.get("file_size")

        if stored_size is not None:
            try:
                stored_size = int(stored_size)

                if stored_size > 0:
                    if file_id:
                        FILE_SIZE_CACHE[file_id] = stored_size

                    print(
                        "STORED FILE SIZE:",
                        file_name,
                        stored_size,
                        "bytes"
                    )

                    return stored_size

            except (TypeError, ValueError):
                print("INVALID STORED FILE SIZE:", stored_size)

    else:
        file_id = None
        file_name = str(movie or "")

    if file_id and file_id in FILE_SIZE_CACHE:
        return FILE_SIZE_CACHE[file_id]

    if file_id:
        try:
            response = requests.get(
                f"{API}/getFile",
                params={"file_id": file_id},
                timeout=30
            )

            data = response.json()

            if data.get("ok"):
                file_size = data.get("result", {}).get("file_size")

                if file_size is not None:
                    file_size = int(file_size)
                    FILE_SIZE_CACHE[file_id] = file_size

                    print(
                        "REAL FILE SIZE:",
                        file_name,
                        file_size,
                        "bytes"
                    )

                    return file_size

            print("TELEGRAM FILE SIZE ERROR:", data)

        except Exception as error:
            print("FILE SIZE LOOKUP ERROR:", error)

    match = re.search(
        r"(\d+(?:\.\d+)?)\s*(KB|MB|GB|TB)\b",
        file_name,
        re.IGNORECASE
    )

    if match:
        size = float(match.group(1))
        unit = match.group(2).upper()

        multipliers = {
            "KB": 1024,
            "MB": 1024 ** 2,
            "GB": 1024 ** 3,
            "TB": 1024 ** 4
        }

        return int(size * multipliers[unit])

    return None


# --------------------------------
# POSTER METADATA
# --------------------------------

def extract_poster_metadata(caption):
    caption = str(caption or "")

    year_match = re.search(
        r"(?im)^[ \t]*(?:🗓[ \t]*)?Year[ \t]*[:：\-][ \t]*((?:19|20)\d{2})\b",
        caption
    )

    language_match = re.search(
        r"(?im)^[ \t]*(?:🎙[ \t]*)?Language[ \t]*[:：\-][ \t]*(.*?)[ \t]*$",
        caption
    )

    year = year_match.group(1).strip() if year_match else ""
    language = language_match.group(1).strip() if language_match else ""

    language = language.strip()
    language = re.sub(
        r"^[^\w\u0C80-\u0CFF]+|[^\w\u0C80-\u0CFF]+$",
        "",
        language
    ).strip()

    if language.casefold() in ("unknown", "none", "n/a", "-"):
        language = ""

    return language, year


# --------------------------------
# DOWNLOAD BUTTONS + SHARE BUTTON
# Movie Name | Language | Year | File Size
# --------------------------------

def get_buttons(movies, poster_caption="", poster_movie_name=""):
    keyboard = []

    language, year = extract_poster_metadata(poster_caption)

    movie_sizes = {}

    for movie in movies:
        movie_id = movie.get("id")
        movie_sizes[movie_id] = get_file_size_bytes(movie)

    sorted_movies = sorted(
        movies,
        key=lambda movie: (
            movie_sizes.get(movie.get("id")) is None,
            movie_sizes.get(movie.get("id")) or 0
        )
    )

    for movie in sorted_movies:
        movie_id = movie.get("id")

        if not movie_id:
            continue

        display_title = remove_movie_details(
            poster_movie_name or movie.get("movie_name") or "Movie"
        )

        if not display_title:
            display_title = "Movie"

        file_size = movie_sizes.get(movie_id)

        if file_size is not None and file_size > 0:
            size_mb = file_size / (1024 * 1024)

            if size_mb >= 1024:
                size_text = f"{size_mb / 1024:.2f} GB"
            else:
                size_text = f"{size_mb:.2f} MB"
        else:
            size_text = "Size N/A"

        suffix_parts = []

        if language:
            suffix_parts.append(language)

        if year:
            suffix_parts.append(year)

        suffix_parts.append(size_text)

        suffix = " | ".join(suffix_parts)

        # --------------------------------
        # SECOND SOURCE CHANNEL BUTTON
        # --------------------------------

        source_chat_id = movie.get("source_chat_id")

        if (
            SOURCE_MOVIE_CHANNEL_2_ID != 0
            and str(source_chat_id) == str(SOURCE_MOVIE_CHANNEL_2_ID)
        ):
            button_text = "ಲಿಂಕ್ ಡೌನ್ಲೋಡ್"

        else:
            # FIRST SOURCE CHANNEL BUTTON
            # KEEP ORIGINAL BUTTON TEXT EXACTLY AS BEFORE

            button_text = f"🎬 {display_title} | {suffix}"

            if len(button_text) > 64:
                fixed_suffix = f" | {suffix}"
                available_title_length = (
                    64 - len("🎬 ") - len(fixed_suffix)
                )

                if available_title_length < 1:
                    suffix_parts = []

                    if year:
                        suffix_parts.append(year)

                    suffix_parts.append(size_text)

                    suffix = " | ".join(suffix_parts)
                    fixed_suffix = f" | {suffix}"

                    available_title_length = (
                        64 - len("🎬 ") - len(fixed_suffix)
                    )

                available_title_length = max(1, available_title_length)

                if len(display_title) > available_title_length:
                    if available_title_length > 3:
                        display_title = (
                            display_title[:available_title_length - 3] + "..."
                        )
                    else:
                        display_title = display_title[:available_title_length]

                button_text = f"🎬 {display_title} | {suffix}"

        deep_link = (
            f"https://t.me/{BOT_USERNAME}?start=movie_{movie_id}"
        )

        keyboard.append([{
            "text": button_text[:64],
            "url": deep_link
        }])

    # --------------------------------
    # SHARE MOVIES BUTTON - LAST BUTTON
    # --------------------------------

    share_channel_link = "https://t.me/+P7zk8IVIVb9hYjZl"

    share_text = (
        "👋 Hello! Welcome to Our Movie Channel ❤️\n\n"
        "🎬 All Types of Movies Are Available Here!\n"
        "🍿 Kannada | Telugu | Tamil | Hindi | Malayalam | English\n\n"
        "👇 Join Our Channel and Enjoy Unlimited Movies!\n"
        "🔗 " + share_channel_link + "\n\n"
        "━━━━━━━━━━━━━━━━━━\n\n"
        "👋 ನಮಸ್ಕಾರ! ನಮ್ಮ Movie Channel‌ಗೆ ಸ್ವಾಗತ ❤️\n\n"
        "🎬 ಇಲ್ಲಿ ಎಲ್ಲಾ ರೀತಿಯ ಸಿನಿಮಾಗಳು ಲಭ್ಯವಿವೆ!\n"
        "🍿 ಕನ್ನಡ | ತೆಲುಗು | ತಮಿಳು | ಹಿಂದಿ | ಮಲಯಾಳಂ | ಇಂಗ್ಲಿಷ್\n\n"
        "All Movie Channel 👇\n"
        + share_channel_link + "\n"
        + share_channel_link + "\n\n"
        "Backup 1 Channel\n"
        "https://t.me/+TwvG2BbAAWBiMDRl\n"
        "https://t.me/+TwvG2BbAAWBiMDRl"
    )

    share_url = (
        "https://t.me/share/url?url="
        + quote(share_channel_link, safe="")
        + "&text="
        + quote(share_text, safe="")
    )

    keyboard.append([{
        "text": "💎 Share This Channel Your Friend",
        "url": share_url
    }])

    print("TOTAL FILE BUTTONS:", len(keyboard) - 1)
    print("SHARE BUTTON ADDED: LAST")

    return {"inline_keyboard": keyboard}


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
        send_admin("❌ ಫೋಟೋ ಜೊತೆಗೆ Movie ಹೆಸರನ್ನು Caption ನಲ್ಲಿ ಹಾಕಿ ಕಳುಹಿಸಿ.")
        return

    poster_movie_name = extract_poster_title(caption)

    if not poster_movie_name:
        send_admin(
            "❌ Poster Caption ನಲ್ಲಿ Movie Title ಸಿಗಲಿಲ್ಲ.\n"
            "Title: ನಂತರ ಸಿನಿಮಾ ಹೆಸರು ಬರೆಯಿರಿ."
        )
        return

    print("POSTER SEARCH TITLE:", poster_movie_name)

    movies = find_movies(poster_movie_name)

    if not movies:
        send_admin(
            "❌ ಈ Movie ಫೈಲ್ Database ನಲ್ಲಿ ಸಿಗಲಿಲ್ಲ.\n\n"
            f"ಹುಡುಕಿದ Movie ಹೆಸರು: {poster_movie_name}\n\n"
            "ಮೊದಲು Movie ಫೈಲ್ ಅಥವಾ Photo Post ಅನ್ನು Private Movie Channel ಗೆ ಹಾಕಿ.\n"
            "ಅದು Index ಆದ ನಂತರ Poster ಕಳುಹಿಸಿ."
        )
        return

    poster_caption = (
        caption
        + "\n\n👑 𝐂𝐋𝐈𝐂𝐊 𝐁𝐔𝐓𝐓𝐎𝐍 𝐓𝐎 𝐃𝐎𝐖𝐍𝐋𝐎𝐀𝐃 👑"
    )

    result = telegram("sendPhoto", {
        "chat_id": POSTER_CHANNEL_ID,
        "photo": photos[-1]["file_id"],
        "caption": poster_caption,
        "reply_markup": get_buttons(
            movies,
            caption,
            poster_movie_name
        )
    })

    if result.get("ok"):
        send_admin(
            "✅ ಪೋಸ್ಟರ್ ಚಾನೆಲ್‌ಗೆ ಹೋಗಿದೆ!\n"
            f"Poster Title: {poster_movie_name}\n"
            f"ಒಟ್ಟು ಫೈಲ್ ದಾಖಲೆಗಳು: {len(movies)}"
        )
    else:
        send_admin("❌ ಪೋಸ್ಟರ್ ಕಳುಹಿಸಲು ಆಗಲಿಲ್ಲ:\n" + str(result))


# --------------------------------
# PRIVATE MOVIE CHANNEL INDEXING
# --------------------------------

def extract_source_movie_title(file_name, caption=""):
    caption = str(caption or "").strip()

    title_match = re.search(
        r"(?im)^[ \t]*(?:🎬[ \t]*)?Title[ \t]*[:：\-][ \t]*(.+?)[ \t]*$",
        caption
    )

    if title_match:
        title = title_match.group(1).strip()
        title = title.lstrip("-–— \u00a0").strip()

        if title and not re.match(
            r"(?i)^(?:year|quality|language|size|file\s*size|channel\s*link)\b",
            title
        ):
            return clean_name(title)

    cleaned_file_name = remove_movie_details(file_name)

    if cleaned_file_name:
        return cleaned_file_name

    for line in caption.splitlines():
        line = line.strip()

        if not line:
            continue

        if re.match(
            r"(?i)^(?:title|year|quality|language|size|file\s*size|channel\s*link)\s*[:：\-]",
            line
        ):
            continue

        result = remove_movie_details(line)

        if result:
            return result

    return ""


def index_movie_file(message):
    document = message.get("document")
    video = message.get("video")
    photos = message.get("photo")

    source_message_id = message.get("message_id")
    source_chat_id = message.get("chat", {}).get("id")

    # --------------------------------
    # SECOND CHANNEL TEXT / LINK POSTS
    # SAVE THEM UNDER THE PREVIOUS MOVIE
    # --------------------------------

    if (
        str(source_chat_id) == str(SOURCE_MOVIE_CHANNEL_2_ID)
        and not document
        and not video
        and not photos
    ):
        text_content = (
            message.get("text")
            or message.get("caption")
            or ""
        ).strip()

        if not text_content:
            print("SECOND CHANNEL TEXT POST EMPTY:", source_message_id)
            return

        all_movies = get_movies()

        if all_movies is None:
            print("SECOND CHANNEL LINK INDEX FAILED: DATABASE ERROR")
            return

        previous_movie = None

        for item in all_movies:
            item_chat_id = item.get("source_chat_id")

            if item_chat_id is None:
                item_chat_id = SOURCE_MOVIE_CHANNEL_ID

            if str(item_chat_id) != str(SOURCE_MOVIE_CHANNEL_2_ID):
                continue

            if not item.get("file_id"):
                continue

            if item.get("file_type") not in ("document", "video", "photo"):
                continue

            try:
                old_message_id = int(item.get("source_message_id") or 0)
            except (TypeError, ValueError):
                continue

            try:
                current_message_id = int(source_message_id or 0)
            except (TypeError, ValueError):
                continue

            if old_message_id >= current_message_id:
                continue

            if (
                previous_movie is None
                or old_message_id > int(
                    previous_movie.get("source_message_id") or 0
                )
            ):
                previous_movie = item

        if not previous_movie:
            print(
                "SECOND CHANNEL LINK SKIPPED: NO PREVIOUS MOVIE POST",
                source_message_id
            )
            return

        parent_movie_name = previous_movie.get("movie_name", "")

        print("SECOND CHANNEL LINK POST FOUND")
        print("LINK MESSAGE ID:", source_message_id)
        print("PARENT MOVIE:", parent_movie_name)
        print(
            "PARENT MOVIE MESSAGE ID:",
            previous_movie.get("source_message_id")
        )

        success = save_movie(
            parent_movie_name,
            "",
            "text",
            source_message_id,
            None,
            source_chat_id
        )

        print(
            "SECOND CHANNEL LINK INDEX RESULT:",
            parent_movie_name,
            source_message_id,
            success
        )
        return

    # --------------------------------
    # NORMAL MOVIE FILE / PHOTO INDEXING
    # --------------------------------

    file_id = None
    file_type = None
    file_name = ""
    file_size = None
    caption = message.get("caption", "").strip()

    if document:
        file_id = document.get("file_id")
        file_name = document.get("file_name", "")
        file_type = "document"
        file_size = document.get("file_size")

    elif video:
        file_id = video.get("file_id")
        file_name = video.get("file_name", "")
        file_type = "video"
        file_size = video.get("file_size")

    elif photos:
        file_id = photos[-1].get("file_id")
        file_type = "photo"
        file_name = extract_poster_title(caption)
        file_size = photos[-1].get("file_size")

    else:
        print("INDEX SKIPPED: NO DOCUMENT, VIDEO OR PHOTO")
        return

    movie_name = extract_source_movie_title(file_name, caption)

    if not movie_name:
        print("INDEX SKIPPED: MOVIE NAME MISSING")
        return

    print("CLEAN MOVIE TITLE:", movie_name)
    print("SOURCE FILE SIZE:", file_size)
    print("SOURCE CHAT ID:", source_chat_id)

    success = save_movie(
        movie_name,
        file_id,
        file_type,
        source_message_id,
        file_size,
        source_chat_id
    )

    print(
        "INDEX RESULT:",
        movie_name,
        file_type,
        source_message_id,
        "SOURCE CHAT:",
        source_chat_id,
        "FILE SIZE:",
        file_size,
        success
    )


# --------------------------------
# SEND FILE + NOTICE
# --------------------------------

def get_delivery_caption():
    return (
        "@Movies_file_group\n"
        "@Movies_file_group\n\n"
        "<b>Join your channel 👇</b>\n"
        "https://t.me/+pgM​​JVLBSOC4wYmJl\n"
        "https://t.me/+pgM​​JVLBSOC4wYmJl\n\n"
        "<b>Miss Channel Backup  Join 🤗</b>\n"
        "https://t.me/+tL9TDpLtOk5mZjhl\n"
        "https://t.me/+tL9TDpLtOk5mZjhl"
    )


def send_delivery_notice(user_id):
    notice = (
        "⚡📥 <b>Please forward the file as soon as possible!</b>\n\n"
        "⏳ The file will be automatically deleted after 5 minutes.\n\n"
        "🔄 If you need the file again, click the button in the channel.\n\n"
        "━━━━━━━━━━━━━━━━━━\n\n"
        "⚡📥 <b>ಫೈಲ್ ಬೇಗನೆ ಫಾರ್ವರ್ಡ್ ಮಾಡಿಕೊಳ್ಳಿ!</b>\n\n"
        "⏳ 5 ನಿಮಿಷಗಳ ನಂತರ ಫೈಲ್ ಆಟೋಮ್ಯಾಟಿಕ್ ಆಗಿ ಡಿಲೀಟ್ ಆಗುತ್ತದೆ.\n\n"
        "🔄 ಮತ್ತೆ ಫೈಲ್ ಬೇಕಾದರೆ ಚಾನೆಲ್‌ನಲ್ಲಿ ಕ್ಲಿಕ್ ಮಾಡಿ.\n\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "❤️ Enjoy Watching! 🎬"
    )

    telegram("sendChatAction", {
        "chat_id": user_id,
        "action": "typing"
    })

    result = telegram("sendMessage", {
        "chat_id": user_id,
        "text": notice,
        "parse_mode": "HTML"
    })

    schedule_delete_result(result, user_id)


# --------------------------------
# SEND ALL MATCHING MOVIE FILES + PHOTO POSTS
# --------------------------------

def deliver_movie_to_user(user_id, movie):
    selected_name = movie_title_key(movie.get("movie_name", ""))

    if not selected_name:
        print("DELIVERY FAILED: MOVIE NAME MISSING")
        return False

    all_movies = get_movies()

    if all_movies is None:
        send_admin("❌ Movie Database ಓದಲು ಆಗಲಿಲ್ಲ.")
        return False

    selected_source_chat = movie.get("source_chat_id")

    if selected_source_chat is None:
        selected_source_chat = SOURCE_MOVIE_CHANNEL_ID

    is_second_source_movie = (
        str(selected_source_chat) == str(SOURCE_MOVIE_CHANNEL_2_ID)
        and SOURCE_MOVIE_CHANNEL_2_ID != 0
    )

    related_movies = []

    for item in all_movies:
        item_source_chat = item.get("source_chat_id")

        if item_source_chat is None:
            item_source_chat = SOURCE_MOVIE_CHANNEL_ID

        # SECOND SOURCE:
        # ONLY THE SELECTED MOVIE'S POSTS FROM SECOND SOURCE
        # INCLUDING ITS TEXT / LINK POSTS
        if is_second_source_movie:
            if str(item_source_chat) != str(SOURCE_MOVIE_CHANNEL_2_ID):
                continue

            if not movie_names_match(
                movie.get("movie_name", ""),
                item.get("movie_name", "")
            ):
                continue

            related_movies.append(item)

        # FIRST SOURCE:
        # KEEP THE EXISTING FILE DELIVERY BEHAVIOUR
        else:
            if not item.get("file_id"):
                continue

            if movie_names_match(
                movie.get("movie_name", ""),
                item.get("movie_name", "")
            ):
                related_movies.append(item)

    if not related_movies:
        related_movies = [movie]

    unique_movies = []
    seen_source_ids = set()
    seen_file_ids = set()

    for item in related_movies:
        source_id = str(item.get("source_message_id") or "")
        source_chat_id = str(
            item.get("source_chat_id") or SOURCE_MOVIE_CHANNEL_ID
        )
        file_id = str(item.get("file_id") or "")

        source_key = (source_chat_id, source_id)

        if not source_id or source_key in seen_source_ids:
            continue

        if file_id and file_id in seen_file_ids:
            continue

        seen_source_ids.add(source_key)

        if file_id:
            seen_file_ids.add(file_id)

        unique_movies.append(item)

    related_movies = unique_movies

    related_movies.sort(
        key=lambda item: (
            int(item.get("source_message_id") or 0),
            int(item.get("id") or 0)
        )
    )

    print(
        "RELATED MOVIE POSTS:",
        movie.get("movie_name"),
        "SECOND SOURCE:",
        is_second_source_movie,
        "TOTAL:",
        len(related_movies),
        [
            (
                item.get("movie_name"),
                item.get("file_type"),
                item.get("source_message_id"),
                item.get("source_chat_id") or SOURCE_MOVIE_CHANNEL_ID
            )
            for item in related_movies
        ]
    )

    success_count = 0
    failed_count = 0

    for item in related_movies:
        source_message_id = item.get("source_message_id")
        source_chat_id = (
            item.get("source_chat_id") or SOURCE_MOVIE_CHANNEL_ID
        )
        movie_name = item.get("movie_name", "Movie")
        file_type = item.get("file_type", "")

        if not source_message_id:
            failed_count += 1
            continue

        # --------------------------------
        # SECOND SOURCE:
        # COPY ORIGINAL POST WITH ORIGINAL CAPTION
        # POSTER CAPTION LINKS WILL REMAIN UNCHANGED
        # --------------------------------

        if is_second_source_movie:
            copy_payload = {
                "chat_id": user_id,
                "from_chat_id": source_chat_id,
                "message_id": source_message_id
            }

        # --------------------------------
        # FIRST SOURCE:
        # KEEP EXISTING CAPTION BEHAVIOUR UNCHANGED
        # --------------------------------

        else:
            copy_payload = {
                "chat_id": user_id,
                "from_chat_id": source_chat_id,
                "message_id": source_message_id,
                "caption": get_delivery_caption(),
                "parse_mode": "HTML"
            }

        result = telegram("copyMessage", copy_payload)

        if result.get("ok"):
            copied_message_id = result.get(
                "result", {}
            ).get("message_id")

            if copied_message_id:
                schedule_delete(user_id, copied_message_id)

            success_count += 1

            print(
                "MOVIE POST SENT:",
                movie_name,
                file_type,
                "SOURCE CHAT:",
                source_chat_id,
                "USER:",
                user_id
            )

        else:
            failed_count += 1
            print("MOVIE POST COPY FAILED:", movie_name, file_type, result)

        time.sleep(0.3)

    if success_count > 0:
        send_delivery_notice(user_id)

    print(
        "MOVIE DELIVERY COMPLETED:",
        "SUCCESS:", success_count,
        "FAILED:", failed_count
    )

    if failed_count > 0:
        send_admin(
            "⚠️ ಕೆಲವು Movie ಫೈಲ್/ಪೋಸ್ಟ್‌ಗಳು ಕಳುಹಿಸಲಾಗಲಿಲ್ಲ.\n"
            f"Movie: {movie.get('movie_name')}\n"
            f"User ID: {user_id}\n"
            f"ಯಶಸ್ವಿ: {success_count}\n"
            f"ವಿಫಲ: {failed_count}"
        )

    return success_count > 0


# --------------------------------
# START COMMAND
# --------------------------------

def handle_start(message):
    chat_id = message["chat"]["id"]
    user_id = message.get("from", {}).get("id")
    text = message.get("text", "")

    print("START RECEIVED:", chat_id, user_id, text)

    if not user_id:
        return

    if not register_user(user_id):
        print("WARNING: USER REGISTRATION FAILED:", user_id)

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

    already_requested = has_user_requested_once(user_id)

    if already_requested is None:
        telegram("sendMessage", {
            "chat_id": chat_id,
            "text": "❌ Database check ಮಾಡಲು ಆಗಲಿಲ್ಲ. ಮತ್ತೆ ಪ್ರಯತ್ನಿಸಿ."
        })
        return

    if already_requested:
        print("USER ALREADY REQUESTED TODAY. DIRECT DELIVERY:", user_id)

        delivered = deliver_movie_to_user(user_id, movie)

        if delivered:
            delete_pending_download(user_id)

        return

    saved = save_pending_download(user_id, movie_id)

    if not saved:
        telegram("sendMessage", {
            "chat_id": chat_id,
            "text": "❌ Movie ಆಯ್ಕೆ ಉಳಿಸಲು ಆಗಲಿಲ್ಲ. ಮತ್ತೆ ಪ್ರಯತ್ನಿಸಿ."
        })
        return

    print("SHOWING DAILY REQUEST BUTTON:", user_id, movie_id)

    join_message = telegram("sendMessage", {
        "chat_id": chat_id,
        "text": (
            "🎬 MOVIE FILE + Link REQUEST\n\n"
            "Request Join Wait 10 Sec👇.\n"
            "➖️➖️➖️➖️➖️➖️➖️➖️➖️➖️➖️➖️➖️➖️➖️\n\n"
            "ರಿಕ್ವೆಸ್ಟ್ ಜಾಯಿನ್ wait 10 ಸೆಕೆಂಡ್👇.\n"

        ),
        "reply_markup": {
            "inline_keyboard": [[
                {
                    "text": "💎 REQUEST JOIN MOVIE FILE",
                    "url": CHANNEL_INVITE_LINK
                }
            ]]
        }
    })

    if not join_message.get("ok"):
        print("JOIN MESSAGE SEND FAILED:", join_message)

        delete_pending_download(user_id)

        send_admin(
            "❌ Request Button ಕಳುಹಿಸಲು ಆಗಲಿಲ್ಲ.\n"
            f"User ID: {user_id}\n"
            f"Error: {join_message}"
        )
        return

    join_message_id = join_message.get("result", {}).get("message_id")

    if join_message_id:
        update_pending_join_message(
            user_id,
            chat_id,
            join_message_id
        )

        schedule_delete(chat_id, join_message_id)


# --------------------------------
# JOIN REQUEST: REAL REQUEST ONLY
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
    print("--------------------------------")

    if str(received_channel_id) != str(MOVIE_CHANNEL_ID):
        print("JOIN REQUEST IGNORED: CHANNEL ID DOES NOT MATCH")
        return

    if not user_id:
        print("JOIN REQUEST ERROR: USER ID MISSING")
        return

    pending = get_pending_download(user_id)

    if not pending:
        print("NO PENDING MOVIE FOR USER:", user_id)

        send_admin(
            "⚠️ Join Request ಬಂದಿದೆ, ಆದರೆ Pending Movie ಸಿಗಲಿಲ್ಲ.\n"
            f"User ID: {user_id}"
        )
        return

    if not save_user_request_once(user_id):
        send_admin(
            "❌ ನಿಜವಾದ Join Request ಬಂದರೂ User Request Status ಉಳಿಸಲಾಗಲಿಲ್ಲ.\n"
            f"User ID: {user_id}"
        )
        return

    join_chat_id = pending.get("join_chat_id")
    join_message_id = pending.get("join_message_id")

    # JOIN REQUEST ಬಂದ ತಕ್ಷಣ REQUEST BUTTON MESSAGE DELETE
    if join_chat_id and join_message_id:
        delete_telegram_message(join_chat_id, join_message_id)

    movie_id = pending.get("movie_id")

    if not movie_id:
        print("PENDING ROW HAS NO MOVIE ID:", pending)
        return

    movie = get_movie_by_id(movie_id)

    if not movie:
        send_admin(
            "❌ Pending Movie Database ನಲ್ಲಿ ಸಿಗಲಿಲ್ಲ.\n"
            f"User ID: {user_id}\n"
            f"Movie ID: {movie_id}"
        )
        return

    delivered = deliver_movie_to_user(user_id, movie)

    if delivered:
        delete_pending_download(user_id)

        send_admin(
            "✅ Movie ಕಳುಹಿಸಲಾಗಿದೆ!\n"
            f"Movie: {movie['movie_name']}\n"
            f"User ID: {user_id}\n"
            "Join Request ಅನ್ನು Bot approve ಮಾಡಿಲ್ಲ."
        )

    else:
        print("MOVIE DELIVERY FAILED. REQUEST STATE KEPT:", user_id)

        send_admin(
            "⚠️ Join Request ಬಂದಿದೆ. User Request Status ಉಳಿಸಲಾಗಿದೆ.\n"
            "ಫೈಲ್ ಕಳುಹಿಸಲು ವಿಫಲವಾಗಿದೆ.\n"
            f"User ID: {user_id}\n"
            f"Movie: {movie.get('movie_name')}"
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

    try:
        cleanup_expired_join_messages()

    except Exception as error:
        print("JOIN MESSAGE CLEANUP ERROR:", repr(error))

    data = request.get_json(silent=True) or {}

    print("WEBHOOK UPDATE RECEIVED. KEYS:", list(data.keys()))

    join_request = data.get("chat_join_request")

    if join_request:
        try:
            handle_join_request(join_request)

        except Exception as error:
            print("JOIN REQUEST HANDLER CRASH:", repr(error))
            send_admin("❌ Join Request Handler Error:\n" + str(error))

        return jsonify({"ok": True})

    message = data.get("message")

    if message:
        user_id = message.get("from", {}).get("id")
        chat_type = message.get("chat", {}).get("type")
        text = message.get("text", "")

        print("PRIVATE MESSAGE:", user_id, chat_type, text)

        if text.startswith("/start"):
            try:
                handle_start(message)

            except Exception as error:
                print("START HANDLER ERROR:", repr(error))

                telegram("sendMessage", {
                    "chat_id": message.get("chat", {}).get("id"),
                    "text": "❌ Error ಆಯಿತು. ಮತ್ತೆ ಪ್ರಯತ್ನಿಸಿ."
                })

                send_admin("❌ Start Handler Error:\n" + str(error))

            return jsonify({"ok": True})

        if user_id == ADMIN_ID and chat_type == "private":
            try:
                command = text.split()[0].split("@")[0] if text else ""

                if command in ("/users", "/stats", "/broadcast"):
                    handle_admin_command(message)
                    return jsonify({"ok": True})

                if message.get("photo"):
                    publish_poster(message)
                    return jsonify({"ok": True})

            except Exception as error:
                print("ADMIN HANDLER ERROR:", repr(error))
                send_admin("❌ Admin Command Error:\n" + str(error))

        return jsonify({"ok": True})

    channel_post = data.get("channel_post")

    if channel_post:
        source_id = channel_post.get("chat", {}).get("id")

        print("CHANNEL POST RECEIVED:", source_id)

        if str(source_id) in [
            str(channel_id) for channel_id in SOURCE_MOVIE_CHANNEL_IDS
        ]:
            try:
                index_movie_file(channel_post)

            except Exception as error:
                print("MOVIE INDEX ERROR:", repr(error))
                send_admin("❌ Movie Index Error:\n" + str(error))

            return jsonify({"ok": True})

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
