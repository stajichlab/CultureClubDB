"""Fetch strain records from CBS (Westerdijk Institute, https://wi.knaw.nl/fungal_table) in polite batches -> .xlsx files.

This is the official CBS route (owner decision, 2026-12-14). It queries the web services API behind the CBS search
(SearchForSummaryGrid and ExportForSummaryGrid) with an identifying user agent, a delay of at least 10 s (robots.txt Crawl-Delay)
and batches of 1000. It does not copy the app's own headers. Exports are saved as
CBS_<organism>_report_<start:05d>_<end:05d>.xlsx and can be resumed at any time.

After downloading, process the files into collections/cbs/cbs_filamentous.csv with:
    python -m cultureclubdb.scrape cbs_process_downloads --table <out_dir>/*.xlsx --out collections/cbs/cbs_filamentous.csv
"""
import argparse
import json
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

BASE_SEARCH = "https://webservices.bio-aware.com/cbsdatabase/api/Search/SearchForSummaryGrid"
BASE_EXPORT = "https://webservices.bio-aware.com/cbsdatabase/api/Export/ExportForSummaryGrid"

DEFAULT_TABLE_KEY = "14682616000000011"
DEFAULT_TEMPLATE_ID = 901  # CBS strains excel list
DEFAULT_WEBSITE_ID = "88"
DEFAULT_ORGANISM = "Filamentous fungi"
DEFAULT_BATCH_SIZE = 1000
DEFAULT_DELAY = 10.0          # robots.txt Crawl-Delay for wi.knaw.nl; never lower than this
MIN_DELAY = 10.0
USER_AGENT = "CultureClubDB-research/0.1 (+https://github.com/stajichlab/CultureClubDB)"


def make_headers(website_id=DEFAULT_WEBSITE_ID, user_agent=USER_AGENT):
    """Identifying headers plus the site id the API requires (HTTP 400 without it).

    The app's Origin and Referer headers are not copied.
    """
    return {
        "User-Agent": user_agent,
        "Content-Type": "application/json",
        "Accept": "application/json, text/plain, */*",
        "websiteid": website_id,
    }


# StateIndex of the "Type of organism" option in the CBS search. The API returns records for the
# index, not the label: index 1 is Filamentous fungi (50,935), index 2 is Yeast (10,504), checked 2026-12-14.
ORGANISM_STATE_INDEX = {"Filamentous fungi": 1, "Yeast": 2}


def organism_slug(organism):
    """'Filamentous fungi' -> 'filamentous_fungi', 'Yeast' -> 'yeast': keeps the two organisms' batch files apart."""
    return re.sub(r"[^a-z0-9]+", "_", organism.lower()).strip("_")


def build_search_payload(organism=DEFAULT_ORGANISM, start=0, length=DEFAULT_BATCH_SIZE, table_key=DEFAULT_TABLE_KEY):
    """Build the JSON payload for SearchForSummaryGrid."""
    return {
        "TableKey": table_key,
        "Fields": ["-100"],
        "iDisplayLength": length,
        "iDisplayStart": start,
        "ListOfConditionEntity": [
            {
                "Index": 3,
                "FieldKey": "14682616000001122",
                "NotOfCondition": False,
                "OperatorOfCondition": "And",
                "OperatorOfConditionUserName": "",
                "OperatorOfField": "=",
                "OperatorOfFieldUserName": "=",
                "FieldName": "Type of organism",
                "Value": organism,
                "StateIndex": ORGANISM_STATE_INDEX.get(organism, 1),
            },
            {
                "Index": 4,
                "FieldKey": "-101",
                "NotOfCondition": True,
                "OperatorOfCondition": "And",
                "OperatorOfConditionUserName": "",
                "OperatorOfField": "≠",
                "OperatorOfFieldUserName": "≠",
                "FieldName": "Record Id",
                "Value": "0",
            },
        ],
        "ListOfOrderEntity": [
            {"FieldKey": "-101", "FieldName": "Record Id", "FieldType": -101, "OperatorOfCondition": "desc"}
        ],
        "ComplexQuery": "( Q3 ) And ( Q4 )",
        "SortColumn": None,
        "SortDirection": None,
        "LoadOwnerRecord": False,
    }


def build_export_payload(record_ids, template_id=DEFAULT_TEMPLATE_ID, table_key=DEFAULT_TABLE_KEY):
    """Build the JSON payload for ExportForSummaryGrid."""
    return {
        "TemplateId": template_id,
        "MaxRecordCount": len(record_ids),
        "RecordIdList": record_ids,
        "TableKey": table_key,
    }


def post_json(url, payload, headers, timeout=60):
    """POST JSON data and return decoded response dictionary."""
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        err_msg = e.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"HTTP {e.code} from {url}: {err_msg}") from e


def download_file(url, dest_path, user_agent=USER_AGENT, timeout=60):
    """Download a remote file directly to a destination path."""
    dest_path = Path(dest_path)
    req = urllib.request.Request(url, headers={"User-Agent": user_agent})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        content = resp.read()
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    # Write to a temporary file first, then atomically rename
    tmp_path = dest_path.with_suffix(dest_path.suffix + ".tmp")
    tmp_path.write_bytes(content)
    tmp_path.replace(dest_path)


def fetch_batches(out_dir, batch_size=DEFAULT_BATCH_SIZE, delay=DEFAULT_DELAY, organism=DEFAULT_ORGANISM,
                  limit=None, offset=0, dry_run=False, log=print):
    """Fetch search records in batches and download each exported Excel file.

    Returns the total number of new files downloaded.
    """
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    headers = make_headers()

    # Initial probe to get total record count
    log(f"Probing database for Type of organism = '{organism}'...")
    probe_payload = build_search_payload(organism=organism, start=0, length=1)
    init_res = post_json(BASE_SEARCH, probe_payload, headers=headers)
    if not init_res.get("Success"):
        raise RuntimeError(f"Database probe failed: {init_res.get('Message') or 'unknown error'}")

    total_count = init_res.get("Data", {}).get("TotalCount", 0)
    log(f"Found {total_count} matching records in collection.")
    if total_count == 0:
        return 0

    end_offset = total_count
    if limit is not None:
        end_offset = min(offset + limit, total_count)

    downloaded = 0
    for start in range(offset, end_offset, batch_size):
        chunk_len = min(batch_size, end_offset - start)
        batch_file = out_dir / f"CBS_{organism_slug(organism)}_report_{start:05d}_{start + chunk_len:05d}.xlsx"

        # Checkpoint: skip if already downloaded and valid size (> 1KB)
        if batch_file.exists() and batch_file.stat().st_size > 1000:
            log(f"[{start}/{end_offset}] Already downloaded: {batch_file.name} ({batch_file.stat().st_size} bytes)")
            continue

        if dry_run:
            log(f"[{start}/{end_offset}] Dry run: would fetch {chunk_len} records -> {batch_file.name}")
            continue

        log(f"[{start}/{end_offset}] Querying {chunk_len} record IDs from database...")
        search_payload = build_search_payload(organism=organism, start=start, length=chunk_len)
        search_res = post_json(BASE_SEARCH, search_payload, headers=headers)
        records = search_res.get("Data", {}).get("RecordEntityList", [])
        if not records:
            log(f"[{start}/{end_offset}] No records returned in chunk, stopping.")
            break

        record_ids = [r["Id"] for r in records]
        log(f"[{start}/{end_offset}] Requesting export for {len(record_ids)} records...")
        export_payload = build_export_payload(record_ids)
        export_res = post_json(BASE_EXPORT, export_payload, headers=headers)
        if not export_res.get("Success"):
            raise RuntimeError(f"Export failed at offset {start}: {export_res.get('Message') or 'unknown error'}")

        file_url = export_res.get("Data", {}).get("FileUrl")
        if not file_url:
            raise RuntimeError(f"Export response missing FileUrl at offset {start}: {export_res}")

        log(f"[{start}/{end_offset}] Downloading {file_url} -> {batch_file.name}")
        download_file(file_url, batch_file)
        downloaded += 1

        # Polite wait before next batch (skip delay after final chunk)
        if start + chunk_len < end_offset and delay > 0:
            log(f"Waiting {delay:.1f}s before next batch...")
            time.sleep(delay)

    log(f"Finished. Downloaded {downloaded} new batch file(s) into {out_dir}")
    return downloaded


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out-dir", required=True, help="directory to store downloaded CBS_report_*.xlsx files")
    ap.add_argument("--batch-size", type=int, default=DEFAULT_BATCH_SIZE, help=f"records per export batch (default: {DEFAULT_BATCH_SIZE})")
    ap.add_argument("--delay", type=float, default=DEFAULT_DELAY, help=f"polite delay in seconds between exports (default and minimum: {DEFAULT_DELAY:g})")
    ap.add_argument("--organism", default=DEFAULT_ORGANISM, help=f"type of organism filter (default: '{DEFAULT_ORGANISM}')")
    ap.add_argument("--offset", type=int, default=0, help="starting record offset (default: 0)")
    ap.add_argument("--limit", type=int, default=None, help="maximum total records to fetch (default: all)")
    ap.add_argument("--dry-run", action="store_true", help="probe database and list planned batches without downloading")

    a = ap.parse_args(argv)
    if a.delay < MIN_DELAY:
        print(f"--delay must be at least {MIN_DELAY:g} s (robots.txt Crawl-Delay for this site)", file=sys.stderr)
        return 2
    try:
        fetch_batches(
            out_dir=a.out_dir,
            batch_size=a.batch_size,
            delay=a.delay,
            organism=a.organism,
            limit=a.limit,
            offset=a.offset,
            dry_run=a.dry_run,
        )
        return 0
    except Exception as e:
        print(f"Error fetching CBS records: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
