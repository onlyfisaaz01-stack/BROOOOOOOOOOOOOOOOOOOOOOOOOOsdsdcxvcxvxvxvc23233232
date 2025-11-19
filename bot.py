import io
import os
from functools import wraps
from pathlib import Path
import random
import string
from datetime import datetime
from typing import Any, Dict, List, Optional

import telebot
from telebot import types
from pymongo import MongoClient

try:  # pragma: no cover - optional dependency
    import certifi
except Exception:  # pragma: no cover - fallback when certifi isn't installed
    certifi = None

from broadcast import register_broadcast_handlers


def escape_markdown(text: str, version: int = 1) -> str:
    """Return *text* with Telegram Markdown V1 reserved characters escaped."""

    if text is None:
        return ""

    if version != 1:
        raise ValueError("Only Telegram Markdown version 1 is supported")

    reserved_characters = "_*[]()~`>#+-=|{}.!"
    return ''.join(f"\\{char}" if char in reserved_characters else char for char in text)

from service_config import SERVICES, MessageConfig


def load_env_file(path: str = ".env") -> None:
    """Load environment variables from a .env file if it exists."""

    env_path = Path(path)
    if not env_path.exists():
        return

    for line in env_path.read_text().splitlines():
        stripped_line = line.strip()

        if not stripped_line or stripped_line.startswith("#"):
            continue

        if "=" not in stripped_line:
            continue

        key, value = stripped_line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")

        os.environ.setdefault(key, value)


def require_env(name: str) -> str:
    """Fetch an environment variable and raise if it's missing."""

    value = os.environ.get(name)
    if not value:
        raise ValueError(f"Environment variable {name} is not set")
    return value


def require_int_env(name: str) -> int:
    """Fetch an integer environment variable and raise if it's missing or invalid."""

    value = require_env(name)
    try:
        return int(value)
    except ValueError as exc:  # pragma: no cover - sanity check
        raise ValueError(f"Environment variable {name} must be an integer") from exc


load_env_file()

BOT_TOKEN = require_env("BOT_TOKEN")

bot = telebot.TeleBot(BOT_TOKEN)


def _apply_global_protect_content(telebot_instance: telebot.TeleBot) -> None:
    """Ensure key outbound messaging methods always set protect_content=True."""

    protected_methods = [
        "send_message",
        "send_photo",
        "send_document",
        "send_video",
        "send_audio",
        "send_media_group",
    ]

    def _wrap_method(method):
        @wraps(method)
        def _wrapped(*args, **kwargs):
            kwargs.setdefault("protect_content", True)
            return method(*args, **kwargs)

        return _wrapped

    for method_name in protected_methods:
        method = getattr(telebot_instance, method_name, None)
        if method is None:
            continue
        setattr(telebot_instance, method_name, _wrap_method(method))


_apply_global_protect_content(bot)

IMAGE_PATH = Path(__file__).with_name("image.png")

DEFAULT_MONGO_URI = "mongodb+srv://somaw:somaw@cluster0.i2vztjp.mongodb.net/?appName=Cluster0"
MONGO_URI = os.environ.get("MONGO_URI", DEFAULT_MONGO_URI)
MONGO_DB_NAME = os.environ.get("MONGO_DB_NAME", "ProductSellBot")

mongo_client_kwargs: Dict[str, Any] = {}

if certifi is not None:
    # Atlas clusters (and other hosted MongoDB deployments) expect a modern CA
    # bundle to be provided when running on systems with an outdated default
    # certificate store.  certifi ships the Mozilla bundle and avoids SSL
    # handshake failures such as TLSV1_ALERT_INTERNAL_ERROR.
    mongo_client_kwargs["tlsCAFile"] = certifi.where()

mongo_client = MongoClient(MONGO_URI, **mongo_client_kwargs)
mongo_db = mongo_client[MONGO_DB_NAME]
users_collection = mongo_db["users"]
orders_collection = mongo_db["orders"]
conversation_collection = mongo_db["conversation_logs"]
broadcasts_collection = mongo_db["broadcasts"]


def _initialize_mongo_indexes():
    """Ensure indexes exist for frequently queried collections."""

    try:
        users_collection.create_index("user_id", unique=True)
        orders_collection.create_index("order_id", unique=True)
        conversation_collection.create_index([("order_id", 1), ("timestamp", 1)])
        broadcasts_collection.create_index("created_at")
    except Exception as exc:  # pragma: no cover - logging only
        print(f"Failed to ensure MongoDB indexes: {exc}")


_initialize_mongo_indexes()

# Dictionary to track user states
user_states = {}

ACTIVE_ORDER_WARNING = "you are already in a order if you want to cancel use /cancel"

# Order and live chat tracking
ADMIN_USER_ID = require_int_env("ADMIN_USER_ID")
ORDER_NOTIFICATION_CHANNEL_ID = require_int_env("ORDER_NOTIFICATION_CHANNEL_ID")
orders: Dict[str, Dict[str, Any]] = {}
admin_active_connections = {}
user_active_connections = {}
conversation_logs = {}


def get_active_order_for_user(user_id: int) -> Optional[Dict[str, Any]]:
    """Return the active connected order for *user_id* if one exists."""

    if not user_id:
        return None

    cached_order_id = user_active_connections.get(user_id)
    if cached_order_id:
        order = get_order(cached_order_id)
        if order and order.get('status') == 'connected' and order.get('connected_admin_id'):
            return order
        user_active_connections.pop(user_id, None)

    try:
        document = orders_collection.find_one(
            {
                'user_id': user_id,
                'status': 'connected',
                'connected_admin_id': {'$ne': None},
            },
            sort=[('created_at', -1), ('order_id', -1)],
        )
    except Exception as exc:  # pragma: no cover - logging only
        print(f"Failed to fetch active order for user {user_id}: {exc}")
        return None

    if not document:
        return None

    order = _cache_order(document) or document
    order_id = order.get('order_id')
    if order_id:
        user_active_connections[user_id] = order_id

    return order


def user_has_active_connection(user_id: int) -> bool:
    """Return True if the *user_id* has an active, connected order."""

    return get_active_order_for_user(user_id) is not None


def _get_latest_non_closed_cached_order(user_id: int) -> Optional[Dict[str, Any]]:
    """Return the most recent non-closed order for *user_id* from cache if any."""

    latest_order = None

    for order in orders.values():
        if order.get('user_id') != user_id:
            continue

        if (order.get('status') or 'open') == 'closed':
            continue

        if not latest_order:
            latest_order = order
            continue

        latest_key = (
            latest_order.get('created_at') or '',
            latest_order.get('order_id') or '',
        )
        current_key = (
            order.get('created_at') or '',
            order.get('order_id') or '',
        )

        if current_key > latest_key:
            latest_order = order

    return latest_order


def get_latest_non_closed_order_for_user(user_id: int) -> Optional[Dict[str, Any]]:
    """Return the latest non-closed order for *user_id* if it exists."""

    if not user_id:
        return None

    cached_order = _get_latest_non_closed_cached_order(user_id)
    if cached_order:
        return cached_order

    try:
        document = orders_collection.find_one(
            {
                'user_id': user_id,
                '$or': [
                    {'status': {'$exists': False}},
                    {'status': {'$ne': 'closed'}},
                ],
            },
            sort=[('created_at', -1), ('order_id', -1)],
        )
    except Exception as exc:  # pragma: no cover - logging only
        print(f"Failed to fetch open order for user {user_id}: {exc}")
        return None

    if not document:
        return None

    return _cache_order(document) or document


def user_has_active_order(user_id: int) -> bool:
    """Return True if the user is in the middle of or has an open order."""

    if not user_id:
        return False

    state = user_states.get(user_id)
    if state and state.get('state') == 'collecting':
        return True

    return get_latest_non_closed_order_for_user(user_id) is not None


def _cache_order(document: Optional[Dict[str, Any]]):
    """Store *document* in the in-memory cache if possible."""

    if not document:
        return None

    order_id = document.get('order_id')
    if not order_id:
        return None

    orders[order_id] = document
    return document


def _refresh_orders_from_database() -> Optional[List[Dict[str, Any]]]:
    """Refresh the in-memory cache from MongoDB and return the documents."""

    try:
        cursor = orders_collection.find()
    except Exception as exc:  # pragma: no cover - best-effort warm up
        print(f"Failed to load orders from MongoDB: {exc}")
        return None

    documents: List[Dict[str, Any]] = []
    for document in cursor:
        cached = _cache_order(document)
        if cached:
            documents.append(cached)

    return documents


def _load_orders_from_database():
    """Load existing orders into memory for quick access."""

    _refresh_orders_from_database()


def _load_order_from_database(order_id: str) -> Optional[Dict[str, Any]]:
    """Fetch a specific order from MongoDB and cache it."""

    if not order_id:
        return None

    try:
        document = orders_collection.find_one({'order_id': order_id})
    except Exception as exc:  # pragma: no cover - logging only
        print(f"Failed to load order {order_id} from MongoDB: {exc}")
        return None

    return _cache_order(document)


def get_order(order_id: str) -> Optional[Dict[str, Any]]:
    """Return an order from cache or load it from MongoDB if missing."""

    if not order_id:
        return None

    order = orders.get(order_id)
    if order:
        return order

    return _load_order_from_database(order_id)


def get_all_orders(force_refresh: bool = False) -> List[Dict[str, Any]]:
    """Return all orders, optionally forcing a database refresh."""

    if force_refresh:
        refreshed = _refresh_orders_from_database()
        if refreshed is not None:
            return refreshed

    return list(orders.values())


_load_orders_from_database()

START_WEB_WITH_BOT = os.environ.get("BOT_AUTO_START_WEB", "1") != "0"

register_broadcast_handlers(
    bot=bot,
    admin_user_id=ADMIN_USER_ID,
    users_collection=users_collection,
    broadcasts_collection=broadcasts_collection,
)


def persist_order(order_id):
    """Persist the in-memory order to MongoDB."""

    order = orders.get(order_id)
    if not order:
        return

    try:
        orders_collection.replace_one({'order_id': order_id}, order, upsert=True)
    except Exception as exc:  # pragma: no cover - logging only
        print(f"Failed to persist order {order_id} to MongoDB: {exc}")


def save_user_profile(user):
    """Upsert the Telegram user profile whenever they interact with the bot."""

    if not user:
        return

    user_document = {
        'user_id': user.id,
        'username': getattr(user, 'username', None),
        'first_name': getattr(user, 'first_name', None),
        'last_name': getattr(user, 'last_name', None),
        'language_code': getattr(user, 'language_code', None),
        'is_bot': getattr(user, 'is_bot', False),
        'last_start_at': datetime.utcnow(),
    }

    try:
        users_collection.update_one(
            {'user_id': user.id},
            {
                '$set': user_document,
                '$setOnInsert': {'first_seen_at': datetime.utcnow()},
            },
            upsert=True,
        )
    except Exception as exc:  # pragma: no cover - logging only
        print(f"Failed to save user profile for {user.id}: {exc}")


def log_conversation_entry(order_id, sender, message_type, content):
    """Store a conversation entry for the given order."""

    if not order_id:
        return

    entry = {
        'sender': sender,
        'type': message_type,
        'content': content,
        'timestamp': datetime.utcnow().isoformat() + 'Z',
    }

    history = conversation_logs.setdefault(order_id, [])
    history.append(entry)

    # Keep the most recent 200 messages to avoid unbounded growth
    if len(history) > 200:
        del history[:-200]

    try:
        mongo_entry = dict(entry)
        mongo_entry['order_id'] = order_id
        conversation_collection.insert_one(mongo_entry)
    except Exception as exc:  # pragma: no cover - logging only
        print(f"Failed to log conversation for order {order_id}: {exc}")


def get_conversation_history(order_id):
    """Return the stored conversation history for an order."""

    try:
        cursor = conversation_collection.find({'order_id': order_id}).sort('timestamp', 1)
        history = []
        for document in cursor:
            history.append(
                {
                    'sender': document.get('sender'),
                    'type': document.get('type'),
                    'content': document.get('content'),
                    'timestamp': document.get('timestamp'),
                }
            )
        if history:
            return history
    except Exception as exc:  # pragma: no cover - logging only
        print(f"Failed to fetch conversation history for {order_id}: {exc}")

    return list(conversation_logs.get(order_id, []))


def generate_order_id():
    """Generate a unique order ID"""
    return ''.join(random.choices(string.ascii_uppercase + string.digits, k=8))


def create_main_menu():
    """Create the main menu keyboard"""
    markup = types.InlineKeyboardMarkup(row_width=2)

    buttons = []
    for callback_key, config in SERVICES.items():
        if not config.show_in_main_menu:
            continue

        button = types.InlineKeyboardButton(config.button_text, callback_data=callback_key)
        buttons.append(button)

    # Add buttons two per row for a consistent layout
    for index in range(0, len(buttons), 2):
        markup.add(*buttons[index:index + 2])

    return markup


def send_service_image(chat_id: int, service_config):
    """Send the configured image for a service if available."""

    image_filename = getattr(service_config, 'image_filename', None)
    if not image_filename:
        return

    image_path = Path(__file__).with_name(image_filename)

    if not image_path.exists():
        return

    try:
        with image_path.open('rb') as image_file:
            bot.send_photo(chat_id, image_file)
    except Exception as exc:
        print(f"Failed to send image {image_filename}: {exc}")


def get_welcome_text():
    """Get welcome message text"""
    return """🎉 We'd love to assist you today, what can we get started with?

Don't miss out on our special deals and join our announcement channel

📢 Daily Vouchers posted : https://t.me/+tqJp7I5UYZ02NWIx

By ordering you agree to our Terms of Service

💬 New Public chat https://t.me/Pacmandealschat


❓ Have a question? Contact @Pacmandeals

🎫 SUPPORT TICKET is located at the bottom of the menu

⚠️ Ads on this bot are likely scams!"""


@bot.message_handler(commands=['start'])
def send_welcome(message):
    """Send welcome message with inline keyboard buttons"""
    save_user_profile(getattr(message, 'from_user', None))
    user_id = message.chat.id

    if user_has_active_order(user_id):
        bot.send_message(
            user_id,
            ACTIVE_ORDER_WARNING,
        )
        return

    markup = create_main_menu()
    if IMAGE_PATH.exists():
        with IMAGE_PATH.open("rb") as image_file:
            bot.send_photo(message.chat.id, image_file)
    bot.send_message(message.chat.id, get_welcome_text(), reply_markup=markup)
    # Reset user state
    user_states[message.chat.id] = {'state': None}


SEND_CONFIRMATION_MESSAGE_TO_USER = (
    os.environ.get("SEND_CONFIRMATION_MESSAGE_TO_USER", "false").strip().lower()
    in ("1", "true", "yes", "on")
)

DEFAULT_CONFIRMATION_TEMPLATE = """✅ *Order Confirmed!*

🎫 *Order ID:* `{order_id}`
🏪 *Service:* {service}
📦 *Details:* {details}

Thank you for your order!
Your order has been received and is being processed.

💬 If you have any questions, contact @Pacmandeals

Type /start to place another order."""

CONFIRMATION_PROMPT_TEXT = "Would you like to continue? Type yes if not /cancel"

INVALID_CONFIRMATION_RESPONSE_TEXT = (
    "Please type 'yes' to continue or use /cancel if you need to stop your order."
)

HANDOFF_MESSAGE_TEMPLATE = (
    "🕜 You're being connected over to our workers! This could take a few moments...\n\n"
    "✅ Your order has been created, and you're now connected with our workers! This is ticket {order_id}"
)


def format_responses_for_confirmation(responses):
    """Convert collected responses into a Markdown-safe summary string."""
    if not responses:
        return "No additional details provided."

    if len(responses) == 1 and not responses[0]['label']:
        return escape_markdown(responses[0]['value'], version=1)

    lines = []
    for index, response in enumerate(responses, start=1):
        label = response['label'] or f"Answer {index}"
        escaped_label = escape_markdown(label, version=1)
        escaped_value = escape_markdown(response['value'], version=1)
        lines.append(f"*{escaped_label}:* {escaped_value}")

    return '\n'.join(lines)


def finalize_order(user_id, state, service_config):
    """Send the confirmation message and clear user state."""
    order_id = generate_order_id()
    service_name = service_config.display_name if service_config else 'Unknown Service'
    confirmation_template = (
        service_config.confirmation_template if service_config and service_config.confirmation_template
        else DEFAULT_CONFIRMATION_TEMPLATE
    )

    details_text = format_responses_for_confirmation(state.get('responses', []))

    username = None
    full_name = None
    try:
        user_chat = bot.get_chat(user_id)
        username = getattr(user_chat, 'username', None)
        first_name = getattr(user_chat, 'first_name', '') or ''
        last_name = getattr(user_chat, 'last_name', '') or ''
        full_name = ' '.join(part for part in [first_name, last_name] if part) or None
    except Exception:
        user_chat = None

    if username:
        username_display = f"@{username}"
    elif full_name:
        username_display = full_name
    else:
        username_display = 'Unavailable'

    escaped_username_display = escape_markdown(username_display, version=1)

    confirmation_text = confirmation_template.format(
        order_id=order_id,
        service=service_name,
        details=details_text,
    )

    if SEND_CONFIRMATION_MESSAGE_TO_USER:
        bot.send_message(user_id, confirmation_text, parse_mode='Markdown')
    bot.send_message(user_id, HANDOFF_MESSAGE_TEMPLATE.format(order_id=order_id))
    user_states[user_id] = {'state': None}

    order_details_text = (
        "📦 *New Order Received!*\n"
        f"🙍 *Username:* {escaped_username_display}\n"
        f"👤 *User ID:* `{user_id}`\n"
        f"🆔 *Order ID:* `{order_id}`\n"
        f"🏪 *Service:* {escape_markdown(service_name, version=1)}\n\n"
        f"📝 *Details:*\n{details_text}"
    )

    order_data = {
        'order_id': order_id,
        'user_id': user_id,
        'username': username,
        'full_name': full_name,
        'service_key': state.get('service_key'),
        'service_name': service_name,
        'details_text': details_text,
        'responses': state.get('responses', []),
        'photo_files': state.get('photo_files', {}),
        'status': 'open',
        'connected_admin_id': None,
        'created_at': datetime.utcnow().isoformat() + 'Z',
    }

    orders[order_id] = order_data
    persist_order(order_id)

    photo_files = order_data['photo_files']
    notification_recipients = [
        recipient_id
        for recipient_id in (ORDER_NOTIFICATION_CHANNEL_ID,)
        if recipient_id is not None
    ]

    for recipient_id in notification_recipients:
        try:
            bot.send_message(recipient_id, order_details_text, parse_mode='Markdown')
        except Exception:
            continue

        for response_key, photo_info in photo_files.items():
            label = photo_info.get('label') or response_key
            file_ids = photo_info.get('file_ids') or []

            for index, file_id in enumerate(file_ids, start=1):
                caption = (
                    f"{label} ({index}/{len(file_ids)})\n"
                    f"Order ID: {order_id}"
                )
                try:
                    bot.send_photo(recipient_id, file_id, caption=caption)
                except Exception:
                    continue


def prompt_order_confirmation(user_id, state, service_config):
    """Ask the user to confirm they want to continue before creating the order."""

    if not state:
        return

    if state.get('state') == 'confirming':
        return

    if not service_config:
        bot.send_message(
            user_id,
            "Sorry, that option is not available right now. Please try again later.",
        )
        user_states[user_id] = {'state': None}
        return

    state['state'] = 'confirming'
    state['confirmation_prompted_at'] = datetime.utcnow().isoformat() + 'Z'
    bot.send_message(user_id, CONFIRMATION_PROMPT_TEXT)



def progress_service_flow(user_id):
    """Send messages for the user's current service until input is required or done."""
    state = user_states.get(user_id)
    if not state or state.get('state') != 'collecting':
        return

    service_key = state.get('service_key')
    service_config = SERVICES.get(service_key)

    if not service_config:
        bot.send_message(user_id, "Sorry, that option is not available right now. Please try again later.")
        user_states[user_id] = {'state': None}
        return

    messages = service_config.messages

    while state.get('step_index', 0) < len(messages):
        message_config: MessageConfig = messages[state['step_index']]

        if message_config.expects_photo:
            markup = types.InlineKeyboardMarkup()
            markup.add(types.InlineKeyboardButton("Skip uploading photos!", callback_data='photo_skip'))

            sent_message = bot.send_message(
                user_id,
                message_config.text,
                parse_mode=message_config.parse_mode,
                reply_markup=markup,
            )

            state['pending_photo_prompt_message_id'] = sent_message.message_id
            state['photos_received'] = 0
            state['photo_file_ids'] = []
            state['pending_photo_config'] = {
                'response_key': message_config.response_key or f"step_{state['step_index']}",
                'response_label': message_config.response_label,
            }
            state['pending_photo_prompt_text'] = message_config.text

            return

        bot.send_message(user_id, message_config.text, parse_mode=message_config.parse_mode)

        if message_config.requires_response:
            # Wait for the user's reply to this prompt
            return

        state['step_index'] += 1

    # If we reach here, we have sent all messages without requiring more input
    prompt_order_confirmation(user_id, state, service_config)


def complete_photo_step(user_id, skipped: bool):
    """Finalize a photo upload step, either skipping or completing it."""

    state = user_states.get(user_id)

    if not state or state.get('state') != 'collecting':
        return

    service_key = state.get('service_key')
    service_config = SERVICES.get(service_key)

    if not service_config:
        return

    step_index = state.get('step_index', 0)

    if step_index >= len(service_config.messages):
        return

    current_message: MessageConfig = service_config.messages[step_index]

    if not current_message.expects_photo:
        return

    photos_received = state.get('photos_received', 0)

    if not skipped and photos_received == 0:
        bot.send_message(user_id, "Please upload at least one photo or use the skip option to continue.")
        return

    prompt_message_id = state.pop('pending_photo_prompt_message_id', None)

    if prompt_message_id:
        if skipped:
            prompt_text = state.pop('pending_photo_prompt_text', None) or "Photo Upload"
            final_text = f"{prompt_text}\n\nPhoto upload skipped."
        else:
            plural_suffix = '' if photos_received == 1 else 's'
            prompt_text = state.pop('pending_photo_prompt_text', None) or "Photo Upload"
            final_text = (
                f"{prompt_text}\n\n"
                f"We received {photos_received} photo{plural_suffix}. ✅ Done!"
            )

        bot.edit_message_text(
            final_text,
            chat_id=user_id,
            message_id=prompt_message_id,
            reply_markup=None,
        )
    else:
        state.pop('pending_photo_prompt_text', None)

    pending_photo_config = state.pop('pending_photo_config', None) or {}
    response_key = pending_photo_config.get('response_key', f'step_{step_index}')
    response_label = pending_photo_config.get('response_label')
    photo_file_ids = state.pop('photo_file_ids', [])

    if skipped:
        response_value = 'Skipped'
    else:
        plural_suffix = '' if photos_received == 1 else 's'
        response_value = f"{photos_received} photo{plural_suffix} uploaded"

        if photo_file_ids:
            photo_files = state.setdefault('photo_files', {})
            photo_files[response_key] = {
                'label': response_label,
                'file_ids': photo_file_ids,
            }

    state['responses'].append({
        'key': response_key,
        'label': response_label,
        'value': response_value,
    })

    state['step_index'] += 1
    state.pop('photos_received', None)

    progress_service_flow(user_id)


def _ensure_admin(message):
    """Return True if the sender is the admin; otherwise notify them."""

    if message.from_user.id != ADMIN_USER_ID:
        bot.reply_to(message, "You are not authorized to use this command.")
        return False

    return True


def _extract_order_id_argument(message):
    """Extract the order ID argument from a command message."""

    parts = message.text.split(maxsplit=1)
    if len(parts) < 2 or not parts[1].strip():
        bot.reply_to(message, "Please provide an order ID. Example: /connect ORDER123")
        return None

    return parts[1].strip()


def _disconnect_admin(admin_id):
    """Remove any active connections for the admin."""

    previous_order_id = admin_active_connections.pop(admin_id, None)
    if not previous_order_id:
        return

    previous_order = get_order(previous_order_id)
    if not previous_order:
        return

    user_active_connections.pop(previous_order['user_id'], None)
    previous_order['connected_admin_id'] = None
    if previous_order.get('status') == 'connected':
        previous_order['status'] = 'open'
    persist_order(previous_order_id)


def disconnect_admin_session(admin_id):
    """Public helper to disconnect an admin session."""

    _disconnect_admin(admin_id)


def connect_admin_to_order(admin_id, order_id, admin_display_name='Admin'):
    """Connect the admin to an order and notify the user."""

    order = get_order(order_id)
    if not order:
        return False, f"Order `{order_id}` was not found."

    if order.get('status') == 'closed':
        return False, f"Order `{order_id}` is already closed."

    _disconnect_admin(admin_id)

    admin_active_connections[admin_id] = order_id
    user_active_connections[order['user_id']] = order_id
    order['connected_admin_id'] = admin_id
    order['status'] = 'connected'
    persist_order(order_id)

    bot.send_message(
        order['user_id'],
        (
            f"{escape_markdown(admin_display_name, version=1)} has connected to your order `{order_id}`.\n"
            "You can chat here to reach the team."
        ),
        parse_mode='Markdown',
    )

    return True, f"Connected to order `{order_id}`"


def close_order_chat(admin_id, order_id):
    """Close the given order if it is open or connected."""

    order = get_order(order_id)
    if not order:
        return False, f"Order `{order_id}` was not found."

    if order.get('status') == 'closed':
        return False, f"Order `{order_id}` is already closed."

    if admin_active_connections.get(admin_id) == order_id:
        _disconnect_admin(admin_id)

    user_active_connections.pop(order.get('user_id'), None)
    order['connected_admin_id'] = None
    order['status'] = 'closed'
    persist_order(order_id)

    bot.send_message(
        order['user_id'],
        (
            f"Your order `{order_id}` has been closed by the admin.\n"
            "If you need anything else, tap /start to begin again."
        ),
        parse_mode='Markdown',
    )

    return True, f"Order `{order_id}` closed."


def send_message_to_order_user(order_id, text, admin_display_name='Admin'):
    """Send a text message from the admin to the connected user."""

    if not text:
        return False, "Message text cannot be empty."

    order = get_order(order_id)
    if not order:
        return False, f"Order `{order_id}` was not found."

    if order.get('status') != 'connected':
        return False, f"Order `{order_id}` is not connected to the admin."

    user_id = order.get('user_id')
    if not user_id:
        return False, "Unable to find the customer for this order."

    formatted_text = (
        f"{escape_markdown(admin_display_name, version=1)}: "
        f"{escape_markdown(text, version=1)}"
    )

    bot.send_message(user_id, formatted_text, parse_mode='Markdown')
    log_conversation_entry(order_id, 'admin', 'text', text)

    return True, "Message sent."


def send_photo_to_order_user(order_id, photo_bytes, filename, caption='', admin_display_name='Admin'):
    """Send a photo from the admin to the connected user."""

    if not photo_bytes:
        return False, "Photo data is missing."

    order = get_order(order_id)
    if not order:
        return False, f"Order `{order_id}` was not found."

    if order.get('status') != 'connected':
        return False, f"Order `{order_id}` is not connected to the admin."

    user_id = order.get('user_id')
    if not user_id:
        return False, "Unable to find the customer for this order."

    caption = (caption or '').strip()
    caption_lines = [
        f"{escape_markdown(admin_display_name, version=1)} sent a photo.",
    ]

    if caption:
        caption_lines.append(escape_markdown(caption, version=1))

    input_file = types.InputFile(io.BytesIO(photo_bytes), filename or 'upload.jpg')

    sent_message = bot.send_photo(
        user_id,
        input_file,
        caption='\n'.join(caption_lines),
        parse_mode='Markdown',
    )

    file_id = None
    if sent_message and getattr(sent_message, 'photo', None):
        file_id = sent_message.photo[-1].file_id

    log_conversation_entry(
        order_id,
        'admin',
        'photo',
        {
            'file_id': file_id or '',
            'caption': caption,
        },
    )

    return True, "Photo sent."


def _cancel_order_connection(order_id, initiator):
    """Cancel an active order connection for both user and admin."""

    order = get_order(order_id)
    if not order:
        return None

    admin_id = order.get('connected_admin_id')
    user_id = order.get('user_id')

    if admin_id and admin_active_connections.get(admin_id) == order_id:
        admin_active_connections.pop(admin_id, None)

    if user_id and user_active_connections.get(user_id) == order_id:
        user_active_connections.pop(user_id, None)

    order['connected_admin_id'] = None
    order['status'] = 'closed'
    order['cancelled_by'] = initiator
    persist_order(order_id)

    return order, admin_id, user_id


@bot.message_handler(commands=['connect'])
def handle_connect_command(message):
    """Allow the admin to connect to an order for live chat."""

    if not _ensure_admin(message):
        return

    order_id = _extract_order_id_argument(message)
    if not order_id:
        return

    admin_name = message.from_user.first_name or 'Admin'
    success, feedback = connect_admin_to_order(
        message.from_user.id,
        order_id,
        admin_display_name=admin_name,
    )

    bot.reply_to(message, feedback, parse_mode='Markdown')

    if success:
        bot.send_message(
            message.chat.id,
            "Messages will be forwarded while you stay connected.",
        )


@bot.message_handler(commands=['close'])
def handle_close_command(message):
    """Allow the admin to close an order and end live chat."""

    if not _ensure_admin(message):
        return

    order_id = _extract_order_id_argument(message)
    if not order_id:
        return

    success, feedback = close_order_chat(message.from_user.id, order_id)
    bot.reply_to(message, feedback, parse_mode='Markdown')


@bot.message_handler(commands=['cancel'])
def handle_cancel_command(message):
    """Allow users or the admin to cancel an active order connection."""

    if message.from_user.id == ADMIN_USER_ID:
        order_id = admin_active_connections.get(message.from_user.id)
        if not order_id:
            bot.reply_to(message, "You are not connected to any order.")
            return

        result = _cancel_order_connection(order_id, initiator='admin')
        if not result:
            bot.reply_to(message, "Unable to cancel the order right now.")
            return

        order, _, user_id = result
        bot.reply_to(message, f"Order `{order_id}` has been cancelled.", parse_mode='Markdown')

        if user_id:
            bot.send_message(
                user_id,
                (
                    f"Your order `{order_id}` has been cancelled by the admin.\n"
                    "Tap /start to begin again if you need more help."
                ),
                parse_mode='Markdown',
            )
        return

    user_id = message.chat.id
    state = user_states.get(user_id)
    if state and state.get('state') in {'collecting', 'confirming'}:
        user_states[user_id] = {'state': None}
        bot.send_message(
            user_id,
            "Your current order has been cancelled. Tap /start whenever you're ready to try again.",
        )
        return

    order = get_active_order_for_user(user_id) or get_latest_non_closed_order_for_user(user_id)
    if not order:
        bot.send_message(user_id, "You do not have an active order to cancel right now.")
        return

    order_id = order.get('order_id')
    result = _cancel_order_connection(order_id, initiator='user')
    if not result:
        bot.send_message(user_id, "Unable to cancel the order right now. Please try again.")
        return

    order, admin_id, _ = result

    bot.send_message(
        user_id,
        (
            f"Your order `{order_id}` has been cancelled.\n"
            "Tap /start whenever you're ready to create a new order."
        ),
        parse_mode='Markdown',
    )

    if admin_id:
        bot.send_message(
            admin_id,
            f"Order `{order_id}` has been cancelled by the customer.",
            parse_mode='Markdown',
        )


@bot.message_handler(
    func=lambda message: (
        message.from_user.id == ADMIN_USER_ID
        and message.text is not None
        and not message.text.startswith('/')
    ),
    content_types=['text'],
)
def handle_admin_forward(message):
    """Forward admin messages to the connected user."""

    order_id = admin_active_connections.get(message.from_user.id)
    if not order_id:
        bot.reply_to(message, "You are not connected to any order. Use /connect ORDER_ID first.")
        return

    order = get_order(order_id)
    if not order or order.get('status') == 'closed':
        bot.reply_to(message, "This order is no longer active. Please connect again.")
        _disconnect_admin(message.from_user.id)
        return
    admin_name = message.from_user.first_name or 'Admin'
    success, feedback = send_message_to_order_user(
        order_id,
        message.text,
        admin_display_name=admin_name,
    )

    if not success:
        bot.reply_to(message, feedback)


@bot.callback_query_handler(func=lambda call: True)
def callback_query(call):
    """Handle button clicks"""

    # Answer callback query to remove loading state
    bot.answer_callback_query(call.id)

    user_id = call.message.chat.id

    if user_has_active_order(user_id):
        bot.send_message(user_id, ACTIVE_ORDER_WARNING)
        return

    if call.data == 'photo_skip':
        complete_photo_step(user_id, skipped=True)
        return

    if call.data == 'photo_done':
        complete_photo_step(user_id, skipped=False)
        return

    if call.data == 'movies_return':
        markup = create_main_menu()
        bot.send_message(user_id, "Please choose a service:", reply_markup=markup)
        user_states[user_id] = {'state': None}
        return

    service_config = SERVICES.get(call.data)

    if not service_config:
        bot.send_message(user_id, "Sorry, that option is not available right now. Please try again later.")
        return

    send_service_image(user_id, service_config)

    if service_config.submenu_options:
        submenu_markup = types.InlineKeyboardMarkup(row_width=2)
        submenu_buttons = []

        for option_key in service_config.submenu_options:
            option_config = SERVICES.get(option_key)
            if not option_config:
                continue

            submenu_buttons.append(
                types.InlineKeyboardButton(option_config.button_text, callback_data=option_key)
            )

        if len(submenu_buttons) >= 2:
            submenu_markup.add(*submenu_buttons[:2])
            remaining_buttons = submenu_buttons[2:]
        else:
            remaining_buttons = submenu_buttons

        for button in remaining_buttons:
            submenu_markup.add(button)

        submenu_markup.add(types.InlineKeyboardButton("⬅️ Return back...", callback_data='movies_return'))

        submenu_text = service_config.submenu_message or "Please choose an option:"
        bot.send_message(user_id, submenu_text, parse_mode='Markdown', reply_markup=submenu_markup)
        user_states[user_id] = {'state': None}
        return

    # Initialize state for the new service flow
    user_states[user_id] = {
        'state': 'collecting',
        'service_key': call.data,
        'step_index': 0,
        'responses': [],
    }

    progress_service_flow(user_id)


@bot.message_handler(content_types=['photo'])
def handle_photo_upload(message):
    """Handle photo uploads during service collection or live chat."""

    user_id = message.chat.id

    if message.from_user.id == ADMIN_USER_ID:
        order_id = admin_active_connections.get(message.from_user.id)
        if not order_id:
            bot.reply_to(message, "You are not connected to any order. Use /connect ORDER_ID first.")
            return

        order = get_order(order_id)
        if not order or order.get('status') != 'connected':
            bot.reply_to(message, "This order is no longer active. Please connect again.")
            _disconnect_admin(message.from_user.id)
            return

        customer_id = order.get('user_id')
        if not customer_id:
            bot.reply_to(message, "Unable to find the connected customer for this order.")
            return

        admin_name = message.from_user.first_name or 'Admin'
        caption_lines = [
            f"{escape_markdown(admin_name, version=1)} sent a photo.",
        ]

        if message.caption:
            caption_lines.append(escape_markdown(message.caption, version=1))

        bot.send_photo(
            customer_id,
            message.photo[-1].file_id,
            caption='\n'.join(caption_lines),
            parse_mode='Markdown',
        )
        log_conversation_entry(
            order_id,
            'admin',
            'photo',
            {
                'file_id': message.photo[-1].file_id,
                'caption': message.caption or '',
            },
        )
        return

    state = user_states.get(user_id)

    order = get_active_order_for_user(user_id)
    if order:
        admin_id = order.get('connected_admin_id')

        if order.get('status') == 'connected' and admin_id:
            order_id = order.get('order_id')
            user_name = message.from_user.first_name or message.from_user.username or str(user_id)
            caption_lines = [
                f"📷 Photo from {escape_markdown(user_name, version=1)}",
                f"Order ID: `{order_id}`",
            ]

            if message.caption:
                caption_lines.append(escape_markdown(message.caption, version=1))

            bot.send_photo(
                admin_id,
                message.photo[-1].file_id,
                caption='\n'.join(caption_lines),
                parse_mode='Markdown',
            )
            log_conversation_entry(
                order_id,
                'user',
                'photo',
                {
                    'file_id': message.photo[-1].file_id,
                    'caption': message.caption or '',
                },
            )
            return
        else:
            user_active_connections.pop(user_id, None)

    if not state or state.get('state') != 'collecting':
        return

    service_key = state.get('service_key')
    service_config = SERVICES.get(service_key)

    if not service_config:
        return

    step_index = state.get('step_index', 0)

    if step_index >= len(service_config.messages):
        return

    current_message: MessageConfig = service_config.messages[step_index]

    if not current_message.expects_photo:
        if not user_has_active_order(user_id):
            bot.send_message(user_id, "Please use /start to begin ordering! 😊")
        return

    photo_file_id = message.photo[-1].file_id
    photo_file_ids = state.get('photo_file_ids', [])
    photo_file_ids.append(photo_file_id)
    state['photo_file_ids'] = photo_file_ids

    photos_received = state.get('photos_received', 0) + 1
    state['photos_received'] = photos_received

    prompt_message_id = state.get('pending_photo_prompt_message_id')

    if prompt_message_id:
        plural_suffix = '' if photos_received == 1 else 's'
        prompt_text = state.get('pending_photo_prompt_text') or "Photo Upload"
        summary_text = (
            f"{prompt_text}\n\n"
            f"We received {photos_received} photo{plural_suffix}. Please click done once all your photos have been received!"
        )

        markup = types.InlineKeyboardMarkup()
        markup.add(types.InlineKeyboardButton("Done!", callback_data='photo_done'))

        bot.edit_message_text(
            summary_text,
            chat_id=user_id,
            message_id=prompt_message_id,
            reply_markup=markup,
        )


@bot.message_handler(func=lambda message: True)
def handle_user_input(message):
    """Handle user text input"""
    user_id = message.chat.id
    if message.from_user.id == ADMIN_USER_ID:
        return

    order = get_active_order_for_user(user_id)

    if order:
        order_id = order.get('order_id')
        admin_id = order.get('connected_admin_id')

        if message.text and message.text.startswith('/'):
            if message.text.split()[0].lower() != '/cancel':
                bot.send_message(
                    user_id,
                    ACTIVE_ORDER_WARNING,
                )
            return

        if order.get('status') == 'connected' and admin_id and order_id:
            user_name = message.from_user.first_name or message.from_user.username or str(user_id)
            text = message.text or ''
            log_conversation_entry(order_id, 'user', 'text', text)
            formatted_text = (
                f"💬 Message from {escape_markdown(user_name, version=1)}\n"
                f"Order ID: `{order_id}`\n"
                f"{escape_markdown(text, version=1)}"
            )

            bot.send_message(admin_id, formatted_text, parse_mode='Markdown')
            return

        user_active_connections.pop(user_id, None)

    state = user_states.get(user_id)

    if state and state.get('state') == 'confirming':
        user_response = (message.text or '').strip().lower()

        if user_response == 'yes':
            service_config = SERVICES.get(state.get('service_key'))
            finalize_order(user_id, state, service_config)
            return

        if user_response.startswith('/cancel'):
            handle_cancel_command(message)
            return

        bot.send_message(user_id, INVALID_CONFIRMATION_RESPONSE_TEXT)
        return

    if state and state.get('state') == 'collecting':
        service_key = state.get('service_key')
        service_config = SERVICES.get(service_key)

        if not service_config:
            user_states[user_id] = {'state': None}
            if not user_has_active_order(user_id):
                bot.send_message(user_id, "Please use /start to begin ordering! 😊")
            return

        step_index = state.get('step_index', 0)
        messages = service_config.messages

        if step_index >= len(messages):
            # No more steps to process; confirm before finalizing the order
            prompt_order_confirmation(user_id, state, service_config)
            return

        current_message: MessageConfig = messages[step_index]

        if current_message.requires_response:
            if current_message.expects_photo:
                bot.send_message(
                    user_id,
                    "Please upload the requested screenshots or use the buttons below to continue.",
                )
                return

            state['responses'].append({
                'key': current_message.response_key or f'step_{step_index}',
                'label': current_message.response_label,
                'value': message.text,
            })
            state['step_index'] += 1
            progress_service_flow(user_id)
        else:
            # Should not happen, but advance just in case
            state['step_index'] += 1
            progress_service_flow(user_id)
    else:
        # If user sends random message without clicking a button first
        if not user_has_active_order(user_id):
            bot.send_message(user_id, "Please use /start to begin ordering! 😊")

if __name__ == '__main__':
    if START_WEB_WITH_BOT:
        try:
            from web import start_flask_app_in_thread

            start_flask_app_in_thread(start_bot_thread=False)
            print("Flask web dashboard is running in the background.")
        except Exception as exc:
            print(f"Failed to start the Flask web dashboard: {exc}")

    print("Bot is running...")
    bot.infinity_polling()
