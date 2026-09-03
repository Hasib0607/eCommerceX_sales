from functools import wraps
from flask import request, jsonify

from bot.config import ADMIN_API_TOKEN


def require_admin_token(view_func):
    """
    Protect sensitive routes with a static admin token.

    Client must send:
    X-Admin-Token: <your token>
    """
    @wraps(view_func)
    def wrapper(*args, **kwargs):
        # Read token from custom request header
        provided_token = request.headers.get("X-Admin-Token", "").strip()

        # Fail safely if token is missing in server config
        if not ADMIN_API_TOKEN:
            return jsonify({
                "success": False,
                "error": "Server admin token is not configured"
            }), 500

        # Reject missing or invalid token
        if not provided_token or provided_token != ADMIN_API_TOKEN:
            return jsonify({
                "success": False,
                "error": "Unauthorized"
            }), 401

        return view_func(*args, **kwargs)

    return wrapper