import logging
from datetime import datetime

from django.core.management.base import BaseCommand
from logs.models import LastAction

from publications.logic.title_management import synchronize_issn_ls

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Command that updates the ISSN-Ls for Titles according to a given date / last update."

    def add_arguments(self, parser):
        parser.add_argument(
            "--date",
            dest="date",
            help="Date in YYYY-MM-DD format to filter titles by their creation date",
        )  # Optional date to filter Titles and Issn-Ls

    def get_last_issn_l_sync(self):
        try:
            last_sync = LastAction.objects.get(action="issn_l_sync")
            return last_sync.last_updated
        except LastAction.DoesNotExist:
            # No sync has been performed yet
            return None

    def handle(self, *args, **options):
        date_input = options["date"]
        if date_input:
            try:
                filter_date = datetime.strptime(date_input, "%Y-%m-%d").date()
            except ValueError:
                logger.error("Invalid date format. Use YYYY-MM-DD.")
                return
        else:
            last_sync_date = self.get_last_issn_l_sync()
            if last_sync_date:
                filter_date = last_sync_date
                logger.info(f"Using last sync timestamp: {filter_date}")
            else:
                filter_date = None
                logger.info("No previous sync found, using None.")

        synchronize_issn_ls(filter_date)
