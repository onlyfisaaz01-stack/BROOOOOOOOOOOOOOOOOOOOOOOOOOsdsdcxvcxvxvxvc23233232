"""Broadcast command registration for admin announcements."""

from datetime import datetime
from typing import Iterable

from telebot import TeleBot


def _collect_user_ids(users_collection) -> Iterable[int]:
    """Fetch every stored user_id from MongoDB."""

    if users_collection is None:
        return []

    try:
        return [
            document['user_id']
            for document in users_collection.find({}, {'user_id': 1})
            if document.get('user_id') is not None
        ]
    except Exception as exc:  # pragma: no cover - logging only
        print(f"Failed to fetch users for broadcast: {exc}")
        return []


def register_broadcast_handlers(
    bot: TeleBot,
    admin_user_id: int,
    users_collection,
    broadcasts_collection=None,
) -> None:
    """Register the /brd command for admin broadcast messages."""

    if bot is None:
        raise ValueError("A valid TeleBot instance is required")

    @bot.message_handler(commands=['brd'])
    def _handle_broadcast(message):
        if message.from_user.id != admin_user_id:
            bot.reply_to(message, "You are not authorized to use this command.")
            return

        parts = (message.text or '').split(maxsplit=1)
        if len(parts) < 2 or not parts[1].strip():
            bot.reply_to(message, "Usage: /brd Your broadcast message")
            return

        broadcast_text = parts[1].strip()
        user_ids = _collect_user_ids(users_collection)

        if not user_ids:
            bot.reply_to(message, "No users are available to receive the broadcast yet.")
            return

        sent = 0
        failed = 0

        for user_id in user_ids:
            try:
                bot.send_message(user_id, broadcast_text)
                sent += 1
            except Exception:
                failed += 1
                continue

        if broadcasts_collection is not None:
            try:
                broadcasts_collection.insert_one(
                    {
                        'text': broadcast_text,
                        'sent_count': sent,
                        'failed_count': failed,
                        'created_at': datetime.utcnow(),
                        'triggered_by': message.from_user.id,
                    }
                )
            except Exception as exc:  # pragma: no cover - logging only
                print(f"Failed to store broadcast log: {exc}")

        bot.reply_to(
            message,
            f"Broadcast sent to {sent} users." + (f" {failed} failures." if failed else ''),
        )
