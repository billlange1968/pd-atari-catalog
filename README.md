# Holmes Collection — Atari 8-bit disk catalog

A read-only preservation and discovery project for the [Holmes Atari archive](https://langesite.com/Holmes/index.html), hosted by Bill Lange. The project creates searchable metadata without modifying or copying original disk images into GitHub.

## Browse the catalog

GitHub Pages: [billlange1968.github.io/pd-atari-catalog/](https://billlange1968.github.io/pd-atari-catalog/)

Search by disk name, archive folder, individual filename, filesystem, DOS evidence or file type. Combine filters for collection, format, filesystem, file type and analysis status. Choose a disk to view its directory, size, geometry, SHA-256, evidence, warnings and link back to its original location. Export filtered disk records to CSV, or use **Unrecognized CSV** for the complete live unrecognized list including original URLs, SHA-256, disk geometry and blank manual-review columns.

## Current scope

The inventory originally contained 13,724 distinct disk-image links. The live catalog is authoritative for current counts. The first full pass attempted 12,757 supported images; 5,869 were unrecognized, 967 unsupported. Version 1.1 adds a resumable second pass without replacing existing metadata.

The catalog includes ATR, XFD, DCM, ATX, PRO and their gzip-wrapped variants. Ordinary standalone BAS files, COM files, ZIP/ARC archives and disk images nested inside arbitrary archives are not inventoried in this release.

| Capability | Current analyzer |
|---|---|
| ATR, common XFD geometries, gzip-wrapped ATR/XFD | Supported; validates geometry |
| Atari DOS 2.x, DOS 2.5 enhanced density | Reads standard directories and file chains |
| MyDOS-compatible | Reads supported directory structures and wide sector links, including subdirectories |
| SpartaDOS-compatible | Reads common sector maps, directories and subdirectories |
| Exact installed DOS version | Evidence only; may be unknown |
| Atari DOS 1 | Reads legacy 720-sector filesystem |
| Atari DOS 3 | Reads 720/1040-sector directory and block chains |
| Atari DOS 4 | Reads tested 720-sector mode 0x52; other modes remain unsupported |
| Atari DOS XE | Validates volume, root directory and file labels; subdirectories and other geometries require more testing |
| Custom boot disks | Conservative probable-boot classification; not emulator-tested |
| Zero-filled disks | Detect all-zero payloads; no general damage claim |
| OSS OS/A+ 4 | Not decoded |
| DCM, ATX, PRO | Inventoried; decoder not implemented |
| File type | Content signatures first; filename heuristics clearly marked, unknown permitted |
| Deleted files / copy-protected data recovery | Not attempted |

A compatible filesystem is **not** a guarantee of the specific DOS that booted it. Many data disks do not include an operating system. DOS version strings found inside system files are evidence, not verified identities; they can be inherited from earlier DOS releases. A SpartaDOS boot filename is a useful clue, not proof of the version. Later releases should add curated, verified DOS boot and system-file fingerprints.

File language cannot always be recovered from compiled machine code. The analyzer identifies Atari BASIC SAVE-format pointer structures, Atari segmented binary files, recognizable BASIC listings, ACTION! and 6502 assembly source patterns, text with ASCII or ATASCII line endings, and some archive signatures. Filename extensions supply low-confidence classifications if content inspection is inconclusive. Some editor-specific, tokenized or compressed source formats may remain unknown.

## Owner-only cloud analysis

The public GitHub Pages site has no scan controls. Sign in to GitHub as `billlange1968` and open **Actions → Analyze Holmes disks → Run workflow** on the repository. Keep the branch set to `main`.

- **pending** scans previously unanalyzed supported images.
- **retry-errors** retries only prior failed analyses.
- **reanalyze-unrecognized** revisits only old unrecognized results once per analyzer version, grouping identical previous SHA-256 + format. Batch size counts representative downloads, and a result is reused only if the representative still matches its old digest. Other URLs are presumed unchanged since their previous identical hash; use rescan-match to verify current bytes independently.
- **rescan-match** reanalyzes supported images that match the required filename or folder substring.
- **inventory-only** refreshes the list of available image links without downloading disk images.
- **publish-only** redeploys the current catalog without accessing the archive.

Choose 1, 100, 500, 1,000, or all matching images, and optionally enter a literal, case-insensitive path substring. The default is 100 images and four concurrent downloads. A new run resumes from the committed catalog; completed batches are committed in increments of at most 100 representative downloads. The workflow stops before launching another batch when its time budget is reached, or when a batch has many errors. If a run is interrupted, the next run can continue from the last committed checkpoint. Use **publish-only** if a cancelled or failed run saved checkpoints but did not redeploy.

On success, GitHub Pages is updated automatically. The workflow is limited to the owner account and the main branch; it rejects other actors and forked repositories. GitHub Actions logs and workflow source are public in this public repository, but visitors cannot dispatch the workflow. Do not add collaborators with write access if you want the Run workflow button to remain owner-only.

An all-remaining scan may take hours, incur archive bandwidth costs, and require more than one run. Unsupported images are not scanned.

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

Open [http://localhost:8000](http://localhost:8000). The website is static and does not require an API, database server or cross-origin disk access. GitHub Pages publishes via the repository’s custom GitHub Actions workflow (Settings → Pages → Source → GitHub Actions). Changes to the public site files or a successful owner-triggered analysis automatically deploy the latest catalog. GitHub Pages may need a few minutes to deploy.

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
| `run_analysis.py` | Cloud batch runner with durable Git checkpoints |
| `test_run_analysis.py` | Batch-control tests |
| `.github/workflows/analysis.yml` | Owner-only manual analysis and Pages deployment |

## Proposed development milestones

1. Reanalyze previous unrecognized ATR/XFD images; audit probable boot candidates in Altirra and verify DOS/file-type classifications.
2. Build a verified DOS fingerprint registry (DOS 2.0S, 2.5, MyDOS, SmartDOS, SpartaDOS, etc.) and add unit fixtures from redistributable examples.
3. Extend DOS 4 modes and DOS XE subdirectories; add OS/A+ and other filesystem parsers.
4. Implement DCM/ATX/PRO reading and protected/custom boot disk detection.
5. Add source listings for material that permits redistribution, duplicate grouping by SHA-256 and richer file types.
6. Add a shardable search index if the fully populated JSON grows too large for responsive browser search or GitHub file limits.

## Technical references

- [Atari System Reference Manual — DOS disk structures](https://www.atarionline.pl/biblioteka/materialy_ksiazkowe/Atari%20System%20Reference%20Manual.pdf)
- [Disk formats explained — DOS 2.x, DOS 2.5, MyDOS, SpartaDOS](https://atari.fox-1.nl/disk-formats-explained/)
- [SpartaDOS X Reference Manual, chapter 7](https://www.atarimania.com/documents/SpartaDOS-X-Reference-Manual.pdf)
- [Altirra BASIC manual — SAVE file structure](https://www.seriouscomputerist.atariverse.com/media/pdf/manual/Altirra%20BASIC%20-%20Manual%20%282018-08-12%29.pdf)

The project publishes metadata and links to the existing archive, not copied program contents. A filename or collection name is not proof that an individual program is public domain. Software rights remain with their respective holders.

## Second-pass format references

- [Atari DOS 3 System Reference Manual](https://www.atarimania.com/documents/Atari_DOS_3_System_Reference_Manual.pdf) and [format notes](https://docs.rs/atari-disk/latest/atari_disk/formats/index.html).
- [Atari DOS Four Technical Reference Manual](https://atarimuseum.ctrl-alt-rees.com/computers/8bits/DOS/Atari/Dos%204/Atari_DOS_4_tech_ref_manual.pdf).
- [Atari DOS XE Owner’s Manual](https://www.atarimania.com/documents/Atari_DOS_XE_XF551_Disk_Drive_Owners_Manual.pdf).
- [Atari Technical Reference Notes](https://bitsavers.trailing-edge.com/pdf/atari/400_800/CO16555_Atari_Home_Computer_Technical_Reference_Notes_1982.pdf), boot header.
