import pytest

from publications.logic.validation import normalize_doi, normalize_isbn, normalize_issn


class TestNormalizeISBN:
    @pytest.mark.parametrize(
        ["inp", "expected"],
        [
            pytest.param("9780787960186", "9780787960186", id="simple match"),
            pytest.param("0787960187", "9780787960186", id="isbn10 to isbn13"),
            pytest.param(" 9780787960186 ", "9780787960186", id="whitespace removal"),
            pytest.param(" 0787960187 ", "9780787960186", id="whitespace removal with isbn10->13"),
            pytest.param("978-078796-018-6 ", "9780787960186", id="hyphen removal"),
            pytest.param("078796-018-7 ", "9780787960186", id="hyphen removal with isbn10->13"),
            pytest.param("978–078796-018-6 ", "9780787960186", id="n-dash removal"),
            pytest.param("978—078796-018-6 ", "9780787960186", id="m-dash removal"),
            pytest.param("978−078796-018-6 ", "9780787960186", id="minus removal"),
        ],
    )
    def test_normalize_isbn(self, inp, expected):
        assert normalize_isbn(inp) == expected


class TestNormalizeISSN:
    @pytest.mark.parametrize(
        ["inp", "expected"],
        [
            pytest.param("1234-5676", "1234-5676", id="simple match"),
            pytest.param("1050-124x", "1050-124X", id="case normalization"),
            pytest.param("12345676", "1234-5676", id="missing hyphen"),
            pytest.param("1050124x", "1050-124X", id="missing hyphen with case normalization"),
            pytest.param("foobarbazbarfoo", "foobarbaz", id="shortening of invalid"),
            pytest.param("ISSN=1234-5676", "1234-5676", id="finding in text"),
            pytest.param(
                "ISSN=1050124xFOO", "1050-124X", id="finding in text with case normalization"
            ),
            pytest.param("123456", "0012-3456", id="adding missing leading zeros"),
            pytest.param("X12x", "X12x", id="invalid ISSN, previously falsely normalized"),
            pytest.param("1234–5676", "1234-5676", id="ndash"),
            pytest.param("1234—5676", "1234-5676", id="mdash"),
            pytest.param("1234−5676", "1234-5676", id="minus"),
            pytest.param("1234－5676", "1234-5676", id="fullwidth hyphen"),
        ],
    )
    def test_normalize_issn(self, inp, expected):
        assert normalize_issn(inp) == expected


class TestNormalizeDOI:
    @pytest.mark.parametrize(
        ["inp", "expected"],
        [
            pytest.param("10.1000/182", "10.1000/182", id="bare doi"),
            pytest.param("https://doi.org/10.1000/182", "10.1000/182", id="https doi.org url"),
            pytest.param("http://doi.org/10.1000/182", "10.1000/182", id="http doi.org url"),
            pytest.param(
                "https://dx.doi.org/10.1000/182", "10.1000/182", id="https dx.doi.org url"
            ),
            pytest.param("http://dx.doi.org/10.1000/182", "10.1000/182", id="http dx.doi.org url"),
            pytest.param("doi:10.1000/182", "10.1000/182", id="doi: prefix"),
            pytest.param("doi: 10.1000/182", "10.1000/182", id="doi: prefix with space"),
            pytest.param("DOI:10.1000/182", "10.1000/182", id="DOI: prefix uppercase"),
            pytest.param(" 10.1000/182 ", "10.1000/182", id="whitespace trimmed"),
            pytest.param(
                "10.1000.10/test-id.v2", "10.1000.10/test-id.v2", id="multi-segment prefix"
            ),
            pytest.param("not-a-doi", "not-a-doi", id="invalid doi returned as-is"),
        ],
    )
    def test_normalize_doi(self, inp, expected):
        assert normalize_doi(inp) == expected
