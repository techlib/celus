from django.conf import settings
from django.contrib.sites.models import Site
from django.core.management.base import BaseCommand

from core.logic.util import this_celus_domain


class Command(BaseCommand):
    help = (
        "Check if the Site object's hostname matches the expected domain from settings. "
        "Use --fix-it to update the database record if it doesn't match."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--fix-it",
            dest="fix_it",
            action="store_true",
            help="Update the Site record if it doesn't match the expected domain",
        )

    def handle(self, *args, **options):
        site = Site.objects.get(pk=settings.SITE_ID)
        expected_domain = this_celus_domain()

        if site.name == expected_domain and site.domain == expected_domain:
            self.stdout.write(
                self.style.SUCCESS(
                    f"✓ Site hostname is correct: name='{site.name}', domain='{site.domain}'"
                )
            )
            return

        # Hostname doesn't match
        self.stdout.write(
            self.style.WARNING(
                f"✗ Site hostname mismatch detected:\n"
                f"  Expected domain: {expected_domain}\n"
                f"  Current name:    {site.name}\n"
                f"  Current domain:  {site.domain}"
            )
        )

        if not options["fix_it"]:
            self.stdout.write(self.style.WARNING("\nUse --fix-it to update the Site record."))
        else:
            site.name = expected_domain
            site.domain = expected_domain
            site.save()
            self.stdout.write(
                self.style.SUCCESS(
                    f"\n✓ Updated Site record: name='{site.name}', domain='{site.domain}'"
                )
            )
