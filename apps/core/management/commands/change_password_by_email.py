import logging
import re

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db.transaction import atomic

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = (
        "Change a user's password by email. The supplied password must already be a Django "
        "password hash (e.g. pbkdf2_sha256$...) and will be stored directly in User.password."
    )

    def add_arguments(self, parser):
        parser.add_argument("--do-it", dest="doit", action="store_true")
        parser.add_argument("email", type=str, help="User email address to look up")
        parser.add_argument(
            "password_hash", type=str, help="Django password hash to store (e.g. pbkdf2_sha256$...)"
        )

    @atomic
    def handle(self, *args, **options):
        email = (options["email"] or "").strip()
        password_hash = (options["password_hash"] or "").strip()
        if not email:
            raise CommandError("email must be non-empty")
        if not password_hash:
            raise CommandError("password_hash must be non-empty")
        # check if the password hash is a valid Django password hash
        # because it contains $ characters, naive use from the shell may result in
        # variable expansion and mess up the password hash. We don't want to store garbage.
        pwd_regex = r"^[^$]+\$\d+\$[\+A-Za-z0-9]+\=*\$[\+A-Za-z0-9]+\=*$"
        if not re.match(pwd_regex, password_hash):
            raise CommandError(
                f"password_hash {password_hash!r} is not a valid Django password hash - "
                "it must contain four parts separated by $, where the second part is a number of "
                "iterations and the third part is the base64-encoded salt and the fourth part is "
                "the base64-encoded hash."
            )

        User = get_user_model()
        matches = list(User.objects.filter(email__iexact=email))
        if not matches:
            logger.warning("No user found with email=%r", email)
            return

        if len(matches) > 1:
            logger.warning(
                "Multiple users found with email=%r; using the one with lowest pk", email
            )

        user = min(matches, key=lambda u: u.pk)
        logger.info("Found user: user_id=%s email=%r", user.pk, user.email)

        if user.password == password_hash:
            logger.info(
                "Password unchanged for user_id=%s email=%r (stored hash matches)",
                user.pk,
                user.email,
            )
            return

        user.password = password_hash
        user.save(update_fields=["password"])
        logger.info("Password updated for user_id=%s email=%r", user.pk, user.email)

        if not options["doit"]:
            raise ValueError("Dry run. Use --do-it to apply changes.")
