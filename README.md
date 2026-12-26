# JIMNET Atlas

**[Riely Dionne](https://github.com/8-bit-riely) · JIMNET**

Two publications give different surface displacements for Brazil’s Tupi class. A clearer image settled which digits were on the page. It still left a question open. Which figure belongs in a comparison?

This atlas preserves both readings and leaves the disputed field blank. It covers **47 profiles across 26 countries**, including variants, individual vessels and historical records. The selection does not represent a current fleet count.

## Get the complete offline edition

[Download the offline page](https://github.com/8-bit-riely/JIMNET-Atlas/raw/refs/heads/main/Download.html) and open the saved **Download.html** in a browser. Choose **Save the complete ZIP**, extract it and open **Atlas.html** from the extracted Atlas folder. You can also use **Download raw file** on the [GitHub file page](Download.html).

The offline page contains the entire ZIP in a single download link. It has no scripts or external dependencies. The ZIP contains all 44 files, including the SQLite database, workbook, source records, images, metadata, verification code and checksums. Use the extracted folder for working links between the records and the evidence. The individual source files at the repository root are available for inspection.

**JIMNET-Atlas-Verified.zip** · 742,524 bytes

```text
SHA-256  f824d0c078c41a97335c18377ec25a20882122a49864f20c42b3fa59caeaf436
```

## Verify from a clone

With Python 3.9 or newer and the standard SQLite module, run the following in the repository directory. No package installation or network connection is needed.

| Operation | Windows | Linux or macOS |
| --- | --- | --- |
| Extract the ZIP and Atlas folder | `py -3 -B unpack.py` | `python3 -B unpack.py` |
| Verify the packaged edition | `py -3 -B verify.py` | `python3 -B verify.py` |
| Also test deliberate errors | `py -3 -B verify.py --self-test` | `python3 -B verify.py --self-test` |

The repository verifier checks the ZIP digest, compares the published source copies and verifies a temporary extraction. To check an existing extraction, run the same verification command **inside its Atlas folder**. A successful run returns exit code 0.

The test suite rejects 46 negative controls. Four exercise the file inventory. Each of 21 content changes must fail with the original checksum list and again after rebuilding it. Examples include a wrong receipt byte count, a changed HTML measurement, an altered OCR reading and a spreadsheet value that lost a trailing zero.

## Explore the evidence

| Example | What to look for |
| --- | --- |
| [Atlas](01-Atlas.html) | Expand a profile to inspect original wording, units and citations. Search with `source:BR3` or `profile:BR3` to distinguish overlapping IDs. |
| [Tupi](02-Tupi.html) | The [Navy book](https://hotsites.marinha.mil.br/construcao-naval/livro/files/basic-html/page98.html) reports 1.400 t. The [journal plate](https://portaldeperiodicos.marinha.mil.br/index.php/revistamaritima/article/download/7689/7190/26749#page=5) reports 1.260 tons. The plate leaves the unit convention undefined. |
| [TextIt](03-TextIt.html) | A missing decimal comma turned 6,2 m into 62 m. The first candidate list contained the correct reading. Both saved outputs remain marked for review. |
| [Provenance](04-Provenance.html) | JIM selected an archived report. A separate reading of [PDF page 8](https://www.everycrsreport.com/files/2023-06-13_RL32418_531e3504f017170f5f437456eb456bc79d8692cd.pdf#page=8) confirmed the 360-foot length. Follow USJ to F0796 and [SQLite row 796](Queries.sql). |

The 911 core field records and seven supplemental readings include 719 documented entries, 27 inferences and 172 unavailable comparisons. The ledger connects those records to 29 cases and 95 sources. Sources include official publications, shipyard documents, archives, academic work and news coverage.

### Scope of verification

The [ledger checks](check_ledger.py) reconcile 83 receipt extracts and 12 web readings. The [table checks](check_tables.py) compare six workbook sheets, five SQLite tables, an evidence view and five queries. The [display checks](check_views.py) compare HTML content with its records. The [case checks](check_cases.py) revisit 13 topics, including unit conversions and decisions to withhold a figure.

The 24 original dataset results and seven decision comparisons are saved outcomes. The public suite checks the supplied evidence without rerunning private jobs, fetching live publications or repeating OCR. A matching digest establishes consistency with the recorded bytes. Assessing the underlying claim still requires reading the source.

### Source acknowledgements

The two Gotland crops come from Saab AB, [HSwMS Gotland Relaunched After Mid-Life Upgrade](https://www.saab.com/globalassets/cision/documents/2018/20180620-hswms-gotland-relaunched-after-mid-life-upgrade-en-0-2963671.pdf#page=2), 20 June 2018, page 2. See [Saab’s public communications terms](https://www.saab.com/site-info/legal-notice).

Japanese fleet source credit · 出典：海上自衛隊ホームページ. Rights in third-party publications remain with their respective holders.
