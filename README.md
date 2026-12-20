# Holmes Collection — Atari 8-bit disk catalog

A read-only preservation and discovery project for the [Holmes Atari archive](https://langesite.com/Holmes/index.html), hosted by Bill Lange. The project creates searchable metadata without modifying or copying original disk images into GitHub.

## Browse the catalog

GitHub Pages: [billlange1968.github.io/pd-atari-catalog/](https://billlange1968.github.io/pd-atari-catalog/)

Search by disk name, archive folder, individual filename, filesystem, DOS evidence or file type. Combine filters for collection, format, filesystem, file type and analysis status. Choose a disk to view its directory, size, geometry, SHA-256, evidence, warnings and link back to its original location. Export filtered disk records to CSV.

## Current scope

The initial catalog inventories **all 13,724 distinct links to recognized disk-image containers** discovered in the public index on December 20, 2026. It is deliberately a **pilot**, not a full transcription: **52 images attempted; 32 indexed, 6 partially indexed, 14 unrecognized; 459 file entries cataloged; 12,705 pending and 967 unsupported containers.** Run the scanner to expand coverage.

The catalog includes ATR, XFD, DCM, ATX, PRO and their gzip-wrapped variants. Ordinary standalone BAS files, COM files, ZIP/ARC archives and disk images nested inside arbitrary archives are not inventoried in this release.

| Capability | First release |
|---|---|
| ATR, common XFD geometries, gzip-wrapped ATR/XFD | Supported; validates geometry |
| Atari DOS 2.x, DOS 2.5 enhanced density | Reads standard directories and file chains |
| MyDOS-compatible | Reads supported directory structures and wide sector links, including subdirectories |
| SpartaDOS-compatible | Reads common sector maps, directories and subdirectories |
| Exact installed DOS version | Evidence only; may be unknown |
| DOS 3, DOS 4, DOS XE, OSS OS/A+ 4, custom boot disks | Not decoded |
| DCM, ATX, PRO | Inventoried; decoder not implemented |
| File type | Content signatures first; filename heuristics clearly marked, unknown permitted |
| Deleted files / copy-protected data recovery | Not attempted |

A compatible filesystem is **not** a guarantee of the specific DOS that booted it. Many data disks do not include an operating system. DOS version strings found inside system files are evidence, not verified identities; they can be inherited from earlier DOS releases. A SpartaDOS boot filename is a useful clue, not proof of the version. Later releases should add curated, verified DOS boot and system-file fingerprints.

File language cannot always be recovered from compiled machine code. The analyzer identifies Atari BASIC SAVE-format pointer structures, Atari segmented binary files, recognizable BASIC listings, ACTION! and 6502 assembly source patterns, text with ASCII or ATASCII line endings, and some archive signatures. Filename extensions supply low-confidence classifications if content inspection is inconclusive. Some editor-specific, tokenized or compressed source formats may remain unknown.

## Run the scanner locally

Requires Python 3.10 or later, Internet access, and no additional Python packages.

```bash
git clone https://github.com/billlange1968/pd-atari-catalog.git
cd pd-atari-catalog

# Verify the included unit tests.
python -m unittest -v test_analyzer.py

# Build the inventory without downloading disk images.
python build_catalog.py --inventory-only

# Process another 100 supported disk images.
python build_catalog.py --limit 100 --workers 4

# Continue from where the previous run stopped; no limit = scan all remaining supported images.
python build_catalog.py --workers 4

# Analyze a focused group first.
python build_catalog.py --match 'Programming/Action!|Disk Operating Systems' --workers 4

# Retry any previous failed downloads or parse errors.
python build_catalog.py --retry-errors --limit 100
```

The scanner uses a local SQLite checkpoint, commits each finished analysis, and publishes catalog.json atomically. It also seeds its checkpoint from the committed catalog when cloning on another computer, provided the analyzer version matches. Original disk bytes are held in memory, not saved by the scanner. Ctrl+C publishes completed results; in-flight reads may finish but can be repeated safely. Use `--refresh` only when intentionally discarding cached results and rereading images.

The collector follows the public HTML index and issues only read requests to the existing archive. It defaults to 4 workers (1–8 allowed) and retries errors. A full scan can take substantial time, bandwidth and AWS/CloudFront charges depending on the hosting configuration. Run short batches before executing a full scan. If the archive changes, an inventory-only run refreshes the URL inventory, but does **not** automatically detect modifications to existing objects; use refresh or add ETag tracking in a future version.

The output is a metadata-only JSON file. To publish newly analyzed records:

```bash
git add catalog.json
git commit -m "Update Holmes disk catalog"
git push
```

Do not commit the SQLite checkpoint or the original disk images.

## Preview the website

```bash
python -m http.server 8000
```

Open [http://localhost:8000](http://localhost:8000). The website is static and does not require an API, database server or cross-origin disk access. GitHub Pages should publish from the default branch, root folder, using Settings → Pages → Deploy from a branch → main → / (root). GitHub Pages may need a few minutes to deploy.

## Repository structure

| File | Purpose |
|---|---|
| `index.html` | Search interface and disk details |
| `style.css` | Responsive catalog design |
| `app.js` | Local search, filters, pagination, directory view, CSV |
| `analyzer.py` | Read-only disk readers and file classification |
| `build_catalog.py` | Public HTML inventory, download, checkpoint, JSON export |
| `catalog.json` | Inventory and the actual pilot results |
| `test_analyzer.py` | Synthetic fixture tests |

## Proposed development milestones

1. Expand ATR/XFD scan and audit false DOS/file-type classifications.
2. Build a verified DOS fingerprint registry (DOS 2.0S, 2.5, MyDOS, SmartDOS, SpartaDOS, etc.) and add unit fixtures from redistributable examples.
3. Add DOS 3, DOS 4, DOS XE and OS/A+ filesystem parsers.
4. Implement DCM/ATX/PRO reading and protected/custom boot disk detection.
5. Add source listings for material that permits redistribution, duplicate grouping by SHA-256 and richer file types.
6. Add a shardable search index if the fully populated JSON grows too large for responsive browser search or GitHub file limits.

## Technical references

- [Atari System Reference Manual — DOS disk structures](https://www.atarionline.pl/biblioteka/materialy_ksiazkowe/Atari%20System%20Reference%20Manual.pdf)
- [Disk formats explained — DOS 2.x, DOS 2.5, MyDOS, SpartaDOS](https://atari.fox-1.nl/disk-formats-explained/)
- [SpartaDOS X Reference Manual, chapter 7](https://www.atarimania.com/documents/SpartaDOS-X-Reference-Manual.pdf)
- [Altirra BASIC manual — SAVE file structure](https://www.seriouscomputerist.atariverse.com/media/pdf/manual/Altirra%20BASIC%20-%20Manual%20%282018-08-12%29.pdf)

The project publishes metadata and links to the existing archive, not copied program contents. A filename or collection name is not proof that an individual program is public domain. Software rights remain with their respective holders.
