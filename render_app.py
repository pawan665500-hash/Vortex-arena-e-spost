
import os
from werkzeug.middleware.dispatcher import DispatcherMiddleware

# Import existing Flask applications
from user_app import app as user_app
from admin_panel import app as admin_app

# Keep separate session cookies
user_app.config["SESSION_COOKIE_NAME"] = "voltage_user_session"
admin_app.config["SESSION_COOKIE_NAME"] = "voltage_admin_session"

# Main website: User Panel
# Admin website: /admin
application = DispatcherMiddleware(
    user_app,
    {
        "/admin": admin_app
    }
)

# Health check
@user_app.route("/health")
def health():
    return {"status": "ok", "service": "Voltage Arena"}
