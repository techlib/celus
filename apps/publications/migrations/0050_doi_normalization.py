import logging

from django.db import migrations

from publications.logic.validation import normalize_doi

logger = logging.getLogger(__name__)


def normalize_existing_dois(apps, schema_editor):
    Title = apps.get_model("publications", "Title")
    titles_updated = 0
    for title in Title.objects.exclude(doi="").iterator():
        normalized = normalize_doi(title.doi)
        if normalized != title.doi:
            logger.debug(
                "DOI migration: Title pk='%s' doi='%s' -> '%s'", title.pk, title.doi, normalized
            )
            title.doi = normalized
            title.save(update_fields=["doi"])
            titles_updated += 1
    logger.info("DOI migration: normalized %d Title rows", titles_updated)

    Item = apps.get_model("publications", "Item")
    items_updated = 0
    for item in Item.objects.exclude(doi="").iterator():
        normalized = normalize_doi(item.doi)
        if normalized != item.doi:
            logger.debug(
                "DOI migration: Item pk='%s' doi='%s' -> '%s'", item.pk, item.doi, normalized
            )
            item.doi = normalized
            item.save(update_fields=["doi"])
            items_updated += 1
    logger.info("DOI migration: normalized %d Item rows", items_updated)


class Migration(migrations.Migration):
    dependencies = [("publications", "0049_alter_item_pub_type_alter_title_pub_type")]

    operations = [migrations.RunPython(normalize_existing_dois, migrations.RunPython.noop)]
