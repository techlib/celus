import csv
import logging
import operator
from collections import Counter
from dataclasses import dataclass, field
from functools import reduce
from itertools import combinations, islice
from time import time
from typing import Dict, Generator, Iterable, List, Optional, Set, Union

from celus_nigiri import CounterRecord
from core.logic.debug import log_memory
from django.conf import settings
from django.contrib.postgres.aggregates import ArrayAgg
from django.db import transaction
from django.db.models import Count, Q
from django.db.models.functions import Lower, Substr
from logs.logic.clickhouse import resync_import_batch_with_clickhouse
from logs.models import AccessLog, ImportBatch, LastAction

from publications.logic.validation import (
    normalize_isbn,
    normalize_issn,
    normalize_title,
    validate_issn,
)
from publications.models import IssnToIssnL, PlatformTitle, Title

logger = logging.getLogger(__name__)


class Cache(dict):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._hits = 0
        self._misses = 0

    def __contains__(self, item):
        if result := super().__contains__(item):
            self._hits += 1
        else:
            self._misses += 1
        return result

    def stats(self) -> str:
        return f"cache hits: {self._hits}, misses: {self._misses}, size: {len(self)}"


@dataclass
class TitleRec:
    name: str = ""
    pub_type: str = Title.PUB_TYPE_UNKNOWN
    issn: str = ""
    eissn: str = ""
    isbn: str = ""
    issn_l: str = ""
    doi: str = ""
    # according to the CoP, there must be max one proprietary ID per title,
    # but I do not believe it 100%, so I prepared this model for the possibility
    # of more than one value
    proprietary_ids: Set[str] = field(default_factory=set)
    uri: str = ""

    def __post_init__(self):
        # ensure proprietary_ids is a set
        self.proprietary_ids = set(self.proprietary_ids)

    def ids_to_set(self):
        return {
            (attr, getattr(self, attr)) for attr in TitleManager.id_attrs if getattr(self, attr)
        }


@dataclass
class TitleCompareRec:
    """
    Such a record is created from the database record and is optimized for further comparing
    with incoming title records
    """

    pk: int
    pub_type: str
    uris: Set[str] = field(default_factory=set)
    id_set: Set[str] = field(default_factory=set)
    proprietary_ids: Set[str] = field(default_factory=set)

    def __post_init__(self):
        # ensure all sets are sets
        self.proprietary_ids = set(self.proprietary_ids)
        self.uris = set(self.uris)
        self.id_set = set(self.id_set)


class TitleManager:
    id_attrs = ("isbn", "issn", "eissn", "doi")

    def __init__(self):
        self.name_to_records: Dict[str, List[TitleCompareRec]] = {}
        self._prefetch_done = False
        self.stats = Counter()
        # below we cache the incoming name and ids and map them to the TitleRecord to speed up
        # processing. We similarly cache the TitleRecord -> Title conversion
        #
        # The basic idea of the caching is that many rows come from the same JSON record
        # and thus have a copy of the same title information. Thus it does not make sense
        # to resolve the title each time if we have already done it for the previous record
        # This type of caching is especially effective when there are many records created for
        # one title, such as when a TR report with YOP and other dimensions is imported
        self._counter_rec_to_title_rec_cache = Cache()
        self._title_rec_to_title_cache = Cache()

    @classmethod
    def normalize_title(cls, name: str) -> str:
        """
        Normalize title for comparison with the database.
        Does some strange things to Turkish I to make it compatible with Postgres lower
        """
        if not name:
            return name
        ret = name.lower()
        # get around a strange unicode case where the turkish İ forms two chars
        if "İ" in name and len("İ".lower()) == 2:
            remove = "İ".lower()[1]
            return ret.replace(remove, "")
        return ret

    def prefetch_titles(self, records: [TitleRec]):
        title_qs = Title.objects.all()
        names = [self.normalize_title(rec.name) if rec.name else rec.name for rec in records]
        title_qs = title_qs.annotate(lname=Lower("name")).filter(lname__in=names)
        self.name_to_records = {}
        for row in title_qs.order_by("name", "pk").values(
            "name", "isbn", "issn", "eissn", "doi", "pk", "pub_type", "proprietary_ids", "uris"
        ):
            name = row.pop("name").lower()
            if name not in self.name_to_records:
                self.name_to_records[name] = []
            id_set = {(attr, row[attr]) for attr in self.id_attrs if row[attr]}
            self.name_to_records[name].append(
                TitleCompareRec(
                    pk=row["pk"],
                    pub_type=row["pub_type"],
                    id_set=id_set,
                    uris=row["uris"],
                    proprietary_ids=row["proprietary_ids"],
                )
            )
        self._prefetch_done = True
        logger.debug("Prefetched %d records", len(self.name_to_records))

    @classmethod
    def title_to_titlecomparerec(cls, title: Title) -> TitleCompareRec:
        id_set = {(attr, getattr(title, attr)) for attr in cls.id_attrs if getattr(title, attr)}
        return TitleCompareRec(
            pk=title.pk,
            pub_type=title.pub_type,
            id_set=id_set,
            uris=title.uris,
            proprietary_ids=title.proprietary_ids,
        )

    @classmethod
    def title_to_titlerec(cls, title: Title) -> TitleRec:
        return TitleRec(
            name=title.name,
            pub_type=title.pub_type,
            issn=title.issn,
            eissn=title.eissn,
            isbn=title.isbn,
            doi=title.doi,
            proprietary_ids=title.proprietary_ids,
        )

    @classmethod
    def normalize_title_rec(cls, record: TitleRec) -> TitleRec:
        """
        Normalize specific fields in the record and return a new TitleRec with normalized data.
        Should be run before one attempts to ingest the data into the database.
        """
        # normalize issn, eissn and isbn - they are sometimes malformed by whitespace in the data
        issn = record.issn
        if issn:
            issn = normalize_issn(issn)
        eissn = record.eissn
        if eissn:
            eissn = normalize_issn(eissn)
        isbn = normalize_isbn(record.isbn) if record.isbn else record.isbn
        return TitleRec(
            name=normalize_title(record.name) if record.name else record.name,
            isbn=isbn,
            issn=issn,
            eissn=eissn,
            doi=record.doi,
            pub_type=record.pub_type,
            proprietary_ids=record.proprietary_ids,
            uri=record.uri,
        )

    def get_or_create(self, record: TitleRec) -> Optional[int]:
        if not record.name:
            return None

        cache_key = id(record)
        if cache_key in self._title_rec_to_title_cache:
            self.stats["existing"] += 1
            return self._title_rec_to_title_cache[cache_key]

        # make sure that `prefetch_titles` was called at least for this record
        if not self.name_to_records:
            logger.warning("prefetch_titles was not done - doing it now")
            self.prefetch_titles([record])

        winner = self.find_matching_title(record)

        if not winner:
            # let's create the title
            title: Title
            title, created = Title.objects.get_or_create(
                defaults={"pub_type": record.pub_type},
                name=record.name,
                isbn=record.isbn,
                issn=record.issn,
                eissn=record.eissn,
                doi=record.doi,
                uris=[record.uri] if record.uri else [],
                proprietary_ids=list(record.proprietary_ids),
            )
            # we use normalized name in the `name_to_records` cache
            name = title.name.lower() if title.name else title.name
            if name not in self.name_to_records:
                self.name_to_records[name] = []
            self.name_to_records[name].append(
                TitleCompareRec(
                    pk=title.pk,
                    pub_type=title.pub_type,
                    uris=title.uris,
                    proprietary_ids=title.proprietary_ids,
                    id_set=record.ids_to_set(),
                )
            )
            if created:
                self.stats["created"] += 1
            else:
                self.stats["existing"] += 1
            self._title_rec_to_title_cache[cache_key] = title.pk
            return title.pk

        # we have a winner - we must merge record with the winner
        rec_id_set = record.ids_to_set()
        extra_ids = rec_id_set - winner.id_set
        extra_prop_ids = record.proprietary_ids - winner.proprietary_ids
        if (
            extra_ids
            or extra_prop_ids
            or (
                winner.pub_type == Title.PUB_TYPE_UNKNOWN
                and record.pub_type != Title.PUB_TYPE_UNKNOWN
            )
            or (record.uri and record.uri not in winner.uris)
        ):
            title = Title.objects.get(pk=winner.pk)
            title.proprietary_ids = title.proprietary_ids + list(extra_prop_ids)
            winner.proprietary_ids |= extra_prop_ids
            if extra_ids:
                for id_name, id_value in extra_ids:
                    setattr(title, id_name, id_value)
                winner.id_set |= extra_ids
            if record.uri and record.uri not in winner.uris:
                title.uris = title.uris + [record.uri]
                winner.uris.add(record.uri)
            if title.pub_type == title.PUB_TYPE_UNKNOWN:
                title.pub_type = record.pub_type
                winner.pub_type = record.pub_type
            title.save()
            self.stats["update"] += 1
        else:
            self.stats["existing"] += 1
        self._title_rec_to_title_cache[cache_key] = winner.pk
        return winner.pk

    def find_matching_title(self, record: TitleRec) -> Optional[TitleCompareRec]:
        if not self._prefetch_done:
            raise ValueError(".prefetch_titles was not done - you must do it before calling this")
        candidates = self.name_to_records.get(record.name.lower(), [])
        if candidates:
            return self.select_best_candidate(record, candidates)
        return None

    @classmethod
    def select_best_candidate(
        cls, record: TitleRec, candidates: List[TitleCompareRec]
    ) -> Optional[TitleCompareRec]:
        """
        Go over the candidates and select the one with which record should be merged. Return None
        if no candidate is suitable
        """
        rec_id_set = record.ids_to_set()
        winner = None
        winner_miss_score = (1000, 0)
        # first go over all the candidates and try to find one with the least difference with
        # our record - this should make it more probable to find a match that will not need
        # an upgrade later. It also protects against clashes created by upgrading a worse
        # candidate to the same state as a better one
        for candidate in candidates:
            if rec_id_set and candidate.id_set:
                # we need at least one value in both id_sets to be able to meaningfully match them
                rec_extra = rec_id_set - candidate.id_set
                cand_extra = candidate.id_set - rec_id_set
                clashing_id_names = {x for x, y in rec_extra if y} & {x for x, y in cand_extra if y}
                common_ids = rec_id_set & candidate.id_set
                # the first part of score is the number of new values - the lower, the better
                # because we do not want to update the candidate if possible
                # the second part of the score is the total number of set IDs in the candidate
                # here the higher, the better as we want to merge with the most populated title
                miss_score = (len(rec_extra), -len(cand_extra))
                if common_ids and not clashing_id_names and miss_score < winner_miss_score:
                    # we have a match - if the records do not match, it is on the same fields
                    winner = candidate
                    winner_miss_score = miss_score
        if not winner:
            # could not find winner using ids
            if record.proprietary_ids:
                # let 's try proprietary ids
                # we only allow this if either the in-memory or in-db record does not have any
                # other ids - if they had, we would have matched it above, if we did not, they must
                # clash
                rpis = {pi.lower() for pi in record.proprietary_ids}
                for candidate in candidates:
                    # we want to compare case-insensitive
                    cpis = {pi.lower() for pi in candidate.proprietary_ids}
                    if (rpis & cpis) and (not rec_id_set or not candidate.id_set):
                        return candidate
                # another step - if the other candidate
            if not rec_id_set:
                # no match using proprietary ids and other ids failed above
                # here we try the last resort and match together records with only name and nothing
                # else - if proprietary ids on one side are empty, we match it, if they are
                # disjunct, we do not match
                for candidate in candidates:
                    if not candidate.id_set and (
                        not candidate.proprietary_ids or not record.proprietary_ids
                    ):
                        return candidate
        return winner

    def counter_record_to_title_rec(self, record: CounterRecord) -> TitleRec:
        cache_key = (record.title, frozenset(record.title_ids.items()))
        if cache_key in self._counter_rec_to_title_rec_cache:
            return self._counter_rec_to_title_rec_cache[cache_key]
        title = normalize_title(record.title) if record.title else record.title
        isbn = None
        issn = None
        eissn = None
        doi = None
        uri = None
        proprietary_ids = set()
        for key, value in record.title_ids.items():
            value = value.strip() if value else value
            if key == "DOI":
                doi = value
            elif key == "Online_ISSN":
                eissn = normalize_issn(value) if value else value
            elif key == "Print_ISSN":
                issn = normalize_issn(value) if value else value
            elif key == "ISBN":
                isbn = normalize_isbn(value) if value else value
            elif key == "Proprietary" and value:
                proprietary_ids.add(value)
            elif key == "URI":
                uri = value
        pub_type = self.deduce_pub_type(eissn, isbn, issn, record)
        # convert None values for the following attrs to empty strings
        isbn = "" if isbn is None else isbn
        issn = "" if issn is None else issn
        eissn = "" if eissn is None else eissn
        doi = "" if doi is None else doi
        uri = "" if uri is None else uri
        ret = TitleRec(
            name=title,
            pub_type=pub_type,
            isbn=isbn,
            issn=issn,
            eissn=eissn,
            doi=doi,
            proprietary_ids=proprietary_ids,
            uri=uri,
        )
        self._counter_rec_to_title_rec_cache[cache_key] = ret
        return ret

    @classmethod
    def deduce_pub_type(cls, eissn, isbn, issn, record):
        pub_type = Title.PUB_TYPE_UNKNOWN
        if pdt := record.dimension_data.get("Parent_Data_Type"):
            # if the parent data type is set, it means we are processing items
            # and title is the parent, so we use it
            pub_type = Title.data_type_to_pub_type(pdt)
        elif dt := record.dimension_data.get("Data_Type"):
            pub_type = Title.data_type_to_pub_type(dt)
        if pub_type == Title.PUB_TYPE_UNKNOWN:
            # we try harder - based on isbn, issn, etc.
            if (issn or eissn) and not isbn:
                pub_type = Title.PUB_TYPE_JOURNAL
            elif isbn and not (issn or eissn):
                pub_type = Title.PUB_TYPE_BOOK
        return pub_type

    def get_or_create_from_counter_record(self, record: CounterRecord) -> int:
        title_rec = self.counter_record_to_title_rec(record)
        return self.get_or_create(title_rec)

    @classmethod
    def resolve_unknown_title_pub_types_in_db(cls):
        """
        Assigns publication type to Title which have unknown type and the type can be deduced from
        ISBN and ISSN values
        :return:
        """
        # if there is ISBN and both ISSNs are empty -> it is a book
        Title.objects.filter(pub_type=Title.PUB_TYPE_UNKNOWN, issn="", eissn="").exclude(
            isbn=""
        ).update(pub_type=Title.PUB_TYPE_BOOK)
        # if there is no ISBN and at least one ISSN is there -> it is likely a Journal
        Title.objects.filter(pub_type=Title.PUB_TYPE_UNKNOWN, isbn="").exclude(
            issn="", eissn=""
        ).update(pub_type=Title.PUB_TYPE_JOURNAL)


def find_mergeable_titles(batch_size: int = 100) -> Generator[List[Title], None, None]:
    """
    Goes over all titles and identifies those that could be merged.
    :return: List of lists of titles - first title in a list is the one that should be preserved
    """
    # the order_by('lname') replaces the default ordering which would mess up the grouping
    start = time()
    qs = (
        Title.objects.all()
        .annotate(lname=Lower("name"))
        .values("lname")
        .order_by("lname")
        .annotate(title_count=Count("pk"), title_ids=ArrayAgg("pk"))
        .filter(title_count__gt=1)
    )
    logger.info("Found %d potentially mergeable title groups", qs.count())
    logger.info("Query took %f seconds", time() - start)
    start = time()

    # because there may be a large number of candidates (tens of thousands), we do not want
    # to make a db query for each group. Therefor we use a buffer to group several groups
    # together for query. It makes the code more complicated, but much faster
    buffer = []

    def process_buffer():
        buffer_ids = reduce(operator.add, [buf_rec["title_ids"] for buf_rec in buffer])
        buffer_titles = {t.pk: t for t in Title.objects.filter(pk__in=buffer_ids)}
        for record in buffer:
            titles = [buffer_titles[t_id] for t_id in record["title_ids"]]
            for group in titles_to_matching_groups(titles):
                yield sort_mergeable_titles(group)

    for i, rec in enumerate(qs):
        buffer.append(rec)
        if len(buffer) == batch_size:
            for grp in process_buffer():
                yield grp
            buffer = []
        if i % 1000 == 0:
            logger.info("Processed %d groups in %f seconds", i, time() - start)
    if buffer:
        for grp in process_buffer():
            yield grp


def titles_to_matching_groups(titles: List[Title]) -> List[List[Title]]:
    """
    Takes a list of possibly matching titles and returns a list of groups where the titles
    really match. The groups are disjunct
    """
    id_groups = []
    for t1, t2 in combinations(titles, 2):
        t1rec = TitleManager.title_to_titlerec(t1)
        t1cand = TitleManager.title_to_titlecomparerec(t2)
        # we only use one candidate for selection, so if something returns, there is a match
        if TitleManager.select_best_candidate(t1rec, [t1cand]):
            id_groups.append({t1.pk, t2.pk})
    # we have all the tuples as sets in id_groups
    # now we need to merge the groups together if there is an overlap
    # we go over the groups and if there is an overlap, we join them together
    # we do it as long as there are no changes anymore
    new_groups = []
    while id_groups:
        grp = id_groups.pop(0)
        change = True
        while change:
            # we try while there is some change because the last group we merge into grp
            # may cause it to overlap with some it did not match before
            unmatched_groups = []
            change = False
            for other in id_groups:
                if grp & other:
                    grp |= other
                    change = True
                else:
                    unmatched_groups.append(other)
            id_groups = unmatched_groups
        new_groups.append(grp)

    # now recode and return
    id_to_obj = {t.pk: t for t in titles}
    return [[id_to_obj[pk] for pk in grp] for grp in new_groups]


def sort_mergeable_titles(titles: List[Title]) -> List[Title]:
    """
    Sorts the titles so that the first one will be the one to be kept when merging titles.
    It tries to determine which of the titles is used the most and keep it, so that the
    changes in the database will be as small as possible.
    """
    return list(
        Title.objects.filter(pk__in=[t.pk for t in titles])
        .annotate(pt_count=Count("platformtitle"))
        .order_by("-pt_count")
    )


def merge_titles(titles: List[Title], skip_ch_sync=False) -> (Title, Set[int]):
    """
    Joins data from given titles under the first title and changes other data
    (AccessLogs, PlatformTitles) to match the new title and deletes the other titles.

    if `skip_ch_sync` is given, no sync with Clickhouse will be performed. It is up to the
    calling code to do it for all the import batches involved (their ids are returned as part 2).

    :return: (remaining title, set of import batch ids modified by the merge)
    """
    from tags.models import Tag

    dest, *to_remove = titles
    save = False
    # these import batches should be resynced with CH after the merge because AccessLogs inside
    # have been modified
    ibs_to_resync = set()
    dest_tags = list(dest.tags.values_list("pk", flat=True))
    dest_exclusive_tag_class_ids = set(
        Tag.objects.filter(pk__in=dest_tags, tag_class__exclusive=True).values_list(
            "tag_class_id", flat=True
        )
    )
    for title in to_remove:
        for attr in ("issn", "eissn", "isbn", "doi"):
            if not getattr(dest, attr) and (update := getattr(title, attr)):
                setattr(dest, attr, update)
                save = True
        if pid_extra := set(title.proprietary_ids) - set(dest.proprietary_ids):
            dest.proprietary_ids += list(pid_extra)
            save = True
        if uris_extra := set(title.uris) - set(dest.uris):
            dest.uris += list(uris_extra)
            save = True
        ibs_to_resync |= replace_title(title, dest)

        # update tags
        for title2tag in title.titletag_set.all().select_related("tag", "tag__tag_class"):
            if title2tag.tag_id not in dest_tags:
                # Skip if this tag is from an exclusive class and dest already has
                # a (different) tag from that class - cannot assign both
                # We want to log this, so we do not filter it out silently
                if title2tag.tag.tag_class_id in dest_exclusive_tag_class_ids:
                    logger.info(
                        "Skipping tag '%s' (exclusive class conflict) when merging titles",
                        title2tag.tag,
                    )
                    continue
                title2tag.target = dest
                title2tag.save()
                dest_tags.append(title2tag.tag_id)
                if title2tag.tag.tag_class.exclusive:
                    dest_exclusive_tag_class_ids.add(title2tag.tag.tag_class_id)
                logger.debug("Reassigning tag '%s' before merging titles", title2tag.tag)

    logger.debug(
        "Deleting merged titles: %s",
        Title.objects.filter(pk__in=[t.pk for t in to_remove]).delete(),
    )
    if save:
        dest.save()
    # deal with clickhouse
    if settings.CLICKHOUSE_SYNC_ACTIVE and not skip_ch_sync:
        for ib in ImportBatch.objects.filter(pk__in=ibs_to_resync):
            resync_import_batch_with_clickhouse(ib)
    return dest, ibs_to_resync


def replace_title(source: Title, dest: Union[Title, int]) -> Set[int]:
    """
    Replaces the `source` title with the `dest` title in all related models. `dest` may be either
    a Title instance or a pk of one.

    Returns a set of IDs of import batches touched by the change
    """
    dest_pk = dest.pk if isinstance(dest, Title) else dest
    ibs_to_resync = set(
        AccessLog.objects.filter(target=source).values_list("import_batch_id", flat=True).distinct()
    )
    logger.debug(
        "AccessLog title update: %s",
        AccessLog.objects.filter(target=source).update(target_id=dest_pk),
    )
    logger.debug(
        "PlatformTitle title update: %d",
        len(
            PlatformTitle.objects.bulk_create(
                [
                    PlatformTitle(title_id=dest_pk, **rec)
                    for rec in PlatformTitle.objects.filter(title=source).values(
                        "platform_id", "organization_id", "date"
                    )
                ],
                ignore_conflicts=True,  # PlatformTitles may already exist, so ignore conflicts
            )
        ),
    )
    return ibs_to_resync


def update_issn_to_issnl_model(file_path: str, prefix_length: int = 2) -> Counter:
    """
    Updates the ISSN to ISSN-L mapping in the database with the data from the given file.
    """
    stats = Counter()
    if IssnToIssnL.objects.exists():
        # we update the data by prefix to avoid loading all the records into memory
        logger.info("Using prefix-based method to update ISSN to ISSN-L mapping")
        processed_prefixes = set()
        for prefix in (
            IssnToIssnL.objects.annotate(prefix=Substr("issn", 1, prefix_length))
            .values_list("prefix", flat=True)
            .distinct()
        ):
            logger.info("Updating ISSN to ISSN-L mapping for prefix %s", prefix)
            stats += _update_issn_to_issnl_model_prefix_batch(prefix, file_path)
            processed_prefixes.add(prefix)
        # for prefixes which were not present in the database, we can use a function that
        # simply creates the records without any checks
        logger.info("Updating ISSN to ISSN-L mapping for unseen prefixes")
        stats += _update_issn_to_issnl_model_empty(file_path, ignored_prefixes=processed_prefixes)
        return stats
    else:
        logger.info("Updating ISSN to ISSN-L mapping for empty model")
        return _update_issn_to_issnl_model_empty(file_path)


def _update_issn_to_issnl_model_prefix_batch(prefix, file_path: str) -> Counter:
    """
    Updates the ISSN to ISSN-L mapping for ISSNs which have the specific prefix.
    The reason for this function is to avoid loading all the records from the database into memory
    and keep the memory usage low.
    """
    records_to_update = []
    records_to_create = []
    stats = Counter()

    existing_records = {
        record["issn"]: (record["id"], record["issn_l"])
        for record in IssnToIssnL.objects.filter(issn__startswith=prefix).values(
            "id", "issn", "issn_l"
        )
    }

    with open(file_path, "r") as file:
        reader = csv.reader(file, delimiter="\t")
        next(reader)
        for row in reader:
            if len(row) < 2:
                logger.warning("Skipping malformed row: %s", row)
                stats["malformed"] += 1
                continue

            issn, issn_l = row[:2]  # We need first two cols
            if not issn.startswith(prefix):
                continue

            # Check if the issn already exists in the database
            if issn in existing_records:
                record_id, existing_issn_l = existing_records[issn]
                if existing_issn_l != issn_l:
                    # should not happen very often
                    existing_record = IssnToIssnL.objects.get(id=record_id)
                    existing_record.issn_l = issn_l
                    records_to_update.append(existing_record)
                    stats["updated"] += 1
                else:
                    stats["unchanged"] += 1
            else:
                records_to_create.append((issn, issn_l))
                stats["created"] += 1

    log_memory("update_issn_to_issnl_model - after reading the file")

    with transaction.atomic():
        if records_to_create:
            to_do = iter(records_to_create)
            while batch := list(islice(to_do, 10000)):
                IssnToIssnL.objects.bulk_create(
                    [IssnToIssnL(issn=rec[0], issn_l=rec[1]) for rec in batch]
                )
        if records_to_update:
            IssnToIssnL.objects.bulk_update(records_to_update, ["issn_l"], batch_size=10000)

    log_memory("update_issn_to_issnl_model - after bulk_create and bulk_update")

    return stats


def _update_issn_to_issnl_model_empty(
    file_path: str, ignored_prefixes: Optional[set] = None
) -> Counter:
    """
    Used to create the ISSN to ISSN-L mapping in the database when no existing records are present.
    It can be also used to create records for prefixes that were not present in the existing model.
    (see the `_update_issn_to_issnl_model_prefix_batch` function)
    """
    stats = Counter()

    def gen():
        with open(file_path, "r") as file:
            reader = csv.reader(file, delimiter="\t")
            next(reader)
            for row in reader:
                if len(row) < 2:
                    logger.warning("Skipping malformed row: %s", row)
                    stats["malformed"] += 1
                    continue

                issn, issn_l = row[:2]  # We need first two cols
                if ignored_prefixes and any(issn.startswith(prefix) for prefix in ignored_prefixes):
                    continue
                yield issn, issn_l

    with transaction.atomic():
        to_do = gen()
        while batch := list(islice(to_do, 50_000)):  # tested empirically to be the best batch size
            IssnToIssnL.objects.bulk_create(
                IssnToIssnL(issn=issn, issn_l=issn_l) for issn, issn_l in batch
            )
            stats["created"] += len(batch)
            log_memory(f"Created {stats['created']} records")

    log_memory("update_issn_to_issnl_model - after bulk_create and bulk_update")

    return stats


def add_issn_l_to_titles(titles: Iterable[Title]) -> int:
    """
    Updates the `issn_l` field for a set of `Title` records based on mappings provided by the
    IssnToIssnL model.
    The decision of the given Issn-L is as follows:

    * find mapping for both issn and eissn
    * if both are found, and they are the same -> use the issn-l
    * if both are found, and they are different -> use the smaller one
    * if only one is found -> use the found one
    * if none are found -> check if they are valid (both format and the check digit)
      - if they are valid, use the smaller one as the issn-l
      - if only one is valid, use it as the issn-l
      - if none are valid, issn-l will be empty
    """
    start = time()
    titles_issns = {title.issn for title in titles if title.issn}
    titles_eissns = {title.eissn for title in titles if title.eissn}
    all_titles_issns = titles_issns | titles_eissns
    mapping_rows = IssnToIssnL.objects.filter(issn__in=all_titles_issns)

    issn_mappings = {row[0]: row[1] for row in mapping_rows.values_list("issn", "issn_l")}
    logger.debug("  - found %d issn mappings in %f s", len(issn_mappings), time() - start)

    batch = []  # list that stores the titles to be updated in the database

    for title in titles:
        issn_l_issn = issn_mappings.get(title.issn, None) if title.issn else None
        issn_l_eissn = issn_mappings.get(title.eissn, None) if title.eissn else None

        if issn_l_issn and issn_l_eissn:
            issn_l = min(issn_l_issn, issn_l_eissn)
        elif issn_l_issn:
            issn_l = issn_l_issn
        elif issn_l_eissn:
            issn_l = issn_l_eissn
        else:
            # if none are found, we need to check if they are valid
            issn_valid = validate_issn(title.issn) if title.issn else None
            eissn_valid = validate_issn(title.eissn) if title.eissn else None
            if issn_valid and eissn_valid:
                issn_l = min(title.issn, title.eissn)
            elif issn_valid:
                issn_l = title.issn
            elif eissn_valid:
                issn_l = title.eissn
            else:
                issn_l = ""

        if issn_l and issn_l != title.issn_l:
            title.issn_l = issn_l
            batch.append(title)

    Title.objects.bulk_update(batch, ["issn_l"], batch_size=2_000)  # batch size set empirically
    logger.debug("  - updated %d titles in %f s", len(batch), time() - start)

    return len(batch)


def synchronize_issn_ls(filter_date) -> None:
    """
    Will go over all the titles and update the issn_l field based on the IssnToIssnL model.
    :param filter_date: if given, only titles updated after this date will be processed
    """
    batch_size = 10_000  # tested empirically to be the best value
    start = time()
    titles = Title.objects.exclude(Q(issn="") & Q(eissn=""))

    logger.info("1. First pass - new issn mappings from the last sync date.")

    mapping_rows_iterator = (
        (
            IssnToIssnL.objects.filter(last_updated__gte=filter_date)
            if filter_date
            else IssnToIssnL.objects.all()
        )
        .values_list("issn", flat=True)
        .iterator(chunk_size=batch_size)
    )

    def process_batch_first_pass(batch):
        # get the titles which correspond to these mapping rows
        relevant_titles = titles.filter(Q(issn__in=batch) | Q(eissn__in=batch)).only(
            "issn", "eissn", "issn_l"
        )
        logger.info(f"Processing {len(batch)} mapping rows and {relevant_titles.count()} titles")
        # also need to get all mapping rows for these titles (may be in different batch)
        add_issn_l_to_titles(relevant_titles)

    total_processed = 0
    while batch := list(islice(mapping_rows_iterator, batch_size)):
        process_batch_first_pass(batch)
        total_processed += len(batch)
        log_memory(f"Total Processed {total_processed} mapping rows")

    logger.info("First pass finished in %f seconds", time() - start)

    logger.info("2. Second pass - new titles from the last sync date.")
    start = time()

    titles_iterator = (
        (titles.filter(last_updated__gte=filter_date) if filter_date else titles)
        .only("issn", "eissn", "issn_l")
        .iterator(chunk_size=batch_size)
    )
    total_processed = 0
    while batch := list(islice(titles_iterator, batch_size)):
        add_issn_l_to_titles(batch)
        total_processed += batch_size
        log_memory(f"Total processed {total_processed} titles.")

    LastAction.update_action("issn_l_sync")

    logger.warning("Second pass finished in %f seconds", time() - start)
