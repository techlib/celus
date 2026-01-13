import logging

from django.core.management.base import BaseCommand
from django.db.transaction import atomic

from sushi.models import SushiFetchAttempt

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Remove fetch attempts that are associated neither with any import batch nor with any "
    "credentials. Such attempts are artifacts from removed organizations or platforms. They cannot "
    "be traced to the original organization or platform anyway, so they are safe to delete."

    def add_arguments(self, parser):
        parser.add_argument("--do-it", dest="doit", action="store_true")

    @atomic
    def handle(self, *args, **options):
        qs = SushiFetchAttempt.objects.filter(import_batch__isnull=True, credentials__isnull=True)
        total = qs.count()

        if options["doit"]:
            total_deleted, _ = qs.delete()
            logger.info(
                "Out: Removed %d fetch attempts, in total %d objects were removed",
                total,
                total_deleted,
            )
        else:
            logger.info("Out: Would remove %d fetch attempts. Use --do-it to really do it.", total)
