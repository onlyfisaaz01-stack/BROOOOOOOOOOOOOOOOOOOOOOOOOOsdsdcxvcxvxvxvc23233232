"""Simple web dashboard for managing ProductSellBot live chats."""

import io
import mimetypes
import os
import threading
from typing import Any, Dict, List, Optional

from flask import (
    Flask,
    flash,
    jsonify,
    redirect,
    render_template_string,
    request,
    send_file,
    url_for,
)

from bot import (
    ADMIN_USER_ID,
    bot,
    connect_admin_to_order,
    close_order_chat,
    disconnect_admin_session,
    get_all_orders,
    get_conversation_history,
    get_order,
    send_message_to_order_user,
    send_photo_to_order_user,
)

app = Flask(__name__)
app.secret_key = os.environ.get("WEB_APP_SECRET_KEY", "change-me")
#
# Most customer-facing chat notifications attribute responses that originate
# from the dashboard to whatever name is stored in ``WEB_ADMIN_DISPLAY_NAME``.
# Several users expect those updates to simply say "Admin" so that the chat
# experience matches the Telegram-based workflow, so default to that label
# unless an override is explicitly provided via the environment.
WEB_ADMIN_DISPLAY_NAME = os.environ.get("WEB_ADMIN_DISPLAY_NAME", "Admin")
START_BOT_WITH_WEB = os.environ.get("WEB_APP_START_BOT", "1") != "0"
WEB_APP_DEBUG = os.environ.get("WEB_APP_DEBUG", "1") != "0"
WEB_APP_HOST = os.environ.get("WEB_APP_HOST", "0.0.0.0")
WEB_APP_PORT = int(os.environ.get("WEB_APP_PORT", "5000"))
app.debug = WEB_APP_DEBUG
_bot_thread = None
_photo_cache: Dict[str, Dict[str, Any]] = {}


def _should_start_bot_with_flask() -> bool:
    """Return True if the Flask process should spin up the bot thread."""

    if not START_BOT_WITH_WEB:
        return False

    # When Flask runs in debug mode it starts a reloader process that executes
    # the module twice. We only want to start the polling thread from the
    # actual server process to avoid multiple ``getUpdates`` calls which result
    # in Telegram's ``409 conflict`` error. The reloader marks the serving
    # process via the WERKZEUG_RUN_MAIN flag.
    if app.debug:
        return os.environ.get("WERKZEUG_RUN_MAIN") == "true"

    return True


def _ensure_bot_running():
    global _bot_thread
    if _bot_thread or not START_BOT_WITH_WEB:
        return

    _bot_thread = threading.Thread(target=bot.infinity_polling, daemon=True)
    _bot_thread.start()


def _run_flask_app(start_bot_thread: bool = True, use_reloader: Optional[bool] = None):
    """Start the Flask development server."""

    if start_bot_thread and _should_start_bot_with_flask():
        _ensure_bot_running()

    if use_reloader is None:
        use_reloader = WEB_APP_DEBUG

    app.run(
        debug=WEB_APP_DEBUG,
        host=WEB_APP_HOST,
        port=WEB_APP_PORT,
        use_reloader=use_reloader,
    )


def start_flask_app_in_thread(start_bot_thread: bool = False):
    """Launch the Flask app in a background daemon thread."""

    flask_thread = threading.Thread(
        target=_run_flask_app,
        kwargs={'start_bot_thread': start_bot_thread, 'use_reloader': False},
        daemon=True,
    )
    flask_thread.start()
    return flask_thread


def _sorted_orders() -> List[Dict[str, Any]]:
    """Return orders sorted by most recent creation time."""

    def _sort_key(order: Dict[str, Any]):
        return order.get('created_at') or order.get('order_id')

    latest_orders = get_all_orders(force_refresh=True)
    return sorted(latest_orders, key=_sort_key, reverse=True)


ORDER_TABLE_TEMPLATE = """
{% if orders %}
<table>
  <thead>
    <tr>
      <th>Order ID</th>
      <th>Service</th>
      <th>Status</th>
      <th>Customer</th>
      <th></th>
    </tr>
  </thead>
  <tbody>
    {% for order in orders %}
    <tr>
      <td><code>{{ order.order_id }}</code></td>
      <td>{{ order.service_name }}</td>
      <td class=\"status-{{ order.status }}\">{{ order.status|capitalize }}</td>
      <td>{{ order.username or order.full_name or 'Unavailable' }}</td>
      <td class=\"actions\">
        <a href="{{ url_for('view_order', order_id=order.order_id) }}">Open chat</a>
      </td>
    </tr>
    {% endfor %}
  </tbody>
</table>
{% else %}
  <div class=\"empty-state\">No orders have been created yet.</div>
{% endif %}
"""


DASHBOARD_TEMPLATE = """
<!doctype html>
<html lang=\"en\">
  <head>
    <meta charset=\"utf-8\">
    <title>ProductSellBot - Orders</title>
    <style>
      body { font-family: Arial, sans-serif; margin: 0 auto; padding: 2rem; max-width: 960px; background: #f8f9fa; }
      h1 { margin-bottom: 1rem; }
      table { width: 100%; border-collapse: collapse; background: white; }
      th, td { padding: 0.75rem; border-bottom: 1px solid #e9ecef; text-align: left; }
      tr:hover { background: #f1f3f5; }
      .status-open { color: #e67e22; font-weight: bold; }
      .status-connected { color: #2e7d32; font-weight: bold; }
      .status-closed { color: #c62828; font-weight: bold; }
      .actions a { margin-right: 0.5rem; text-decoration: none; color: #0d6efd; }
      .flash { padding: 0.75rem 1rem; border-radius: 6px; margin-bottom: 1rem; background: #fff3cd; border: 1px solid #ffeeba; }
      .empty-state { text-align: center; padding: 2rem; color: #6c757d; background: white; border: 1px dashed #ced4da; border-radius: 8px; }
    </style>
  </head>
  <body>
    <h1>Orders Overview</h1>
    {% with messages = get_flashed_messages() %}
      {% if messages %}
        {% for message in messages %}
          <div class=\"flash\">{{ message }}</div>
        {% endfor %}
      {% endif %}
    {% endwith %}

    <div id=\"orders-container\">{{ orders_table_html|safe }}</div>

    <script>
      (function() {
        const ordersContainer = document.getElementById('orders-container');
        if (!ordersContainer) {
          return;
        }

        const ordersListUrl = "{{ url_for('order_list') }}";

        async function refreshOrders() {
          try {
            const response = await fetch(ordersListUrl, { headers: { 'Accept': 'application/json' } });
            if (!response.ok) {
              return;
            }
            const data = await response.json();
            if (data.orders_html) {
              ordersContainer.innerHTML = data.orders_html;
            }
          } catch (error) {
            console.error('Failed to refresh orders', error);
          }
        }

        setInterval(refreshOrders, 5000);
      })();
    </script>
  </body>
</html>
"""


MESSAGE_LOG_TEMPLATE = """
{% if history %}
  {% for entry in history %}
    <div class=\"message {{ entry.sender }}\">
      <div class=\"meta\">{{ entry.sender|title }} · {{ entry.timestamp }}</div>
      {% if entry.type == 'text' %}
        <div>{{ entry.content | replace('\n', '<br>') | safe }}</div>
      {% elif entry.type == 'photo' %}
        {% if entry.content.file_id %}
          <div class=\"photo-preview\">
            <img src="{{ url_for('order_photo', order_id=order.order_id, file_id=entry.content.file_id) }}" alt=\"Chat photo\" loading=\"lazy\" />
          </div>
        {% else %}
          <div>📷 Photo</div>
        {% endif %}
        {% if entry.content.caption %}
          <div><em>{{ entry.content.caption }}</em></div>
        {% endif %}
      {% else %}
        <div>{{ entry.content }}</div>
      {% endif %}
    </div>
  {% endfor %}
{% else %}
  <div class=\"empty-log\">No chat messages yet.</div>
{% endif %}
"""


CHAT_TEMPLATE = """
<!doctype html>
<html lang=\"en\">
  <head>
    <meta charset=\"utf-8\">
    <title>Chat {{ order.order_id }}</title>
    <style>
      body { font-family: Arial, sans-serif; margin: 0 auto; padding: 2rem; max-width: 960px; background: #f8f9fa; }
      a { color: #0d6efd; }
      .chat-container { background: white; padding: 1.5rem; border-radius: 12px; box-shadow: 0 2px 6px rgba(0,0,0,0.05); }
      .header { display: flex; justify-content: space-between; align-items: center; margin-bottom: 1rem; }
      .order-meta { color: #6c757d; }
      .message-log { border: 1px solid #e9ecef; border-radius: 8px; padding: 1rem; max-height: 480px; overflow-y: auto; background: #fefefe; }
      .message { margin-bottom: 1rem; padding: 0.75rem 1rem; border-radius: 12px; }
      .message.user { background: #e3f2fd; align-self: flex-start; }
      .message.admin { background: #ede7f6; align-self: flex-end; }
      .message .meta { font-size: 0.85rem; color: #495057; margin-bottom: 0.25rem; }
      form { margin-top: 1rem; }
      textarea { width: 100%; min-height: 120px; padding: 0.75rem; border-radius: 8px; border: 1px solid #ced4da; }
      button { margin-top: 0.75rem; padding: 0.6rem 1.2rem; border: none; border-radius: 6px; background: #0d6efd; color: white; cursor: pointer; }
      button.secondary { background: #6c757d; }
      .actions { display: flex; gap: 0.5rem; flex-wrap: wrap; }
      .flash { padding: 0.75rem 1rem; border-radius: 6px; margin-bottom: 1rem; background: #fff3cd; border: 1px solid #ffeeba; }
      .empty-log { text-align: center; color: #adb5bd; padding: 2rem 0; }
      .photo-preview { margin-bottom: 0.5rem; }
      .photo-preview img { max-width: 100%; border-radius: 8px; border: 1px solid #dee2e6; }
      .upload-form { border: 1px dashed #ced4da; border-radius: 8px; padding: 1rem; background: #fff; }
      .upload-form input[type="file"], .upload-form input[type="text"] { width: 100%; margin-top: 0.5rem; padding: 0.5rem; border-radius: 6px; border: 1px solid #ced4da; }
      .upload-form label { font-weight: bold; display: block; }
    </style>
  </head>
  <body>
    <p><a href="{{ url_for('dashboard') }}">← Back to orders</a></p>
    {% with messages = get_flashed_messages() %}
      {% if messages %}
        {% for message in messages %}
          <div class=\"flash\">{{ message }}</div>
        {% endfor %}
      {% endif %}
    {% endwith %}
    <div class=\"chat-container\">
      <div class=\"header\">
        <div>
          <h2>Order {{ order.order_id }}</h2>
          <div class=\"order-meta\">
            Status: <strong>{{ order.status|capitalize }}</strong> · Service: {{ order.service_name }}
          </div>
        </div>
        <div class=\"actions\">
          {% if order.status != 'connected' %}
          <form method=\"post\" action="{{ url_for('connect_order', order_id=order.order_id) }}">
            <button type=\"submit\">Connect</button>
          </form>
          {% else %}
          <form method=\"post\" action="{{ url_for('disconnect_order', order_id=order.order_id) }}">
            <button type=\"submit\" class=\"secondary\">Disconnect</button>
          </form>
          {% endif %}
          <form method=\"post\" action="{{ url_for('close_order', order_id=order.order_id) }}">
            <button type=\"submit\" class=\"secondary\">Close order</button>
          </form>
        </div>
      </div>

      <div class=\"message-log\" id=\"message-log\">{{ message_log_html|safe }}</div>

      {% if order.status == 'connected' %}
      <form method=\"post\" action="{{ url_for('send_message', order_id=order.order_id) }}">
        <label for=\"message\">Send a message as {{ admin_name }}</label>
        <textarea id=\"message\" name=\"message\" placeholder=\"Type your reply...\"></textarea>
        <button type=\"submit\">Send message</button>
      </form>
      <form method=\"post\" action="{{ url_for('send_photo', order_id=order.order_id) }}" enctype=\"multipart/form-data\" class=\"upload-form\">
        <label for=\"photo\">Upload a screenshot to send</label>
        <input type=\"file\" id=\"photo\" name=\"photo\" accept=\"image/*\" required>
        <input type=\"text\" name=\"caption\" placeholder=\"Optional caption...\">
        <button type=\"submit\">Send photo</button>
      </form>
      {% else %}
        <p class=\"order-meta\">Connect to this order to start chatting.</p>
      {% endif %}
    </div>
    <script>
      (function() {
        const messageLog = document.getElementById('message-log');
        if (!messageLog) {
          return;
        }

        const historyUrl = "{{ url_for('order_history', order_id=order.order_id) }}";

        async function refreshHistory() {
          try {
            const response = await fetch(historyUrl, { headers: { 'Accept': 'application/json' } });
            if (!response.ok) {
              return;
            }
            const data = await response.json();
            if (data.history_html) {
              const atBottom = Math.abs(messageLog.scrollHeight - messageLog.clientHeight - messageLog.scrollTop) < 5;
              messageLog.innerHTML = data.history_html;
              if (atBottom) {
                messageLog.scrollTop = messageLog.scrollHeight;
              }
            }
          } catch (err) {
            console.error('Failed to refresh chat history', err);
          }
        }

        setInterval(refreshHistory, 5000);
      })();
    </script>
  </body>
</html>
"""


@app.route('/')
def dashboard():
    sorted_orders = _sorted_orders()
    orders_table_html = render_template_string(
        ORDER_TABLE_TEMPLATE,
        orders=sorted_orders,
    )
    return render_template_string(
        DASHBOARD_TEMPLATE,
        orders_table_html=orders_table_html,
    )


@app.get('/orders/list')
def order_list():
    sorted_orders = _sorted_orders()
    orders_html = render_template_string(
        ORDER_TABLE_TEMPLATE,
        orders=sorted_orders,
    )
    last_timestamp = sorted_orders[0]['created_at'] if sorted_orders else None
    return jsonify({'orders_html': orders_html, 'last_timestamp': last_timestamp})


@app.route('/orders/<order_id>')
def view_order(order_id):
    order = get_order(order_id)
    if not order:
        flash(f"Order {order_id} was not found.")
        return redirect(url_for('dashboard'))

    history = get_conversation_history(order_id)
    message_log_html = render_template_string(
        MESSAGE_LOG_TEMPLATE,
        order=order,
        history=history,
    )
    return render_template_string(
        CHAT_TEMPLATE,
        order=order,
        history=history,
        admin_name=WEB_ADMIN_DISPLAY_NAME,
        message_log_html=message_log_html,
    )


@app.post('/orders/<order_id>/connect')
def connect_order(order_id):
    success, feedback = connect_admin_to_order(
        ADMIN_USER_ID,
        order_id,
        admin_display_name=WEB_ADMIN_DISPLAY_NAME,
    )
    flash(feedback)
    return redirect(url_for('view_order', order_id=order_id))


@app.post('/orders/<order_id>/disconnect')
def disconnect_order(order_id):
    order = get_order(order_id)
    if order and order.get('connected_admin_id') == ADMIN_USER_ID:
        disconnect_admin_session(ADMIN_USER_ID)
        flash(f"Disconnected from order {order_id}.")
    else:
        flash("You are not connected to this order.")
    return redirect(url_for('view_order', order_id=order_id))


@app.post('/orders/<order_id>/close')
def close_order(order_id):
    success, feedback = close_order_chat(ADMIN_USER_ID, order_id)
    flash(feedback)
    return redirect(url_for('view_order', order_id=order_id))


@app.post('/orders/<order_id>/message')
def send_message(order_id):
    message_text = (request.form.get('message') or '').strip()
    success, feedback = send_message_to_order_user(
        order_id,
        message_text,
        admin_display_name=WEB_ADMIN_DISPLAY_NAME,
    )
    flash(feedback)
    return redirect(url_for('view_order', order_id=order_id))


@app.post('/orders/<order_id>/photo')
def send_photo(order_id):
    upload = request.files.get('photo')
    caption = (request.form.get('caption') or '').strip()

    if not upload or not upload.filename:
        flash('Please choose an image to upload before sending.')
        return redirect(url_for('view_order', order_id=order_id))

    photo_bytes = upload.read()
    success, feedback = send_photo_to_order_user(
        order_id,
        photo_bytes,
        upload.filename,
        caption,
        admin_display_name=WEB_ADMIN_DISPLAY_NAME,
    )
    flash(feedback)
    return redirect(url_for('view_order', order_id=order_id))


@app.get('/orders/<order_id>/history')
def order_history(order_id):
    order = get_order(order_id)
    if not order:
        return jsonify({'error': 'Order not found'}), 404

    history = get_conversation_history(order_id)
    message_log_html = render_template_string(
        MESSAGE_LOG_TEMPLATE,
        order=order,
        history=history,
    )
    last_timestamp = history[-1]['timestamp'] if history else None
    return jsonify({'history_html': message_log_html, 'last_timestamp': last_timestamp})


def _fetch_photo_bytes(file_id: str):
    if not file_id:
        return None

    cached = _photo_cache.get(file_id)
    if cached:
        return cached

    try:
        file_info = bot.get_file(file_id)
        file_content = bot.download_file(file_info.file_path)
    except Exception:
        return None

    filename = os.path.basename(file_info.file_path)
    mimetype = mimetypes.guess_type(filename)[0] or 'application/octet-stream'

    cached = {
        'content': file_content,
        'filename': filename,
        'mimetype': mimetype,
    }
    _photo_cache[file_id] = cached
    return cached


@app.get('/orders/<order_id>/photos/<file_id>')
def order_photo(order_id, file_id):
    order = get_order(order_id)
    if not order:
        return "Order not found", 404

    photo_payload = _fetch_photo_bytes(file_id)
    if not photo_payload:
        return "Photo not available", 404

    return send_file(
        io.BytesIO(photo_payload['content']),
        mimetype=photo_payload['mimetype'],
        download_name=photo_payload['filename'],
    )


if __name__ == '__main__':
    _run_flask_app(start_bot_thread=True)
