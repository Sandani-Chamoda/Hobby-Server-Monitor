import falcon
import os
import json
import base64
import hmac
import hashlib
import time
from db.database import execute_query

SECRET_KEY = os.getenv("SECRET_KEY", "fallback_secret_key_change_in_prod")
TOKEN_EXPIRY_HOURS = 24  # Token expires after 24 hours


def verify_token(token):
    try:
        data_b64, signature = token.split(".")
        expected_sig = hmac.new(SECRET_KEY.encode(), data_b64.encode(), hashlib.sha256).hexdigest()
        if hmac.compare_digest(signature, expected_sig):
            decoded_json = base64.b64decode(data_b64.encode()).decode()
            payload = json.loads(decoded_json)
            
            # Check token expiration
            exp = payload.get("exp")
            if exp and time.time() > exp:
                return None  # Token expired
            
            return payload
    except Exception:
        return None
    return None


def generate_token(user_payload):
    # Add expiration time (24 hours from now)
    exp_time = int(time.time()) + (TOKEN_EXPIRY_HOURS * 3600)
    user_payload_with_exp = {**user_payload, "exp": exp_time}
    
    data_json = json.dumps(user_payload_with_exp)
    data_b64 = base64.b64encode(data_json.encode()).decode()
    signature = hmac.new(SECRET_KEY.encode(), data_b64.encode(), hashlib.sha256).hexdigest()
    return f"{data_b64}.{signature}"


class AuthMiddleware:
    def process_request(self, req, resp):
        # 1. ALWAYS ALLOW CORS PREFLIGHT (OPTIONS) REQUESTS
        if req.method == 'OPTIONS':
            resp.status = falcon.HTTP_200
            return

        # 2. Skip authentication for public routes (e.g. login, callback, health)
        if req.path.startswith('/api/auth/') or req.path == '/api/health':
            return

        # 3. Verify Authorization header
        auth_header = req.get_header('Authorization')
        if not auth_header or not auth_header.startswith('Bearer '):
            raise falcon.HTTPUnauthorized(
                title='Unauthorized',
                description='Missing or invalid authorization token.'
            )

        token = auth_header.split(' ')[1]
        user_payload = verify_token(token)

        if not user_payload or "email" not in user_payload:
            raise falcon.HTTPUnauthorized(
                title='Unauthorized',
                description='Token expired or signature invalid.'
            )

        # 4. Fetch user details from database
        db_user = execute_query(
            "SELECT id, email, role FROM users WHERE email = ?;",
            (user_payload["email"],),
            fetchone=True
        )

        if not db_user:
            raise falcon.HTTPForbidden(
                title="Forbidden",
                description="User access revoked or not invited."
            )

        # Attach database user object to request context
        req.context.user = db_user


class RequireAdmin:
    def process_resource(self, req, resp, resource, params):
        if req.path == "/api/health" or req.path.startswith("/api/auth"):
            return

        user = getattr(req.context, "user", None)
        if not user or user.get("role") != "admin":
            raise falcon.HTTPForbidden(
                title="Forbidden",
                description="Admin privileges required for this resource."
            )