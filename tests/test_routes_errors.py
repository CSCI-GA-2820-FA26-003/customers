"""Tests that bad requests get a clear 4xx JSON error instead of a 500"""

# The database set-up is the same as in the other route test modules
# pylint: disable=duplicate-code

import os
import logging
from unittest import TestCase
from wsgi import app
from service.common import status
from service.models import db, Customer
from .factories import CustomerFactory

DATABASE_URI = os.getenv(
    "DATABASE_URI", "postgresql+psycopg://postgres:postgres@localhost:5432/testdb"
)
BASE_URL = "/api/customers"
TOO_BIG_ID = 2**31  # one past the largest PostgreSQL INTEGER


class TestBadRequests(TestCase):
    """Bad input must never cause a 500 Internal Server Error"""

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
        self.customer = CustomerFactory()
        self.customer.create()

    def tearDown(self):
        """This runs after each test"""
        db.session.remove()

    ######################################################################
    #  H E L P E R S
    ######################################################################

    def assert_json_error(self, response, code, message=None):
        """The response has the given 4xx code and the JSON error shape"""
        self.assertEqual(response.status_code, code)
        body = response.get_json()
        self.assertEqual(body["status"], code)
        self.assertIn("error", body)
        if message:
            self.assertIn(message, body["message"])

    def body_endpoints(self):
        """Every PUT/POST endpoint that reads a JSON body"""
        item_url = f"{BASE_URL}/{self.customer.id}"
        return (
            ("post", BASE_URL),
            ("put", item_url),
            ("put", f"{item_url}/upgrade"),
            ("put", f"{item_url}/downgrade"),
        )

    ######################################################################
    #  M A L F O R M E D   J S O N   A N D   C O N T E N T   T Y P E
    ######################################################################

    def test_malformed_json(self):
        """It should return 400 for malformed JSON on every endpoint"""
        for method, url in self.body_endpoints():
            for body in ("{bad", ""):
                with self.subTest(method=method, url=url, body=body):
                    response = getattr(self.client, method)(
                        url, data=body, content_type="application/json"
                    )
                    self.assert_json_error(
                        response,
                        status.HTTP_400_BAD_REQUEST,
                        "Malformed JSON in request body",
                    )

    def test_missing_or_wrong_content_type(self):
        """It should return 415 for a missing or wrong content type"""
        for method, url in self.body_endpoints():
            for content_type in (None, "text/plain"):
                with self.subTest(method=method, url=url, content_type=content_type):
                    response = getattr(self.client, method)(
                        url, data='{"target_level": "gold"}', content_type=content_type
                    )
                    self.assert_json_error(
                        response,
                        status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
                        "application/json",
                    )

    def test_body_not_an_object(self):
        """It should return 400 when the JSON body is not an object"""
        for method, url in self.body_endpoints():
            for body in ("[1, 2]", '"text"', "5", "null"):
                with self.subTest(method=method, url=url, body=body):
                    response = getattr(self.client, method)(
                        url, data=body, content_type="application/json"
                    )
                    self.assert_json_error(
                        response,
                        status.HTTP_400_BAD_REQUEST,
                        "body must be a JSON object",
                    )

    ######################################################################
    #  I N V A L I D   F I E L D   V A L U E S
    ######################################################################

    def test_field_too_long(self):
        """It should return 400 for values longer than the database allows"""
        item_url = f"{BASE_URL}/{self.customer.id}"
        for field, limit in (
            ("first_name", 63),
            ("last_name", 63),
            ("street", 255),
            ("city", 63),
        ):
            for method, url in (("post", BASE_URL), ("put", item_url)):
                with self.subTest(field=field, method=method):
                    data = CustomerFactory().serialize()
                    data[field] = "x" * (limit + 1)
                    response = getattr(self.client, method)(url, json=data)
                    self.assert_json_error(
                        response,
                        status.HTTP_400_BAD_REQUEST,
                        f"{field} must be at most {limit} characters",
                    )

    def test_email_too_long(self):
        """It should return 400 for an email longer than 255 characters"""
        data = CustomerFactory().serialize()
        data["email"] = "a" * 250 + "@example.com"
        response = self.client.post(BASE_URL, json=data)
        self.assert_json_error(
            response,
            status.HTTP_400_BAD_REQUEST,
            "email must be at most 255 characters",
        )

    def test_field_with_nul_character(self):
        """It should return 400 for a NUL character in a field"""
        item_url = f"{BASE_URL}/{self.customer.id}"
        for method, url in (("post", BASE_URL), ("put", item_url)):
            with self.subTest(method=method):
                data = CustomerFactory().serialize()
                data["first_name"] = "Ann\x00e"
                response = getattr(self.client, method)(url, json=data)
                self.assert_json_error(
                    response,
                    status.HTTP_400_BAD_REQUEST,
                    "first_name must not contain NUL characters",
                )

    def test_invalid_target_level(self):
        """It should return 400 for a missing or invalid target_level"""
        item_url = f"{BASE_URL}/{self.customer.id}"
        for action in ("upgrade", "downgrade"):
            for body in ({}, {"target_level": 5}, {"target_level": "go\x00ld"}):
                with self.subTest(action=action, body=body):
                    response = self.client.put(f"{item_url}/{action}", json=body)
                    self.assert_json_error(
                        response,
                        status.HTTP_400_BAD_REQUEST,
                        "target_level must be one of bronze, silver, gold",
                    )

    def test_query_with_nul_character(self):
        """It should return 400 for a NUL character in a query parameter"""
        for field, value in (
            ("first_name", "Ann\x00e"),
            ("last_name", "\x00"),
            ("email", "a\x00@example.com"),
        ):
            with self.subTest(field=field):
                response = self.client.get(BASE_URL, query_string={field: value})
                self.assert_json_error(
                    response,
                    status.HTTP_400_BAD_REQUEST,
                    f"{field} must not contain NUL characters",
                )

    def test_query_city_with_nul_character(self):
        """It should return 400 for a NUL character in the city filter"""
        response = self.client.get(
            BASE_URL, query_string={"city": "New\x00York", "state": "NY"}
        )
        self.assert_json_error(
            response,
            status.HTTP_400_BAD_REQUEST,
            "city must not contain NUL characters",
        )

    ######################################################################
    #  O U T - O F - R A N G E   I D S
    ######################################################################

    def test_id_out_of_range(self):
        """It should return 404 for an id too large for the database"""
        data = CustomerFactory().serialize()
        for customer_id in (TOO_BIG_ID, 10**20):
            for method, path, body in (
                ("get", "", None),
                ("put", "", data),
                ("put", "/upgrade", {"target_level": "gold"}),
                ("put", "/downgrade", {"target_level": "bronze"}),
            ):
                with self.subTest(customer_id=customer_id, method=method, path=path):
                    response = getattr(self.client, method)(
                        f"{BASE_URL}/{customer_id}{path}", json=body
                    )
                    self.assert_json_error(
                        response,
                        status.HTTP_404_NOT_FOUND,
                        "was not found",
                    )

    def test_delete_id_out_of_range(self):
        """It should return 204 when deleting an id too large for the database"""
        response = self.client.delete(f"{BASE_URL}/{TOO_BIG_ID}")
        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)
