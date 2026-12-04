"""
Models for Customer

All of the models are stored in this module
"""

import logging
import re
from flask_sqlalchemy import SQLAlchemy

logger = logging.getLogger("flask.app")

# Create the SQLAlchemy object to be initialized later in init_db()
db = SQLAlchemy()

US_STATE_CODES = frozenset(
    {
        "AL", "AK", "AZ", "AR", "CA", "CO", "CT", "DE", "FL", "GA",
        "HI", "ID", "IL", "IN", "IA", "KS", "KY", "LA", "ME", "MD",
        "MA", "MI", "MN", "MS", "MO", "MT", "NE", "NV", "NH", "NJ",
        "NM", "NY", "NC", "ND", "OH", "OK", "OR", "PA", "RI", "SC",
        "SD", "TN", "TX", "UT", "VT", "VA", "WA", "WV", "WI", "WY",
        "DC", "AS", "GU", "MP", "PR", "VI", "FM", "MH", "PW",
    }
)  # fmt: skip

# US ZIP code: 12345 or 12345-6789
POSTAL_CODE_PATTERN = re.compile(r"[0-9]{5}(-[0-9]{4})?")

# Basic email shape: local@domain.tld with no whitespace and exactly one "@"
EMAIL_PATTERN = re.compile(r"[^@\s]+@[^@\s.]+(\.[^@\s.]+)+")

MEMBERSHIP_LEVELS = ("bronze", "silver", "gold")

# Customer ids are PostgreSQL INTEGER columns: larger ids can never exist
MAX_CUSTOMER_ID = 2**31 - 1


class DataValidationError(Exception):
    """Used for an data validation errors when deserializing"""


class DuplicateEmailError(DataValidationError):
    """Used when an email already belongs to another customer"""


# Name Postgres gives the UNIQUE constraint on customers.email


def _is_duplicate_email(error):
    """Return True if a database error is a violation of the unique email constraint"""
    diag = getattr(getattr(error, "orig", None), "diag", None)
    return getattr(diag, "constraint_name", None) == "customers_email_key"


class Customer(db.Model):  # pylint: disable=too-many-instance-attributes
    """
    Class that represents a customer
    """

    ##################################################
    # Table Schema
    ##################################################

    __tablename__ = "customers"
    __table_args__ = (
        db.CheckConstraint(r"first_name ~ '\S'", name="customers_first_name_not_blank"),
        db.CheckConstraint(r"last_name ~ '\S'", name="customers_last_name_not_blank"),
        db.CheckConstraint(r"email ~ '\S'", name="customers_email_not_blank"),
        db.CheckConstraint(r"street ~ '\S'", name="customers_street_not_blank"),
        db.CheckConstraint(r"city ~ '\S'", name="customers_city_not_blank"),
        db.CheckConstraint(r"state ~ '\S'", name="customers_state_not_blank"),
        db.CheckConstraint(
            r"postal_code ~ '\S'", name="customers_postal_code_not_blank"
        ),
        db.CheckConstraint(
            "membership_level IN ('bronze', 'silver', 'gold')",
            name="customers_membership_level_valid",
        ),
    )
    id = db.Column(db.Integer, primary_key=True)
    first_name = db.Column(db.String(63), nullable=False)
    last_name = db.Column(db.String(63), nullable=False)
    email = db.Column(db.String(255), nullable=False, unique=True)
    street = db.Column(db.String(255), nullable=False)
    city = db.Column(db.String(63), nullable=False)
    state = db.Column(db.String(2), nullable=False)
    postal_code = db.Column(db.String(10), nullable=False)
    membership_level = db.Column(db.String(15), nullable=False, server_default="bronze")

    def __repr__(self):
        return f"<Customer first_name={self.first_name} last_name={self.last_name} id=[{self.id}]>"

    def create(self):
        """
        Creates a Customer to the database
        """
        try:
            logger.info(
                "Creating %s %s with e-mail: %s",
                self.first_name,
                self.last_name,
                self.email,
            )
            self.id = None  # pylint: disable=invalid-name
            db.session.add(self)
            db.session.commit()
        except Exception as e:
            db.session.rollback()
            logger.error("Error creating record: %s", self)
            if _is_duplicate_email(e):
                raise DuplicateEmailError(
                    f"Customer with email '{self.email}' already exists."
                ) from e
            raise DataValidationError(e) from e

    def update(self):
        """
        Updates a Customer to the database
        """
        with db.session.no_autoflush:
            email = self.email
        try:
            logger.info("Saving %s %s", self.first_name, self.last_name)
            db.session.commit()
        except Exception as e:
            db.session.rollback()
            logger.error("Error updating record: %s", self)
            if _is_duplicate_email(e):
                raise DuplicateEmailError(
                    f"Customer with email '{email}' already exists."
                ) from e
            raise DataValidationError(e) from e

    def delete(self):
        """Removes a Customer from the data store"""
        try:
            logger.info("Deleting %s %s", self.first_name, self.last_name)
            db.session.delete(self)
            db.session.commit()
        except Exception as e:
            db.session.rollback()
            logger.error("Error deleting record: %s", self)
            raise DataValidationError(e) from e

    def serialize(self):
        """Serializes a Customer into a dictionary"""
        return {
            "id": self.id,
            "first_name": self.first_name,
            "last_name": self.last_name,
            "email": self.email,
            "street": self.street,
            "city": self.city,
            "state": self.state,
            "postal_code": self.postal_code,
            "membership_level": self.membership_level,
        }

    def deserialize(self, data):
        """
        Deserializes a Customer from a dictionary

        Args:
            data (dict): A dictionary containing the resource data
        """
        if not isinstance(data, dict):
            raise DataValidationError(
                "Invalid Customer: request body must be a JSON object"
            )
        try:
            first_name = data["first_name"]
            last_name = data["last_name"]
            email = data["email"]
            street = data["street"]
            city = data["city"]
            state = data["state"]
            postal_code = data["postal_code"]
            membership_level = data.get(
                "membership_level", self.membership_level or "bronze"
            )
        # This error will be raised when accessing method that doesn't exist on that object.
        # except AttributeError as error:
        #     raise DataValidationError("Invalid attribute: " + error.args[0]) from error
        except KeyError as error:
            raise DataValidationError(
                "Invalid Customer: missing " + error.args[0]
            ) from error

        # Validate everything before assigning so a failed update leaves the record untouched
        for field, value in (
            ("first_name", first_name),
            ("last_name", last_name),
            ("email", email),
            ("street", street),
            ("city", city),
            ("state", state),
            ("postal_code", postal_code),
            ("membership_level", membership_level),
        ):
            check_text_field(field, value)
        if not EMAIL_PATTERN.fullmatch(email):
            raise DataValidationError(f"Invalid Customer: invalid email {email}")
        state = state.upper()
        if state not in US_STATE_CODES:
            raise DataValidationError(f"Invalid Customer: invalid state code {state}")
        if not POSTAL_CODE_PATTERN.fullmatch(postal_code):
            raise DataValidationError(
                f"Invalid Customer: invalid postal_code {postal_code}"
            )
        if membership_level not in MEMBERSHIP_LEVELS:
            raise DataValidationError(
                f"Invalid Customer: invalid membership_level {membership_level}"
            )

        self.first_name = first_name
        self.last_name = last_name
        self.email = email
        self.street = street
        self.city = city
        self.state = state
        self.postal_code = postal_code
        self.membership_level = membership_level
        return self

    ##################################################
    # CLASS METHODS
    ##################################################

    @classmethod
    def all(cls):
        """Returns all of the Customer in the database"""
        logger.info("Processing all Customers")
        return cls.query.all()

    @classmethod
    def find(cls, by_id):
        """Finds a Customer by it's ID"""
        logger.info("Processing lookup for id %s ...", by_id)
        if not 0 < by_id <= MAX_CUSTOMER_ID:
            return None  # ids outside the column's range can never match
        return cls.query.session.get(cls, by_id)

    @classmethod
    def find_by_last_name(cls, last_name):
        """Returns all Customers with the given last name

        Args:
            last_name (string): the last name of the Customers you want to match
        """
        logger.info("Processing last name query for %s ...", last_name)
        return cls.query.filter(cls.last_name == last_name)

    @classmethod
    def find_by_full_name(cls, first_name, last_name):
        """Returns all Customers with the given first and last name

        Args:
            first_name (string): the first name of the Customers you want to match
            last_name (string): the last name of the Customers you want to match
        """
        logger.info("Processing full name query for %s %s ...", first_name, last_name)
        return cls.query.filter(
            cls.first_name == first_name, cls.last_name == last_name
        )

    @classmethod
    def find_by_filters(cls, filters):
        """Return customers matching all supplied filters."""
        logger.info("Processing customer query with filters: %s", filters)
        return cls.query.filter_by(**filters).all()


# Maximum lengths of the free-text fields, taken from their column definitions.
# state, postal_code and membership_level are checked by format instead.
FREE_TEXT_LIMITS = {
    field: Customer.__table__.columns[field].type.length
    for field in ("first_name", "last_name", "email", "street", "city")
}


def check_text_field(field, value):
    """Raise DataValidationError unless value can be stored in field"""
    if not isinstance(value, str) or not value.strip():
        raise DataValidationError(
            f"Invalid Customer: {field} must be a non-blank string"
        )
    if "\x00" in value:
        raise DataValidationError(
            f"Invalid Customer: {field} must not contain NUL characters"
        )
    max_length = FREE_TEXT_LIMITS.get(field)
    if max_length and len(value) > max_length:
        raise DataValidationError(
            f"Invalid Customer: {field} must be at most {max_length} characters"
        )
