"""Download and parse 13F-HR filings from SEC EDGAR, and map CUSIPs to tickers."""

import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass

import pandas as pd
import requests

SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik:0>10}.json"
FILING_INDEX_URL = "https://www.sec.gov/Archives/edgar/data/{cik}/{accession}/index.json"
FILING_FILE_URL = "https://www.sec.gov/Archives/edgar/data/{cik}/{accession}/{filename}"
OPENFIGI_URL = "https://api.openfigi.com/v3/mapping"

# OpenFIGI's anonymous tier allows 25 requests per minute with 10 jobs per request.
OPENFIGI_BATCH_SIZE = 10
OPENFIGI_PAUSE_SECONDS = 2.5


@dataclass(frozen=True)
class FilingRef:
    """Identifies one 13F filing on EDGAR."""

    cik: str
    filer_name: str
    accession: str
    filing_date: str
    report_date: str

    @property
    def url(self) -> str:
        """Human-readable EDGAR index page for the filing."""
        return (
            f"https://www.sec.gov/Archives/edgar/data/{self.cik}/"
            f"{self.accession.replace('-', '')}/{self.accession}-index.htm"
        )


def edgar_session(user_agent: str) -> requests.Session:
    """Return a requests session carrying the User-Agent that SEC EDGAR requires."""
    if not user_agent or "@" not in user_agent:
        raise ValueError(
            "SEC EDGAR needs a User-Agent of the form 'Name email@example.com'. "
            "Set EDGAR_USER_AGENT in your .env file (see .env.example)."
        )
    session = requests.Session()
    session.headers.update({"User-Agent": user_agent, "Accept-Encoding": "gzip, deflate"})
    return session


def find_latest_13f(cik: str, session: requests.Session) -> FilingRef:
    """Return the most recent original 13F-HR filing for a filer.

    Amendments (13F-HR/A) are skipped because they often contain only a subset of
    positions, e.g. holdings previously withheld under confidential treatment.
    """
    cik = str(int(cik))
    response = session.get(SUBMISSIONS_URL.format(cik=cik), timeout=30)
    response.raise_for_status()
    submissions = response.json()
    recent = submissions["filings"]["recent"]

    candidates = [
        FilingRef(cik, submissions["name"], accession, filed, period)
        for form, accession, filed, period in zip(
            recent["form"], recent["accessionNumber"], recent["filingDate"], recent["reportDate"]
        )
        if form == "13F-HR"
    ]
    if not candidates:
        raise LookupError(f"No 13F-HR filings found for CIK {cik}.")
    return max(candidates, key=lambda filing: (filing.report_date, filing.filing_date))


def fetch_information_table(filing: FilingRef, session: requests.Session) -> bytes:
    """Download the information-table XML (the list of holdings) for a 13F filing."""
    folder = filing.accession.replace("-", "")
    index_url = FILING_INDEX_URL.format(cik=filing.cik, accession=folder)
    response = session.get(index_url, timeout=30)
    response.raise_for_status()
    filenames = [item["name"] for item in response.json()["directory"]["item"]]

    # The information table has no fixed filename; it is the XML file that isn't the cover page.
    xml_files = [name for name in filenames if name.lower().endswith(".xml")]
    for filename in sorted(xml_files, key=lambda name: name.lower() == "primary_doc.xml"):
        file_url = FILING_FILE_URL.format(cik=filing.cik, accession=folder, filename=filename)
        content = session.get(file_url, timeout=60)
        content.raise_for_status()
        if b"infoTable" in content.content:
            return content.content
    raise LookupError(f"No information table found in filing {filing.accession}.")


def _local_name(tag: str) -> str:
    """Strip the XML namespace from an element tag."""
    return tag.rsplit("}", 1)[-1]


def _child_text(element: ET.Element, name: str) -> str:
    """Return the text of the first descendant with the given local name, or ''."""
    for child in element.iter():
        if _local_name(child.tag) == name:
            return (child.text or "").strip()
    return ""


def parse_information_table(xml_bytes: bytes) -> pd.DataFrame:
    """Parse a 13F information table into one row per CUSIP.

    Large filers report the same security on several lines (one per manager or
    voting arrangement), so share counts are summed per CUSIP. Option positions
    (putCall) and principal-amount rows (bonds) are excluded because the engine
    models equity shares only.
    """
    root = ET.fromstring(xml_bytes)
    rows = []
    for entry in root.iter():
        if _local_name(entry.tag) != "infoTable":
            continue
        if _child_text(entry, "putCall") or _child_text(entry, "sshPrnamtType") != "SH":
            continue
        rows.append(
            {
                "cusip": _child_text(entry, "cusip").upper(),
                "issuer": _child_text(entry, "nameOfIssuer"),
                "title_of_class": _child_text(entry, "titleOfClass"),
                "reported_value_usd": float(_child_text(entry, "value") or 0),
                "shares": float(_child_text(entry, "sshPrnamt") or 0),
            }
        )
    if not rows:
        raise ValueError("Information table contained no share positions.")

    holdings = (
        pd.DataFrame(rows)
        .groupby("cusip", as_index=False)
        .agg(
            issuer=("issuer", "first"),
            title_of_class=("title_of_class", "first"),
            reported_value_usd=("reported_value_usd", "sum"),
            shares=("shares", "sum"),
        )
    )
    return holdings.sort_values("reported_value_usd", ascending=False, ignore_index=True)


def normalize_ticker(raw_ticker: str) -> str:
    """Convert exchange share-class notation (LEN/B, BRK.B) to Yahoo's (LEN-B, BRK-B)."""
    return raw_ticker.strip().upper().replace("/", "-").replace(".", "-").replace(" ", "-")


def figi_id_type(cusip: str) -> str:
    """OpenFIGI identifier type: CINS for foreign issuers (first character a letter), else CUSIP."""
    return "ID_CINS" if cusip[:1].isalpha() else "ID_CUSIP"


def map_cusips_to_tickers(cusips: list[str], session: requests.Session | None = None) -> dict[str, str]:
    """Map CUSIPs to US tickers with the OpenFIGI API.

    CUSIPs that OpenFIGI cannot resolve are left out of the result; the caller
    decides whether to fall back to manual overrides or drop the position.
    """
    session = session or requests.Session()
    mapping: dict[str, str] = {}
    for batch_start in range(0, len(cusips), OPENFIGI_BATCH_SIZE):
        batch = cusips[batch_start : batch_start + OPENFIGI_BATCH_SIZE]
        jobs = [{"idType": figi_id_type(cusip), "idValue": cusip, "exchCode": "US"} for cusip in batch]
        response = _post_with_retry(session, jobs)
        for cusip, result in zip(batch, response):
            matches = result.get("data") or []
            common = [m for m in matches if m.get("securityType2") == "Common Stock"] or matches
            if common and common[0].get("ticker"):
                mapping[cusip] = normalize_ticker(common[0]["ticker"])
        if batch_start + OPENFIGI_BATCH_SIZE < len(cusips):
            time.sleep(OPENFIGI_PAUSE_SECONDS)
    return mapping


def _post_with_retry(session: requests.Session, jobs: list[dict], attempts: int = 4) -> list[dict]:
    """POST a batch of mapping jobs to OpenFIGI, backing off when rate-limited."""
    for attempt in range(attempts):
        response = session.post(OPENFIGI_URL, json=jobs, timeout=30)
        if response.status_code == 429:
            time.sleep(15 * (attempt + 1))
            continue
        response.raise_for_status()
        return response.json()
    raise RuntimeError("OpenFIGI rate limit not cleared after retries.")
