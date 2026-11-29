######################################################################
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
######################################################################

"""
Customer Service

This service implements a REST API that allows you to Create, Read, Update
and Delete Customer
"""

from flask import current_app as app, jsonify  # Import Flask application
from flask_restx import Api
from service.common import status


######################################################################
# GET INDEX (must stay above the Api, which also claims "/")
######################################################################
@app.route("/")
def index():
    """Root URL response"""
    return app.send_static_file("index.html")


################################################################
# Configure Swagger before initializing it
################################################################
api = Api(
    app,
    version="1.0.0",
    title="Customers REST API Service",
    description="This is the Customer service.",
    default="customers",
    default_label="Customer operations",
    doc="/apidocs",
)


######################################################################
# GET HEALTH
######################################################################
@app.route("/health")
def health():
    """Kubernetes health check"""
    return jsonify({"status": "OK"}), status.HTTP_200_OK


######################################################################
#  R E S T   A P I   E N D P O I N T S
######################################################################


from service import routes_create  # noqa: F401,E402 # pylint: disable=all
from service import routes_read  # noqa: F401,E402 # pylint: disable=all
from service import routes_update  # noqa: F401,E402 # pylint: disable=all
from service import routes_delete  # noqa: F401,E402 # pylint: disable=all
