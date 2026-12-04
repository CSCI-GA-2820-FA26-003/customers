# Copyright 2016, 2024 John J. Rofrano. All Rights Reserved.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
# https://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""
Package: service
Package for the application models and service routes
This module creates and configures the Flask app and sets up the logging
and SQL database
"""

import sys
from flask import Flask, Request
from flask_restx import Api
from werkzeug.exceptions import BadRequest
from service import config
from service.common import log_handlers

# Will be initialized when the app is created
api = None  # pylint: disable=invalid-name


class JSONRequest(Request):
    """Request that explains malformed JSON even when debug mode is off

    Flask replaces the parser's message with a generic one outside debug
    mode, which leaves API clients guessing what was wrong with their body.
    """

    def on_json_loading_failed(self, e):
        if e is None:
            # Missing or wrong Content-Type: keep Flask's 415 response
            return super().on_json_loading_failed(e)
        raise BadRequest(f"Malformed JSON in request body: {e}") from e


############################################################
# Initialize the Flask instance
############################################################
def create_app():
    """Initialize the core application."""
    # Create Flask application
    app = Flask(__name__)
    app.request_class = JSONRequest
    app.config.from_object(config)

    # Initialize Plugins
    # pylint: disable=import-outside-toplevel
    from service.models import db

    db.init_app(app)

    # The index page must be registered BEFORE the Api, which also claims "/"
    @app.route("/")
    def index():
        """Root URL response"""
        return app.send_static_file("index.html")

    # Configure Swagger before initializing it
    app.config["RESTX_ERROR_404_HELP"] = False

    global api  # pylint: disable=global-statement
    api = Api(
        app,
        version="1.0.0",
        title="Customers REST API Service",
        description="This is the Customer service.",
        default="customers",
        default_label="Customer operations",
        doc="/apidocs/",
        prefix="/api",
    )

    with app.app_context():
        # Dependencies require we import the routes AFTER the Flask app is created
        # pylint: disable=wrong-import-position, wrong-import-order, unused-import
        from service import routes, models  # noqa: F401 E402
        from service.common import error_handlers, cli_commands  # noqa: F401, E402
        from service.common.db_upgrade import upgrade_db

        try:
            db.create_all()
            upgrade_db(db)
        except Exception as error:  # pylint: disable=broad-except
            app.logger.critical("%s: Cannot continue", error)
            # gunicorn requires exit code 4 to stop spawning workers when they die
            sys.exit(4)

        # Set up logging for production
        log_handlers.init_logging(app, "gunicorn.error")

        app.logger.info(70 * "*")
        app.logger.info("  S E R V I C E   R U N N I N G  ".center(70, "*"))
        app.logger.info(70 * "*")

        app.logger.info("Service initialized!")

        return app
