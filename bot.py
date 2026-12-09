
import os
import telebot
from flask import Flask, request

# Telegram Bot Token
TOKEN = os.environ.get("BOT_TOKEN")

if not TOKEN:
    raise ValueError("BOT_TOKEN is missing") 

bot = telebot.TeleBot(TOKEN)
app = Flask(__name__)

# Health check
@app.route("/", methods=["GET"])
def home():
    return "Movie Bot is Running!"

# Telegram webhook
@app.route("/" + TOKEN, methods=["POST"])
def webhook():
    if request.headers.get("content-type") == "application/json":
        json_data = request.get_json()
        update = telebot.types.Update.de_json(json_data)
        bot.process_new_updates([update])
        return "OK", 200
    return "Invalid request", 403

# Start command
@bot.message_handler(commands=["start"])
def start(message):
    bot.reply_to(
        message,
        "🎬 Welcome to Movie Search Bot!\n\n"
        "ಸಿನಿಮಾ ಹೆಸರು ಕಳುಹಿಸಿ."
    )

# Movie command
@bot.message_handler(commands=["movie"])
def movie_command(message):
    bot.reply_to(
        message,
        "🎬 ಸಿನಿಮಾ ಹೆಸರು ಕಳುಹಿಸಿ."
    )

# Reply to normal movie names
@bot.message_handler(
    content_types=["text"],
    func=lambda message: not message.text.startswith("/")
)
def movie_search(message):
    movie_name = message.text.strip()

    if movie_name:
        bot.reply_to(
            message,
            f"🎬 Movie Name: {movie_name}\n\n"
            "🔎 ಸಿನಿಮಾ ಹುಡುಕಲಾಗುತ್ತಿದೆ...\n"
            "ಲಭ್ಯವಾದರೆ ಅಪ್ಡೇಟ್ ಮಾಡುತ್ತೇವೆ."
        )

# Set webhook
if __name__ == "__main__":
    webhook_url = os.environ.get("RENDER_EXTERNAL_URL")

    if webhook_url:
        bot.remove_webhook()
        bot.set_webhook(
            url=webhook_url.rstrip("/") + "/" + TOKEN
        )

    port = int(os.environ.get("PORT", 10000))
    app.run(host="0.0.0.0", port=port)
