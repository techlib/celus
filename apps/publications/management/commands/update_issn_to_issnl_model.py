from django.core.management.base import BaseCommand

from publications.logic.title_management import update_issn_to_issnl_model


class Command(BaseCommand):
    help = "Command that updates ISSN to ISSN-L mapping in the database. \
        Use --file to specify mapping table."

    def add_arguments(self, parser):
        parser.add_argument("--file", dest="file")

    def handle(self, *args, **options):
        print("Stats:", update_issn_to_issnl_model(options["file"]))
