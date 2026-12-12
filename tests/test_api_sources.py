import pytest
import requests

from registry_kit.chambers import Storage
from registry_kit.chambers.companies_house import CompaniesHouseSource
from registry_kit.chambers.insee_sirene import InseeSireneSource


class Resp:
    def __init__(self, payload, status=200):
        self._p, self.status_code = payload, status

    def json(self):
        return self._p

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"{self.status_code}")


class FakeSession:
    def __init__(self, responses):
        self.responses, self.calls = list(responses), []

    def get(self, url, **kw):
        self.calls.append(kw)
        return self.responses.pop(0)

    def close(self):
        pass


def ch_item(name, city="London", sic=("46150",)):
    return {"company_name": name, "sic_codes": list(sic), "registered_office_address": {"locality": city}}


def test_companies_house_paginates_and_maps(tmp_path):
    pages = [
        Resp({"hits": 3, "items": [ch_item("Apex Ltd"), ch_item("Beacon Ltd", "Leeds")]}),
        Resp({"hits": 3, "items": [ch_item("Crest Ltd")]}),
    ]
    sess = FakeSession(pages)
    with Storage(tmp_path) as st:
        src = CompaniesHouseSource(st, sic_codes=["46150"], api_key="k", session=sess, min_interval=0)
        stats = src.run()
    assert (stats.pages, stats.saved, stats.stopped_reason) == (2, 3, "completed")
    assert sess.calls[0]["params"]["start_index"] == 0
    assert sess.calls[1]["params"]["start_index"] == 2


def test_companies_house_requires_key(tmp_path, monkeypatch):
    monkeypatch.delenv("COMPANIES_HOUSE_API_KEY", raising=False)
    with Storage(tmp_path) as st, pytest.raises(ValueError):
        CompaniesHouseSource(st, sic_codes=["46150"])


def test_insee_cursor_pagination_and_name_fallback(tmp_path):
    def etab(legal, city):
        return {
            "uniteLegale": legal,
            "adresseEtablissement": {"libelleCommuneEtablissement": city},
            "periodesEtablissement": [{"activitePrincipaleEtablissement": "46.15Z"}],
        }

    pages = [
        Resp({"header": {"curseur": "*", "curseurSuivant": "AAA"}, "etablissements": [etab({"denominationUniteLegale": "ACME SAS"}, "LYON")]}),
        Resp({"header": {"curseur": "AAA", "curseurSuivant": "AAA"}, "etablissements": [etab({"denominationUniteLegale": "ZED SARL"}, "PARIS")]}),
    ]
    sess = FakeSession(pages)
    with Storage(tmp_path) as st:
        src = InseeSireneSource(st, naf_codes=["46.15Z"], api_key="t", session=sess, min_interval=0)
        stats = src.run()
    assert (stats.pages, stats.saved) == (2, 2)
    assert sess.calls[1]["params"]["curseur"] == "AAA"


def test_api_failure_saves_progress_and_resumes(tmp_path):
    ok = Resp({"hits": 4, "items": [ch_item("A"), ch_item("B")]})
    with Storage(tmp_path) as st:
        sess = FakeSession([ok, Resp({}, status=500)])
        src = CompaniesHouseSource(st, sic_codes=["46150"], api_key="k", session=sess, min_interval=0)
        stats = src.run()
        assert stats.stopped_reason.startswith("fetch failed") and stats.saved == 2
        sess2 = FakeSession([Resp({"hits": 4, "items": [ch_item("C"), ch_item("D")]})])
        src2 = CompaniesHouseSource(st, sic_codes=["46150"], api_key="k", session=sess2, min_interval=0, resume=True)
        stats2 = src2.run()
    assert sess2.calls[0]["params"]["start_index"] == 2
    assert stats2.saved == 2 and stats2.stopped_reason == "completed"
