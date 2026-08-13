import falcon
import os
import requests
from db.database import execute_query
from middleware.auth import generate_token

class OAuthLoginResource:
    def on_get(self, req, resp):
        client_id = os.getenv("GOOGLE_CLIENT_ID", "")
        redirect_uri = os.getenv("GOOGLE_REDIRECT_URI", "http://localhost:8000/api/auth/callback")

        google_auth_url = (
            "https://accounts.google.com/o/oauth2/v2/auth?"
            "response_type=code&"
            f"client_id={client_id}&"
            f"redirect_uri={redirect_uri}&"
            "scope=openid%20email%20profile"
        )
        raise falcon.HTTPFound(google_auth_url)

class OAuthCallbackResource:
    def on_get(self, req, resp):
        client_id = os.getenv("GOOGLE_CLIENT_ID", "")
        client_secret = os.getenv("GOOGLE_CLIENT_SECRET", "")
        redirect_uri = os.getenv("GOOGLE_REDIRECT_URI", "http://localhost:8000/api/auth/callback")
        bootstrap_admin_email = os.getenv("BOOTSTRAP_ADMIN_EMAIL", "admin@example.com")

        code = req.get_param("code")
        if not code:
            raise falcon.HTTPClientError("400", "Missing OAuth code.")
        
        res = requests.post("https://oauth2.googleapis.com/token", data={
            "code": code,
            "client_id": client_id,
            "client_secret": client_secret,
            "redirect_uri": redirect_uri,
            "grant_type": "authorization_code"
        })
        if res.status_code != 200:
            raise falcon.HTTPBadRequest(title="Authentication Failed", description="Failed to exchange OAuth token.")
        
        tokens = res.json()
        userinfo = requests.get(
            "https://www.googleapis.com/oauth2/v2/userinfo", 
            headers={"Authorization": f"Bearer {tokens.get('access_token')}"}
        ).json()
        
        email = userinfo.get("email")
        if not email:
            raise falcon.HTTPBadRequest(title="Authentication Failed", description="Unable to retrieve email from Google OAuth.")

        db_user = execute_query("SELECT id, email, role FROM users WHERE email = ?;", (email,), fetchone=True)
        if not db_user:
            if email == bootstrap_admin_email:
                execute_query("INSERT INTO users (email, role) VALUES (?, 'admin');", (email,), commit=True)
                db_user = execute_query("SELECT id, email, role FROM users WHERE email = ?;", (email,), fetchone=True)
                execute_query("INSERT INTO quotas (user_id, max_cpu_cores, max_ram_mb, max_disk_gb) VALUES (?, 16.0, 32768, 500);", (db_user["id"],), commit=True)
            else:
                raise falcon.HTTPForbidden(title="Access Denied", description="You have not been invited.")
        
        session_token = generate_token({"id": db_user["id"], "email": db_user["email"], "role": db_user["role"]})
        resp.status = falcon.HTTP_200
        resp.media = {"message": "Authentication successful", "token": session_token, "user": db_user}