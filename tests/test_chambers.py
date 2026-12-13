import csv

import pytest

from registry_kit.chambers import (
    Company,
    FetchError,
    GenericChamberScraper,
    SiteConfig,
    Storage,
    ValidationError,
)

PAGE1 = """
<ul class="members">
  <li class="member"><h3 class="name"> Acme \n GmbH </h3><span class="city">Koeln</span>
    <a class="website" href="www.acme.example">web</a>
    <a href="mailto:Info@Acme.example?subject=x">mail</a><a href="tel:+49 221 123456">tel</a></li>
  <li class="member"><h3 class="name">Bad Website AG</h3><a class="website" href="not a url">w</a></li>
  <li class="member"><h3 class="name"></h3></li>
</ul>
<a class="next" href="/members?page=2">Next</a>
"""
PAGE2 = """<ul class="members"><li class="member"><h3 class="name">Acme GmbH</h3>
<span class="city">Koeln</span></li><li class="member"><h3 class="name">Zeta KG</h3></li></ul>
<a class="next disabled" href="#">Next</a>"""

CONFIG = SiteConfig(
    source_organization="Test Assoc",
    country="Germany",
    industry_sector="Industrial Manufacturers",
    start_url="https://example.org/members?page=1",
    item_selector="li.member",
    fields={
        "company_name": "h3.name",
        "city": "span.city",
        "website": "a.website@href",
        "phone": "a[href^='tel:']@href",
        "email": "a[href^='mailto:']@href",
    },
    next_page_selector="a.next@href",
    jitter=(0, 0),
)


class FakeScraper(GenericChamberScraper):
    def __init__(self, *args, pages, fail_on=None, **kwargs):
        super().__init__(*args, respect_robots=False, **kwargs)
        self.pages, self.fail_on, self.fetched = pages, fail_on, []

    def fetch_page(self, url):
        if url == self.fail_on:
            raise FetchError("boom")
        self.fetched.append(url)
        return self.pages[url]


PAGES = {"https://example.org/members?page=1": PAGE1, "https://example.org/members?page=2": PAGE2}


def test_company_requires_name_and_normalizes_fields():
    c = Company.from_raw(
        {"company_name": " A \n B ", "website": "a.example", "email": "MAILTO:X@Y.example", "phone": "12"},
        {"country": "DE", "source_organization": "S"},
    )
    assert (c.company_name, c.website, c.email, c.phone) == ("A B", "https://a.example", "x@y.example", None)
    with pytest.raises(ValidationError):
        Company.from_raw({"company_name": ""}, {"country": "DE", "source_organization": "S"})


def test_run_parses_paginates_dedupes_and_writes_csv(tmp_path):
    with Storage(tmp_path) as st:
        stats = FakeScraper(st, CONFIG, pages=PAGES).run()
        assert (stats.pages, stats.parsed, stats.invalid, stats.saved) == (2, 4, 1, 3)
        assert stats.stopped_reason == "completed"
        assert st.get_resume_url("Test Assoc") is None
    rows = list(csv.DictReader(next(tmp_path.glob("chambers_*.csv")).open(encoding="utf-8-sig")))
    acme = next(r for r in rows if r["company_name"] == "Acme GmbH")
    assert acme["website"] == "https://www.acme.example" and acme["email"] == "info@acme.example"
    assert acme["phone"] == "+49 221 123456" and acme["city"] == "Koeln"
    assert len(rows) == 3


def test_failure_keeps_data_and_resume_continues(tmp_path):
    page2 = "https://example.org/members?page=2"
    with Storage(tmp_path) as st:
        stats = FakeScraper(st, CONFIG, pages=PAGES, fail_on=page2).run()
        assert stats.stopped_reason.startswith("fetch failed") and stats.saved == 2
        assert st.get_resume_url("Test Assoc") == page2
        scraper = FakeScraper(st, CONFIG, pages=PAGES, resume=True)
        stats = scraper.run()
        assert scraper.fetched == [page2] and stats.stopped_reason == "completed"
        assert stats.saved == 1
