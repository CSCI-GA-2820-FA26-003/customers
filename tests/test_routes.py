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
TestYourResourceModel API Service Test Suite
"""

# pylint: disable=duplicate-code
import os
import logging
from unittest import TestCase
from wsgi import app
from service.common import status
from service.models import db, Customer

DATABASE_URI = os.getenv(
    "DATABASE_URI", "postgresql+psycopg://postgres:postgres@localhost:5432/testdb"
)
BASE_URL = "/api/customers"


######################################################################
#  T E S T   C A S E S
######################################################################
# pylint: disable=too-many-public-methods
class TestCustomerService(TestCase):
    """REST API Server Tests"""

    @classmethod
    def setUpClass(cls):
        """Run once before all tests"""
        app.config["TESTING"] = True
        app.config["DEBUG"] = False
        # Set up the test database
        app.config["SQLALCHEMY_DATABASE_URI"] = DATABASE_URI
        app.logger.setLevel(logging.CRITICAL)
        app.app_context().push()
        # Rebuild the schema so model changes apply without a migration
        db.drop_all()
        db.create_all()

    @classmethod
    def tearDownClass(cls):
        """Run once after all tests"""
        db.session.close()

    def setUp(self):
        """Runs before each test"""
        self.client = app.test_client()
        db.session.query(Customer).delete()  # clean up the last tests
        db.session.commit()

    def tearDown(self):
        """This runs after each test"""
        db.session.remove()

    ######################################################################
    #  P L A C E   T E S T   C A S E S   H E R E
    ######################################################################

    def test_index(self):
        """It should serve admin page"""
        resp = self.client.get("/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertIn("text/html", resp.content_type)
        self.assertIn(b"Customer Admin Portal", resp.data)

    def test_index_method_not_allowed(self):
        """It should return a 405 when the root URL is called with a method that is not allowed"""
        resp = self.client.post("/")
        self.assertEqual(resp.status_code, status.HTTP_405_METHOD_NOT_ALLOWED)
        self.assertTrue(resp.is_json)
        self.assertIn(b"Method Not Allowed", resp.data)

    def test_health(self):
        """It should return the health status"""
        resp = self.client.get("/health")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.get_json(), {"status": "OK"})

    ######################################################################
    #  S W A G G E R   D O C U M E N T A T I O N
    ######################################################################

    def test_apidocs(self):
        """It should serve the Swagger UI at /apidocs/"""
        resp = self.client.get("/apidocs/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertIn("text/html", resp.content_type)
        self.assertIn(b"swagger", resp.data.lower())

    def test_apidocs_redirect(self):
        """It should redirect /apidocs to /apidocs/"""
        resp = self.client.get("/apidocs")
        self.assertEqual(resp.status_code, 308)  # Permanent Redirect
        self.assertTrue(resp.headers["Location"].endswith("/apidocs/"))

    def test_swagger_models(self):
        """It should document the request, response and error models"""
        spec = self.client.get("/api/swagger.json").get_json()
        definitions = spec["definitions"]
        for name in ("Customer", "CustomerModel", "MembershipChange", "Error"):
            self.assertIn(name, definitions)
        self.assertEqual(
            set(definitions["Error"]["properties"]), {"status", "error", "message"}
        )
        # CustomerModel extends Customer, so its own fields sit in allOf
        response_model = definitions["CustomerModel"]["allOf"]
        self.assertIn({"$ref": "#/definitions/Customer"}, response_model)
        extra_fields = response_model[1]["properties"]
        self.assertIn("id", extra_fields)
        self.assertIn("membership_level", extra_fields)

    def test_swagger_status_codes(self):
        """It should document every operation, its status codes and error model"""
        paths = self.client.get("/api/swagger.json").get_json()["paths"]
        expected = {
            ("/customers", "get"): {"200", "400"},
            ("/customers", "post"): {"201", "400", "409", "415"},
            ("/customers/{customer_id}", "get"): {"200", "404"},
            ("/customers/{customer_id}", "put"): {"200", "400", "404", "409", "415"},
            ("/customers/{customer_id}", "delete"): {"204"},
            ("/customers/{customer_id}/upgrade", "put"): {
                "200",
                "400",
                "404",
                "409",
                "415",
            },
            ("/customers/{customer_id}/downgrade", "put"): {
                "200",
                "400",
                "404",
                "409",
                "415",
            },
        }
        error_schema = {"$ref": "#/definitions/Error"}
        for (path, method), codes in expected.items():
            with self.subTest(path=path, method=method):
                responses = paths[path][method]["responses"]
                self.assertEqual(set(responses), codes)
                for code, response in responses.items():
                    if int(code) >= 400:
                        with self.subTest(code=code):
                            self.assertEqual(response.get("schema"), error_schema)
