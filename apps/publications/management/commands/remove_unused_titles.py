from datetime import timedelta
from itertools import islice
from time import monotonic

from django.core.management.base import BaseCommand
from django.db import connection, models
from django.db.models import Exists, OuterRef
from logs.models import AccessLog

from publications.models import Title


class Command(BaseCommand):
    help = (
        "Go over all titles and remove those for which there are no access logs. Useful when "
        "using an older database template for a new installation."
    )

    batch_size = 2_000

    def add_arguments(self, parser):
        parser.add_argument("--do-it", dest="do_it", action="store_true")
        parser.add_argument("--fast-mode", dest="fast_mode", action="store_true")

    def _find_constraint_name(self):
        """Find the foreign key constraint name for logs_accesslog.target_id"""
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT conname
                FROM pg_constraint
                WHERE conrelid = 'logs_accesslog'::regclass
                  AND contype = 'f'
                  AND conname LIKE 'logs_accesslog_target_id%'
                LIMIT 1
                """
            )
            result = cursor.fetchone()
            if result:
                return result[0]
            return None

    def _drop_constraint(self, constraint_name):
        """Drop the foreign key constraint"""
        with connection.cursor() as cursor:
            cursor.execute(
                f'ALTER TABLE logs_accesslog DROP CONSTRAINT IF EXISTS "{constraint_name}"'
            )

    def _recreate_constraint(self, constraint_name):
        """Recreate the foreign key constraint"""
        with connection.cursor() as cursor:
            cursor.execute(
                f"""
                ALTER TABLE logs_accesslog
                ADD CONSTRAINT "{constraint_name}"
                FOREIGN KEY (target_id)
                REFERENCES publications_title(id)
                DEFERRABLE INITIALLY DEFERRED
                """
            )

    def handle(self, *args, **options):
        pretend = not options["do_it"]
        related_als = AccessLog.objects.filter(target_id=OuterRef("pk"))
        qs = Title.objects.exclude(Exists(related_als))
        if pretend:
            total = Title.objects.count()
            self.stdout.write(f"There are {qs.count()} titles to remove from {total}.")
            self.stderr.write("Just counting, use --do-it to really perform delete\n")
            if not options["fast_mode"] and total > self.batch_size:
                self.stderr.write(
                    "\nWith this amount of titles, using --fast-mode to speed up the process is "
                    "recommended. But to be safe, you should stop celery and uwsgi during this "
                    "process as it will drop some db constrains."
                )
        else:
            if options["fast_mode"]:
                # Find and drop the foreign key constraint to speed up deletion
                # PostgreSQL checks foreign key constraints during deletion, which is very slow
                # when deleting many titles. By temporarily dropping the constraint, we can
                # significantly speed up the process (like 100x or more).
                constraint_name = self._find_constraint_name()
                if not constraint_name:
                    self.stderr.write(
                        self.style.ERROR(
                            "Could not find constraint 'logs_accesslog_target_id*'. "
                            "Aborting to prevent data corruption."
                        )
                    )
                    return

                self.stdout.write(f"Found constraint: {constraint_name}")
                self.stdout.write("Dropping constraint temporarily...")
                self._drop_constraint(constraint_name)
                self.stdout.write(self.style.SUCCESS("Constraint dropped"))

            # change the on_delete behavior from CASCADE to DO_NOTHING between Title and AccessLog
            # because we already know these titles are not used anymore
            # This is a hack, but it speeds up the deletion by a factor of 2x, which is still
            # significant considering it can take hours to delete large numbers of titles
            # from a big database
            AccessLog._meta.get_field("target").remote_field.on_delete = models.DO_NOTHING

            try:
                # because deleting many thousands of objects at once takes a lot of memory
                # by the postgres process (not sure why, probably it is about checking all the
                # foreign key constraints), we delete in batches.
                # The batch size was determined by trial and error to give reasonable speed while
                # maintaining a reasonable memory footprint - about 500 MB in tests.
                title_ids = list(qs.values_list("pk", flat=True))
                self.stdout.write(f"Deleting {len(title_ids):_d} titles")
                if not options["fast_mode"] and len(title_ids) > self.batch_size:
                    self.stderr.write(
                        "With this amount of titles, using --fast-mode to speed up the process is "
                        "recommended. But to be safe, you should stop celery and uwsgi during this "
                        "process as it will drop some db constrains."
                    )
                total = len(title_ids)
                i = 0
                start_time = monotonic()
                iterator = iter(title_ids)
                while batch := list(islice(iterator, self.batch_size)):
                    _deletes, stats = Title.objects.filter(pk__in=batch).delete()
                    i += stats["publications.Title"]
                    if i:
                        eta = timedelta(seconds=(monotonic() - start_time) / i * (total - i))
                        self.stderr.write(
                            f"Deleting {i} of {total} ({i / total * 100:.1f}%), ETA: {eta}"
                        )
                total = Title.objects.count()
                self.stdout.write(f"Removed: {i:_d}; Remaining titles: {total:_d}")
            finally:
                if options["fast_mode"]:
                    # Always recreate the constraint, even if something went wrong
                    self.stdout.write(
                        "Recreating constraint... Please do not interrupt this - "
                        "it is Very Important!"
                    )
                    self._recreate_constraint(constraint_name)
                    self.stdout.write(self.style.SUCCESS("Constraint recreated"))
