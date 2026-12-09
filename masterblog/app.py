"""MasterBlog Form app by Flask."""

import os
import secrets
import warnings

from flask import Flask
from flask_wtf.csrf import CSRFProtect
from blogs_routes import posts


app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 64 * 1024
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY")
if not app.config["SECRET_KEY"]:
    warnings.warn("SECRET_KEY is not set; using a random key, sessions reset on restart.")
    app.config["SECRET_KEY"] = secrets.token_hex(32)

csrf = CSRFProtect(app)
app.register_blueprint(posts, url_prefix="/")


if __name__ == "__main__":
    app.run(
        debug=os.environ.get("FLASK_DEBUG") == "1",
        host=os.environ.get("FLASK_HOST", "127.0.0.1"),
        port=5000,
    )
