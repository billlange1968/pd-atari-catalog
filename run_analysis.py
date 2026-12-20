#!/usr/bin/env python3
"""Run owner-initiated Holmes analysis in bounded batches and checkpoint each batch.

Uses the existing read-only disk analyzer. The only committed output is catalog.json.
All published records contain metadata, never extracted file contents.
"""
from __future__ import annotations

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import time

from analyzer import ANALYZER_VERSION
from build_catalog import SOURCE, SUPPORTED, fetch, inventory, placeholder, work

CATALOG = Path("catalog.json")
CHUNK_SIZE = 100
MAX_CATALOG_BYTES = 95_000_000
# Start no new chunks past 4h40m, leaving time for retries and deployment.
SCAN_BUDGET_SECONDS = 4 * 3600 + 40 * 60
MODES = ("pending", "retry-errors", "rescan-match", "inventory-only", "publish-only")
LIMITS = ("1", "100", "500", "1000", "all")


def merge_inventory(items, prior):
    """Preserve completed metadata, refreshing paths and exact source URLs."""
    if prior.get("schema") != 1:
        raise ValueError("Unexpected catalog schema")
    if prior.get("analyzer_version") != ANALYZER_VERSION:
        raise ValueError("Analyzer version changed; review and migrate the old catalog first.")
    old = {disk["id"]: disk for disk in prior["disks"]}
    if len(items) < 0.90 * len(old):
        raise ValueError("New inventory is more than 10% smaller; refusing to remove records.")
    records = []
    for item in items:
        record = old.get(item["id"])
        records.append({**record, **item} if record is not None else placeholder(item))
    return records


def select_targets(records, mode, path_filter, limit):
    if mode not in MODES:
        raise ValueError("Unknown scan mode")
    if limit not in LIMITS:
        raise ValueError("Unknown batch size")
    fragment = path_filter.strip().casefold()
    if mode == "rescan-match" and not fragment:
        raise ValueError("Re-scan requires a disk filename or folder path.")
    if mode in ("inventory-only", "publish-only"):
        return []
    targets = []
    for disk in records:
        if disk["format"] not in SUPPORTED or (fragment and fragment not in disk["path"].casefold()):
            continue
        status = disk.get("status")
        if (mode == "pending" and status == "pending"
                or mode == "retry-errors" and status == "error"
                or mode == "rescan-match"):
            targets.append(disk)
    return targets if limit == "all" else targets[:int(limit)]


def make_document(records, link_count):
    return {
        "schema": 1, "analyzer_version": ANALYZER_VERSION,
        "source": SOURCE, "generated_at": datetime.now(timezone.utc).isoformat(),
        "archive_file_links": link_count,
        "summary": {
            "disks": len(records),
            "statuses": dict(Counter(d["status"] for d in records)),
            "files": sum(len(d.get("files", [])) for d in records),
        }, "disks": records,
    }


def checkpoint(records, link_count, attempted, *, commit):
    doc = make_document(records, link_count)
    data = json.dumps(doc, ensure_ascii=True, separators=(",", ":")).encode("utf-8")
    if len(data) > MAX_CATALOG_BYTES:
        raise RuntimeError("Catalog nearing GitHub file-size limit. Shard the catalog before continuing.")
    tmp = CATALOG.with_suffix(".json.tmp")
    tmp.write_bytes(data)
    os.replace(tmp, CATALOG)
    if commit:
        subprocess.run(["git", "add", "--", str(CATALOG)], check=True)
        changed = subprocess.run(["git", "diff", "--cached", "--quiet", "--", str(CATALOG)])
        if changed.returncode == 1:
            subprocess.run(["git", "commit", "-m", f"Checkpoint Holmes analysis ({attempted} attempted in run)", "--", str(CATALOG)], check=True)
            # No force push. A concurrent edit safely aborts rather than overwrites it.
            subprocess.run(["git", "push", "origin", "HEAD:refs/heads/main"], check=True)
        elif changed.returncode != 0:
            raise RuntimeError("Unable to inspect staged catalog changes")
    print("Checkpoint:", json.dumps(doc["summary"]), flush=True)
    return doc["summary"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=MODES, default="pending")
    parser.add_argument("--limit", choices=LIMITS, default="100")
    parser.add_argument("--path-filter", default="", help="Literal, case-insensitive filename or folder substring")
    parser.add_argument("--workers", type=int, choices=range(1, 5), default=4)
    parser.add_argument("--commit", action="store_true", help="Commit/push checkpoints to main")
    parser.add_argument("--index-file", type=Path, help="Use a saved HTML inventory for local testing")
    parser.add_argument("--dry-run", action="store_true", help="Plan targets without scanning or writing")
    args = parser.parse_args()
    if args.mode == "publish-only":
        print("Publish only: no archive requests or changes.", flush=True)
        return
    start = time.monotonic()
    prior = json.loads(CATALOG.read_text(encoding="utf-8"))
    html = args.index_file.read_text(errors="replace") if args.index_file else fetch(SOURCE, 64 * 1024 * 1024).decode("utf-8", errors="replace")
    items, link_count = inventory(html)
    if not items:
        raise RuntimeError("No supported inventory links discovered")
    records = merge_inventory(items, prior)
    targets = select_targets(records, args.mode, args.path_filter, args.limit)
    print(f"Mode: {args.mode}; {len(targets):,} selected from {len(records):,} images.", flush=True)
    if args.dry_run:
        print("Dry run: no disk downloads or changes.", flush=True)
        return
    if not targets:
        # Inventory-only refreshes links; no-target scans simply preserve the prior catalog.
        if args.mode == "inventory-only":
            checkpoint(records, link_count, 0, commit=args.commit)
        else:
            print("No matching targets; catalog unchanged.", flush=True)
        return
    attempted = 0
    for offset in range(0, len(targets), CHUNK_SIZE):
        if time.monotonic() - start > SCAN_BUDGET_SECONDS:
            print("Time budget reached; remaining images can be scanned in the next run.", flush=True)
            break
        chunk = targets[offset:offset + CHUNK_SIZE]
        counts = Counter()
        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            futures = {pool.submit(work, disk, 2): disk for disk in chunk}
            for future in as_completed(futures):
                disk = futures[future]
                result = future.result()
                # Replace analysis fields instead of retaining outdated findings.
                identity = {key: disk[key] for key in ("id", "path", "url", "format")}
                disk.clear()
                disk.update(identity, **result)
                counts[result["status"]] += 1
                attempted += 1
                if attempted % 25 == 0 or attempted == len(targets):
                    print(f"Progress: {attempted:,}/{len(targets):,} attempted.", flush=True)
        summary = checkpoint(records, link_count, attempted, commit=args.commit)
        if counts.get("error", 0) >= max(10, len(chunk) * 0.5):
            print("Many errors in this batch; stopping to avoid repeated archive requests. Review errors and retry later.", flush=True)
            break
    report = f"### Holmes analysis complete\n\n- Attempted: {attempted:,} of {len(targets):,} selected\n- Cataloged directory entries: {sum(len(d.get('files', [])) for d in records):,}\n- Pending supported images: {sum(d['status']=='pending' for d in records):,}\n"
    print(report, flush=True)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(report)


if __name__ == "__main__":
    main()
