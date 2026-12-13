import httpx
import pytest
from pydantic import ValidationError

from registry_kit.adapters.france import parse_company as parse_fr
from registry_kit.adapters.norway import parse_unit as parse_no
from registry_kit.adapters.us_connecticut import parse_row as parse_ct
from registry_kit.extraction.contacts import clean_email, clean_phone
from registry_kit.extraction.extract import extract_contacts
from registry_kit.extraction.fetch import PoliteFetcher
from registry_kit.extraction.finalize import normalize_row
from registry_kit.extraction.grounding import quote_in_text
from registry_kit.schema import SECTORS, CompanyRecord

BASE = {
    "company_name": "Acme Bau GmbH",
    "sector": SECTORS[0],
    "country": "DE",
    "source_name": "Handelsregister",
    "source_url": "https://example.org/x",
    "fetched_at": "2026-10-07",
}


def test_schema_enforces_evidence_and_scope():
    with pytest.raises(ValidationError):
        CompanyRecord(**{**BASE, "email": "info@acme.example"})
    with pytest.raises(ValidationError):
        CompanyRecord(**{**BASE, "country": "XX"})
    rec = CompanyRecord(**{**BASE, "email": "info@acme.example", "evidence": {"email": "info@acme.example"}})
    assert rec.email == "info@acme.example"


def test_grounding_and_contact_extraction():
    html = """
    <html><body>
      <a href="mailto:sales@acme.example">sales@acme.example</a>
      <a href="mailto:john.doe@acme.example">john</a>
      <p>Tel: +49 30 1234567</p>
    </body></html>
    """
    out = extract_contacts(html, "acme.example", "DE")
    assert [e[0] for e in out.emails] == ["sales@acme.example"]
    assert [p[0] for p in out.fixed] == ["+49301234567"]
    assert quote_in_text("Sales@Acme.Example", "Contact:   sales@acme.example\n")


def test_finalize_drops_freemail_and_personal_emails():
    assert normalize_row({"country": "NO", "email": "post@example.no"})["email"] == "post@example.no"
    assert normalize_row({"country": "NO", "email": "info@gmail.com"})["_dropped"] == ["email_freemail"]
    assert normalize_row({"country": "NO", "email": "john.doe@example.no"})["_dropped"] == ["email_personal"]
    assert clean_email(" Info@Example.DE ") == "info@example.de"
    assert clean_phone("+49 30 1234567", "DE") == "+49301234567"


def test_adapters_filter_shells_and_non_company_entities():
    fr = parse_fr({
        "siren": "123456789",
        "nom_complet": "ATELIER EXEMPLE SAS",
        "activite_principale": "46.73A",
        "etat_administratif": "A",
        "statut_diffusion": "O",
        "siege": {"adresse": "10 Rue Exemple, 69000 Lyon", "site_internet": None},
    })
    assert fr and fr.legal_id == "123456789"
    assert parse_no({"navn": "ALPHA HOLDING AS", "organisasjonsnummer": "987654321", "antallAnsatte": 0}) is None
    assert parse_ct({
        "status": "Active",
        "business_type": "LLC",
        "name": "John Smith LLC",
        "accountnumber": "00123",
        "naics_code": "238110",
    }) is None


def test_polite_fetcher_uses_disk_cache(tmp_path):
    class FakeClient:
        def __init__(self):
            self.calls = 0

        def get(self, url, **kw):
            self.calls += 1
            if url.endswith("/robots.txt"):
                return httpx.Response(404, request=httpx.Request("GET", url))
            return httpx.Response(200, text="<html>ok</html>", headers={"content-type": "text/html"}, request=httpx.Request("GET", url))

    f = PoliteFetcher(cache_dir=tmp_path)
    f._client = FakeClient()
    f._wait = lambda host: None
    assert f.get_html("https://example.org/")[1] == "<html>ok</html>"
    calls = f._client.calls
    assert f.get_html("https://example.org/")[1] == "<html>ok</html>"
    assert f._client.calls == calls
