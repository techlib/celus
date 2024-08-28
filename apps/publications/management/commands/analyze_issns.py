import logging
from collections import Counter

from django.core.management.base import BaseCommand

from publications.logic.validation import issn_strict_matcher, validate_issn
from publications.models import Title

logger = logging.getLogger(__name__)


def fail_rate(stats):
    return f"{stats[False] / (stats[False] + stats[True]) * 100:.2f}%"


class Command(BaseCommand):
    help = "Go over all titles and compute statistics of how many issns are invalid"

    def add_arguments(self, parser):
        parser.add_argument("-n", "--number", type=int)

    def handle(self, *args, **options):
        stats = Counter()
        for attr in ("issn", "eissn", "issn_l"):
            sub_stats = Counter()
            qs = Title.objects.exclude(**{attr: ""}).values(attr).distinct()
            if options["number"]:
                qs = qs[: options["number"]]
            for t in qs.iterator():
                valid = validate_issn(t[attr])
                if not valid:
                    if t[attr].startswith("978"):
                        logger.warning("ISBN like ISSN: %s", t[attr])
                        sub_stats["isbn_like"] += 1
                    elif not issn_strict_matcher.match(t[attr]):
                        logger.warning("Wrong format: %s", t[attr])
                        sub_stats["wrong format"] += 1
                    else:
                        logger.warning("Invalid ISSN: %s", t[attr])
                sub_stats[valid] += 1
            print(attr, sub_stats, "fail rate: ", fail_rate(sub_stats))
            stats += sub_stats

        print("total", stats, "fail rate:", fail_rate(stats))
        print()

        # issn-eissn pairs analysis
        stats = Counter()
        qs = Title.objects.exclude(issn="", eissn="").values("issn", "eissn").distinct()
        if options["number"]:
            qs = qs[: options["number"]]
        for t in qs.iterator():
            valid_issn = validate_issn(t["issn"]) if t["issn"] else None
            valid_eissn = validate_issn(t["eissn"]) if t["eissn"] else None
            stats[(valid_issn, valid_eissn)] += 1

        print("issn-eissn pair validity:")
        for k, v in stats.most_common():
            print(f"{k}: {v}")
