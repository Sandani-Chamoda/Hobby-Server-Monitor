import falcon
from middleware.auth import AuthMiddleware
from routes.auth import OAuthLoginResource, OAuthCallbackResource
from db.database import execute_query
from routes.users import UsersCollectionResource, SingleUserResource

class HealthResource:
    def on_get(self, req, resp):
        try:
            result = execute_query("SELECT count(*) as count FROM users;", fetchone=True)
            db_status = "healthy"
        except Exception as e:
            db_status = f"unhealthy: {str(e)}"

        resp.status = falcon.HTTP_200
        resp.media = {
            "status": "online",
            "database": db_status,
            "message": "Hobby Server Monitor Backend is running!"
        }

# Initialize Falcon Application with Auth Middleware
app = falcon.App(middleware=[AuthMiddleware()])

# Routes
app.add_route('/api/health', HealthResource())
app.add_route('/api/auth/login', OAuthLoginResource())
app.add_route('/api/auth/callback', OAuthCallbackResource())
app.add_route("/api/users", UsersCollectionResource())
app.add_route("/api/users/{user_id}", SingleUserResource())

if __name__ == '__main__':
    from wsgiref.simple_server import make_server
    print("🚀 Starting Falcon Server on http://0.0.0.0:8000 ...")
    httpd = make_server('0.0.0.0', 8000, app)
    httpd.serve_forever()
