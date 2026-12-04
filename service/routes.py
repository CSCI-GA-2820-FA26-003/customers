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

from flask import (
    abort,
    current_app as app,
    jsonify,
    request,
)  # Import Flask application
from flask_restx import fields, Resource, reqparse
from werkzeug.exceptions import HTTPException
from service.models import (
    Customer,
    DataValidationError,
    DuplicateEmailError,
    EMAIL_PATTERN,
    MEMBERSHIP_LEVELS,
    POSTAL_CODE_PATTERN,
    US_STATE_CODES,
)
from service.common import status
from service import api  # pylint: disable=cyclic-import

#####################################################################
# Swagger models : document what can be sent and what comes back
#####################################################################
create_model = api.model(
    "Customer",
    {
        "first_name": fields.String(
            required=True, description="The customer's first name"
        ),
        "last_name": fields.String(
            required=True, description="The customer's last name"
        ),
        "email": fields.String(
            required=True, description="The customer's unique email"
        ),
        "street": fields.String(required=True, description="Street address"),
        "city": fields.String(required=True, description="City"),
        "state": fields.String(required=True, description="Two-letter US state code"),
        "postal_code": fields.String(
            required=True, description="ZIP code (12345 or 12345-6789)"
        ),
    },
)

customer_model = api.inherit(
    "CustomerModel",
    create_model,
    {
        "id": fields.Integer(readOnly=True, description="Id assigned by the service"),
        "membership_level": fields.String(
            enum=list(MEMBERSHIP_LEVELS), description="bronze, silver or gold"
        ),
    },
)


membership_model = api.model(
    "MembershipChange",
    {
        "target_level": fields.String(
            required=True,
            enum=list(MEMBERSHIP_LEVELS),
            description="The membership level to move to",
        ),
    },
)

error_model = api.model(
    "Error",
    {
        "status": fields.Integer(description="The HTTP status code"),
        "error": fields.String(description="The HTTP status name"),
        "message": fields.String(description="What went wrong"),
    },
)


###################################################################
# Error handlers for our own exceptions (same JSON shape as before)
###################################################################
# DuplicateEmailError must come first: it is a subclass of DataValidationError
@api.errorhandler(DuplicateEmailError)
def duplicate_email_error(error):
    """Handles an email that already belongs to another customer"""
    message = str(error)
    app.logger.warning(message)
    return (
        {"status": status.HTTP_409_CONFLICT, "error": "Conflict", "message": message},
        status.HTTP_409_CONFLICT,
    )


@api.errorhandler(DataValidationError)
def request_validation_error(error):
    """Handles bad data"""
    message = str(error)
    app.logger.warning(message)
    return (
        {
            "status": status.HTTP_400_BAD_REQUEST,
            "error": "Bad Request",
            "message": message,
        },
        status.HTTP_400_BAD_REQUEST,
    )


@api.errorhandler(HTTPException)
def http_error(error):
    """Keeps the JSON error shape for abort(), 404, 405 and other HTTP errors"""
    message = getattr(error, "data", {}).get("message", error.description)
    app.logger.warning(message)
    return (
        {"status": error.code, "error": error.name, "message": message},
        error.code,
    )


@api.errorhandler
def default_error_handler(error):
    """Handles unexpected errors inside resources with the same JSON shape"""
    app.logger.error(str(error))
    return (
        {
            "status": status.HTTP_500_INTERNAL_SERVER_ERROR,
            "error": "Internal Server Error",
            "message": "The server encountered an internal error",
        },
        status.HTTP_500_INTERNAL_SERVER_ERROR,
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

# Query string arguments. These only document the filters in Swagger;
# the real validation stays in customer_query_filters() below.
customer_args = reqparse.RequestParser()
customer_args.add_argument(
    "first_name",
    type=str,
    location="args",
    required=False,
    help="List Customers by first name",
)
customer_args.add_argument(
    "last_name",
    type=str,
    location="args",
    required=False,
    help="List Customers by last name",
)
customer_args.add_argument(
    "email", type=str, location="args", required=False, help="List Customers by email"
)
customer_args.add_argument(
    "state", type=str, location="args", required=False, help="List Customers by state"
)
customer_args.add_argument(
    "city",
    type=str,
    location="args",
    required=False,
    help="List Customers by city (needs state)",
)
customer_args.add_argument(
    "postal_code",
    type=str,
    location="args",
    required=False,
    help="List Customers by postal code",
)
customer_args.add_argument(
    "membership_level",
    type=str,
    location="args",
    required=False,
    help="List Customers by membership level",
)


######################################################################
#  PATH: /customers
######################################################################
@api.route("/customers")
class CustomerCollection(Resource):
    """Handles all interactions with collections of Customers"""

    # ------------------------------------------------------------------
    # LIST ALL CUSTOMERS
    # ------------------------------------------------------------------
    @api.doc("list_customers")
    @api.response(400, "A query parameter was blank or invalid", error_model)
    @api.expect(customer_args)
    @api.marshal_list_with(customer_model)
    def get(self):
        """List customers matching all supplied filters"""
        app.logger.info("Request to list customers")
        filters = customer_query_filters()
        customers = Customer.find_by_filters(filters)
        results = [customer.serialize() for customer in customers]
        app.logger.info("Returning %d customers", len(results))
        return results, status.HTTP_200_OK

    # ------------------------------------------------------------------
    # CREATE A NEW CUSTOMER
    # ------------------------------------------------------------------
    @api.doc("create_customers")
    @api.response(400, "The posted data was not valid", error_model)
    @api.response(409, "The email already belongs to another customer", error_model)
    @api.response(415, "Content-Type must be application/json", error_model)
    @api.expect(create_model)
    @api.marshal_with(customer_model, code=201)
    def post(self):
        """Create a Customer"""
        app.logger.info("Request to Create a Customer...")
        customer = Customer()
        customer.deserialize(api.payload)
        # Every new customer starts at bronze; the level can only be changed
        # by the upgrade/downgrade endpoints
        customer.membership_level = "bronze"
        customer.create()
        app.logger.info("Customer with new id [%s] created.", customer.id)
        location_url = f"{request.base_url}/{customer.id}"
        return (
            customer.serialize(),
            status.HTTP_201_CREATED,
            {"Location": location_url},
        )


######################################################################
#  PATH: /customers/{customer_id}
######################################################################
@api.route("/customers/<int:customer_id>")
@api.param("customer_id", "The Customer identifier")
class CustomerResource(Resource):
    """Handles all interactions with a single Customer"""

    # ------------------------------------------------------------------
    # RETRIEVE A CUSTOMER
    # ------------------------------------------------------------------
    @api.doc("get_customers")
    @api.response(404, "Customer not found", error_model)
    @api.marshal_with(customer_model)
    def get(self, customer_id):
        """Retrieve a single Customer"""
        app.logger.info("Request to read customer with id: %s", customer_id)
        customer = Customer.find(customer_id)
        if not customer:
            abort(
                status.HTTP_404_NOT_FOUND,
                description=f"Customer with id {customer_id} was not found",
            )
        return customer.serialize(), status.HTTP_200_OK

    # ------------------------------------------------------------------
    # UPDATE AN EXISTING CUSTOMER
    # ------------------------------------------------------------------
    @api.doc("update_customers")
    @api.response(404, "Customer not found", error_model)
    @api.response(400, "The posted data was not valid", error_model)
    @api.response(409, "The email already belongs to another customer", error_model)
    @api.response(415, "Content-Type must be application/json", error_model)
    @api.expect(create_model)
    @api.marshal_with(customer_model)
    def put(self, customer_id):
        """Update a Customer"""
        app.logger.info("Request to update customer with id: %s", customer_id)
        customer = Customer.find(customer_id)
        if not customer:
            abort(
                status.HTTP_404_NOT_FOUND,
                description=f"Customer with id '{customer_id}' was not found.",
            )
        customer.deserialize(api.payload)
        customer.update()
        app.logger.info("Customer with id %s updated successfully", customer_id)
        return customer.serialize(), status.HTTP_200_OK

    # ------------------------------------------------------------------
    # DELETE A CUSTOMER
    # ------------------------------------------------------------------
    @api.doc("delete_customers")
    @api.response(204, "Customer deleted")
    def delete(self, customer_id):
        """Delete a Customer

        This endpoint will delete a Customer based on the id specified in the path
        """
        app.logger.info("Request to Delete a customer with id [%s]", customer_id)
        customer = Customer.find(customer_id)
        if customer:
            customer.delete()
            app.logger.info("Customer with id [%s] was deleted", customer_id)
        return "", status.HTTP_204_NO_CONTENT


######################################################################
#  PATH: /customers/{customer_id}/upgrade
######################################################################
@api.route("/customers/<int:customer_id>/upgrade")
@api.param("customer_id", "The Customer identifier")
class UpgradeResource(Resource):
    """Upgrades a Customer's membership level"""

    @api.doc("upgrade_customers")
    @api.response(404, "Customer not found", error_model)
    @api.response(400, "Malformed body or invalid membership level", error_model)
    @api.response(409, "Cannot downgrade membership via upgrade action", error_model)
    @api.response(415, "Content-Type must be application/json", error_model)
    @api.expect(membership_model)
    @api.marshal_with(customer_model)
    def put(self, customer_id):
        """Upgrade a customer's membership level without allowing downgrades."""
        app.logger.info("Request to upgrade customer with id: %s", customer_id)

        customer = Customer.find(customer_id)
        if customer is None:
            abort(
                status.HTTP_404_NOT_FOUND,
                description=f"Customer with id '{customer_id}' was not found.",
            )

        target_level = membership_target_level()
        current_rank = MEMBERSHIP_LEVELS.index(customer.membership_level)
        target_rank = MEMBERSHIP_LEVELS.index(target_level)
        if target_rank < current_rank:
            abort(
                status.HTTP_409_CONFLICT,
                description="Cannot downgrade membership via upgrade action",
            )

        customer.membership_level = target_level
        customer.update()
        app.logger.info("Customer with id %s upgraded successfully", customer_id)
        return customer.serialize(), status.HTTP_200_OK


######################################################################
#  PATH: /customers/{customer_id}/downgrade
######################################################################
@api.route("/customers/<int:customer_id>/downgrade")
@api.param("customer_id", "The Customer identifier")
class DowngradeResource(Resource):
    """Downgrades a Customer's membership level"""

    @api.doc("downgrade_customers")
    @api.response(404, "Customer not found", error_model)
    @api.response(400, "Malformed body or invalid membership level", error_model)
    @api.response(409, "Cannot upgrade membership via downgrade action", error_model)
    @api.response(415, "Content-Type must be application/json", error_model)
    @api.expect(membership_model)
    @api.marshal_with(customer_model)
    def put(self, customer_id):
        """Downgrade a Customer's membership level"""
        app.logger.info("Request to downgrade customer with id: %s", customer_id)

        customer = Customer.find(customer_id)
        if not customer:
            abort(
                status.HTTP_404_NOT_FOUND,
                description=f"Customer with id '{customer_id}' was not found.",
            )

        target_level = membership_target_level()
        current_rank = MEMBERSHIP_LEVELS.index(customer.membership_level)
        target_rank = MEMBERSHIP_LEVELS.index(target_level)
        if target_rank > current_rank:
            abort(
                status.HTTP_409_CONFLICT,
                description="Cannot upgrade membership via downgrade action",
            )

        customer.membership_level = target_level
        customer.update()
        app.logger.info("Customer with id %s downgraded successfully", customer_id)
        return customer.serialize(), status.HTTP_200_OK


######################################################################
#  U T I L I T Y   F U N C T I O N S
######################################################################
def membership_target_level():
    """Return the lower-cased target_level from an upgrade/downgrade body.

    Malformed JSON gives 400 and a missing or wrong Content-Type gives 415
    (both raised by request.get_json()); anything else that is not a known
    membership level gives 400.
    """
    data = request.get_json()
    if not isinstance(data, dict):
        abort(
            status.HTTP_400_BAD_REQUEST,
            description="Request body must be a JSON object",
        )
    target_level = data.get("target_level")
    if (
        not isinstance(target_level, str)
        or target_level.lower() not in MEMBERSHIP_LEVELS
    ):
        abort(
            status.HTTP_400_BAD_REQUEST,
            description="Invalid membership level: target_level must be one of "
            + ", ".join(MEMBERSHIP_LEVELS),
        )
    return target_level.lower()


def customer_query_filters():
    """Extract and validate customer query parameters."""
    filters = {}

    for field in (
        "membership_level",
        "state",
        "city",
        "postal_code",
        "last_name",
        "first_name",
        "email",
    ):
        if field in request.args:
            value = request.args[field]
            if not value.strip():
                raise DataValidationError(f"Invalid query: {field} must not be blank")
            if "\x00" in value:
                raise DataValidationError(
                    f"Invalid query: {field} must not contain NUL characters"
                )
            filters[field] = value

    if "city" in filters and "state" not in filters:
        raise DataValidationError(
            "Invalid query: state is required when filtering by city"
        )

    if "state" in filters:
        filters["state"] = filters["state"].upper()

    validators = {
        "state": US_STATE_CODES.__contains__,
        "membership_level": MEMBERSHIP_LEVELS.__contains__,
        "postal_code": POSTAL_CODE_PATTERN.fullmatch,
        "email": EMAIL_PATTERN.fullmatch,
    }

    for field, validate in validators.items():
        if field in filters and not validate(filters[field]):
            raise DataValidationError(f"Invalid query: invalid {field}")

    return filters
