import logging
import time
from contextlib import contextmanager

from core.models import User
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import connection
from django.db.models import Q

from organizations.models import Organization

logger = logging.getLogger(__name__)


@contextmanager
def disable_clickhouse():
    """Context manager to temporarily disable ClickHouse integration."""
    original_sync = settings.CLICKHOUSE_SYNC_ACTIVE
    original_query = settings.CLICKHOUSE_QUERY_ACTIVE
    settings.CLICKHOUSE_SYNC_ACTIVE = False
    settings.CLICKHOUSE_QUERY_ACTIVE = False
    try:
        yield
    finally:
        settings.CLICKHOUSE_SYNC_ACTIVE = original_sync
        settings.CLICKHOUSE_QUERY_ACTIVE = original_query


class Command(BaseCommand):
    help = "Remove organizations based on region (keeps organizations in specified region)"

    REGIONS = {
        "A": ["US", "CA"],  # America: United States, Canada
        "E": [
            # European countries (ISO alpha-2 codes)
            "AT",  # Austria
            "BE",  # Belgium
            "BG",  # Bulgaria
            "HR",  # Croatia
            "CY",  # Cyprus
            "CZ",  # Czech Republic
            "DK",  # Denmark
            "EE",  # Estonia
            "FI",  # Finland
            "FR",  # France
            "DE",  # Germany
            "GR",  # Greece
            "HU",  # Hungary
            "IE",  # Ireland
            "IT",  # Italy
            "LV",  # Latvia
            "LT",  # Lithuania
            "LU",  # Luxembourg
            "MT",  # Malta
            "NL",  # Netherlands
            "PL",  # Poland
            "PT",  # Portugal
            "RO",  # Romania
            "SK",  # Slovakia
            "SI",  # Slovenia
            "ES",  # Spain
            "SE",  # Sweden
            "GB",  # United Kingdom
            "IS",  # Iceland
            "NO",  # Norway
            "CH",  # Switzerland
            "AL",  # Albania
            "BA",  # Bosnia and Herzegovina
            "ME",  # Montenegro
            "MK",  # North Macedonia
            "RS",  # Serbia
            "TR",  # Turkey
            # Plus Australia
            "AU",  # Australia
            "AE",  # United Arab Emirates
            "JP",  # Japan
            "KE",  # Kenya
            "BD",  # Bangladesh
            "IN",  # India
            "GH",  # Ghana
            "CL",  # Chile
            "BY",  # Belarus
            "EC",  # Ecuador
            "HK",  # Hong Kong
            "CO",  # Colombia
        ],
    }

    def add_arguments(self, parser):
        parser.add_argument(
            "region", choices=["A", "E"], help="Region to keep (A=America, E=Europe)"
        )
        parser.add_argument("--do-it", dest="doit", action="store_true")

    def handle(self, *args, **options):
        region = options["region"]
        doit = options["doit"]

        # Step 1: Verify all organizations have country assigned
        self._validate_countries_assigned()

        # Step 2: Verify all countries are in regions dictionary
        self._validate_countries_in_regions()

        # Step 3: Get organizations to delete (those NOT in the specified region)
        # Master organizations should never be deleted regardless of region
        countries_to_keep = self.REGIONS[region]
        orgs_to_delete = Organization.objects.exclude(country__in=countries_to_keep).exclude(
            internal_id__in=settings.MASTER_ORGANIZATIONS
        )
        orgs_to_keep = Organization.objects.filter(
            Q(country__in=countries_to_keep) | Q(internal_id__in=settings.MASTER_ORGANIZATIONS)
        )

        # Step 4: Preview or delete based on --do-it
        if doit:
            self._delete_organizations(orgs_to_delete, region)
        else:
            self._preview_deletion(orgs_to_delete, orgs_to_keep, region)

    def _validate_countries_assigned(self):
        """Verify that all organizations have a country assigned."""
        orgs_without_country = Organization.objects.filter(Q(country="") | Q(country__isnull=True))
        if orgs_without_country.exists():
            org_list = "\n".join(
                f"  - {org.name} (ID: {org.pk}, short_name: {org.short_name})"
                for org in orgs_without_country[:20]  # Limit to first 20 for readability
            )
            if orgs_without_country.count() > 20:
                org_list += f"\n  ... and {orgs_without_country.count() - 20} more"
            raise CommandError(
                f"Error: Found {orgs_without_country.count()} organization(s) without country "
                "assigned:\n"
                f"{org_list}\n"
                "Please assign countries to all organizations before running this command."
            )

    def _validate_countries_in_regions(self):
        """Verify that all countries found in organizations are in the regions dictionary."""
        # Get all unique countries from organizations
        all_countries = set(Organization.objects.values_list("country", flat=True).distinct())
        # Remove empty strings
        all_countries.discard("")

        # Check that no country is in more than one region
        country_to_regions = {}
        for region_code, countries_list in self.REGIONS.items():
            for country in countries_list:
                if country in country_to_regions:
                    country_to_regions[country].append(region_code)
                else:
                    country_to_regions[country] = [region_code]

        duplicate_countries = {
            country: regions for country, regions in country_to_regions.items() if len(regions) > 1
        }
        if duplicate_countries:
            dup_list = "\n".join(
                f"  - {country} in regions: {', '.join(regions)}"
                for country, regions in duplicate_countries.items()
            )
            raise CommandError(
                f"Error: Found countries in multiple regions:\n{dup_list}\n"
                "Each country must belong to exactly one region."
            )

        # Check that all countries in organizations exist in at least one region
        all_region_countries = set()
        for countries_list in self.REGIONS.values():
            all_region_countries.update(countries_list)

        missing_countries = all_countries - all_region_countries
        if missing_countries:
            missing_list = "\n".join(f"  - {country}" for country in sorted(missing_countries))
            raise CommandError(
                f"Error: Found {len(missing_countries)} country/countries in organizations "
                f"that are not in any region:\n{missing_list}\n"
                "Please add these countries to the REGIONS dictionary before running this command."
            )

    def _find_orphaned_users(self, orgs_to_delete):
        """
        Find users that will become orphaned after organization deletion.
        These are users whose organizations are all in the delete list,
        and who are not superusers or staff.
        """
        # Get IDs of organizations to delete
        org_ids_to_delete = set(orgs_to_delete.values_list("id", flat=True))

        # Find users who have organizations, but all their organizations are in the delete list
        # and they are not superuser or staff
        # Note: Users with master organizations should not be considered orphaned
        users_with_orgs = (
            User.objects.exclude(is_superuser=True)
            .exclude(is_staff=True)
            .exclude(organizations__internal_id__in=settings.MASTER_ORGANIZATIONS)
            .distinct()
        )

        orphaned_users = []
        for user in users_with_orgs:
            user_org_ids = set(user.organizations.values_list("id", flat=True))
            # If all user's organizations are in the delete list, user will be orphaned
            if user_org_ids.issubset(org_ids_to_delete):
                orphaned_users.append(user.id)

        return User.objects.filter(id__in=orphaned_users)

    def _delete_orphaned_users(self):
        """Delete users who have no organizations and are not superuser or staff."""
        # Find users with no organizations
        users_without_orgs = (
            User.objects.filter(organizations__isnull=True)
            .exclude(is_superuser=True)
            .exclude(is_staff=True)
        )

        orphaned_count = users_without_orgs.count()
        if orphaned_count == 0:
            self.stdout.write(self.style.SUCCESS("\nNo orphaned users to delete."))
            return

        self.stdout.write(
            self.style.WARNING(
                f"\nDeleting {orphaned_count} orphaned user(s) "
                "(no organizations, not superuser/staff)..."
            )
        )

        start_time = time.time()
        deleted_count = 0

        users_list = list(users_without_orgs.order_by("email", "username"))
        for idx, user in enumerate(users_list, 1):
            user_email = user.email or user.username
            user_id = user.pk
            user_start = time.time()
            user.delete()
            deleted_count += 1
            user_time = time.time() - user_start

            self.stdout.write(
                f"[{idx}/{orphaned_count}] Deleted user: {user_email} "
                f"(ID: {user_id}) - Time: {user_time:.2f}s"
            )

        elapsed = time.time() - start_time
        self.stdout.write(
            self.style.SUCCESS(
                f"\nSuccessfully deleted {deleted_count} orphaned user(s) in {elapsed:.1f}s."
            )
        )

    def _format_org_with_country(self, org, base_color_code=""):
        """Format organization string with country highlighted in light blue."""
        # ANSI color codes
        LIGHT_BLUE = "\033[94m"
        RESET = "\033[0m"
        country_colored = f"{LIGHT_BLUE}{org.country}{RESET}"
        return (
            f"{base_color_code}  - {org.name} (short_name: {org.short_name}) "
            f"- {country_colored}{RESET if base_color_code else ''}"
        )

    def _preview_deletion(self, orgs_to_delete, orgs_to_keep, region):
        """Show preview of what will be deleted without actually deleting."""
        delete_count = orgs_to_delete.count()
        keep_count = orgs_to_keep.count()

        self.stdout.write(
            self.style.WARNING(
                f"\nPreview mode: No organizations will be deleted.\n"
                f"Region to keep: {region} ({'America' if region == 'A' else 'Europe'})\n"
            )
        )

        # Count master organizations separately
        master_orgs = Organization.objects.filter(internal_id__in=settings.MASTER_ORGANIZATIONS)
        master_count = master_orgs.count()

        self.stdout.write(self.style.SUCCESS(f"Organizations to KEEP: {keep_count}"))
        if master_count > 0:
            self.stdout.write(
                self.style.SUCCESS(
                    f"  (including {master_count} master organization(s) "
                    "that will never be deleted)"
                )
            )
        self.stdout.write(self.style.ERROR(f"Organizations to DELETE: {delete_count}"))

        # List organizations to keep (light grey)
        if keep_count > 0:
            LIGHT_GREY = "\033[90m"
            RESET = "\033[0m"
            self.stdout.write(f"\n{LIGHT_GREY}Organizations that will be kept:{RESET}")
            for org in orgs_to_keep.order_by("name")[:50]:  # Show first 50
                self.stdout.write(self._format_org_with_country(org, LIGHT_GREY))
            if keep_count > 50:
                self.stdout.write(
                    f"{LIGHT_GREY}  ... and {keep_count - 50} more organizations{RESET}"
                )

        # List organizations to delete
        if delete_count > 0:
            self.stdout.write("\nOrganizations that will be deleted:")
            for org in orgs_to_delete.order_by("name"):
                self.stdout.write(self._format_org_with_country(org))

        # Find and report orphaned users (users whose organizations are all being deleted)
        orphaned_users = self._find_orphaned_users(orgs_to_delete)
        orphaned_count = orphaned_users.count()
        if orphaned_count > 0:
            self.stdout.write(
                self.style.WARNING(
                    f"\nUsers that will become orphaned and be deleted: {orphaned_count}"
                )
            )
            for user in orphaned_users.order_by("email", "username"):
                orgs = user.organizations.all()
                org_names = ", ".join(org.name for org in orgs)
                self.stdout.write(
                    f"   {user.is_active}- {user.email or user.username} (ID: {user.pk}) - "
                    f"Organizations: {org_names}"
                )
        else:
            self.stdout.write(self.style.SUCCESS("\nNo users will become orphaned."))

        self.stdout.write(
            self.style.WARNING("\nUse --do-it flag to actually perform the deletion.")
        )

    def _delete_organizations(self, orgs_to_delete, region):
        """Actually delete the organizations with ClickHouse disabled."""
        # Convert to list to avoid query issues during iteration
        orgs_list = list(orgs_to_delete.order_by("name"))
        delete_count = len(orgs_list)

        if delete_count == 0:
            self.stdout.write(
                self.style.SUCCESS(
                    f"No organizations to delete. All organizations are in region {region}."
                )
            )
            return

        self.stdout.write(
            self.style.WARNING(
                f"\nDeleting {delete_count} organization(s) not in region {region} "
                f"({'America' if region == 'A' else 'Europe'})..."
            )
        )

        # Disable ClickHouse during deletion
        with disable_clickhouse():
            logger.info(
                "ClickHouse integration disabled. Starting deletion of %d organizations.",
                delete_count,
            )

            start_total = time.time()
            total_deleted = 0
            all_stats = {}
            times = []

            for idx, org in enumerate(orgs_list, 1):
                logger.info("Deleting organization: %s [%d/%d]", org, idx, delete_count)
                org_start = time.time()

                # Delete the organization
                count, stats = org.delete()
                total_deleted += count

                # Update aggregated stats
                for model_name, deleted_count in stats.items():
                    all_stats[model_name] = all_stats.get(model_name, 0) + deleted_count

                # Calculate timing
                org_time = time.time() - org_start
                times.append(org_time)
                elapsed_total = time.time() - start_total
                avg_time = sum(times) / len(times)
                remaining = delete_count - idx
                estimated_remaining = avg_time * remaining

                # Format time strings
                org_time_str = f"{org_time:.2f}s"
                elapsed_str = f"{elapsed_total:.1f}s"
                estimated_str = f"{estimated_remaining:.1f}s"

                # Print progress
                self.stdout.write(
                    f"[{idx}/{delete_count}] Deleted: {org.name} "
                    f"(country: {org.country}) - Time: {org_time_str} | "
                    f"Elapsed: {elapsed_str} | Est. remaining: {estimated_str}"
                )

            logger.info("Deletion completed. Stats: %s", all_stats)

        self.stdout.write(
            self.style.SUCCESS(
                f"\nSuccessfully deleted {total_deleted} object(s) from "
                f"{delete_count} organization(s)."
            )
        )
        self.stdout.write("Deletion statistics:")
        for model_name, deleted_count in sorted(all_stats.items()):
            self.stdout.write(f"  - {model_name}: {deleted_count}")

        # Delete orphaned users (users with no organizations, not superuser/staff)
        self._delete_orphaned_users()

        # run VACUUM ANALYZE on the database
        self.stdout.write("Running VACUUM ANALYZE on the database...")
        with connection.cursor() as cursor:
            cursor.execute("VACUUM ANALYZE;")
        self.stdout.write(self.style.SUCCESS("VACUUM ANALYZE completed"))
