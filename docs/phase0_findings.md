# Phase 0 findings (public catalogs only; profiled 2026-12-01)

Internal-source findings are deliberately not in this public repo (kept on the HPCC under `bench/001_id_survey/`).

| catalog | file / Last-Modified | rows | cols | ID column |
|---|---|---|---|---|
| Fungi | Fungi_Catalog_April2026.xlsx / 2026-04-21 | 26,906 | 13 | `nrrl_text` (text) |
| Prokaryote | Porkaryote_Catalog_2026.xlsx / 2026-11-30 | 6,973 | 14 | `NRRL Number` |
| Patent | patent_in_catalog_Aug2025.xlsx / 2025-12-18 | 4,006 | 12 | `NRRL NUMBER` |

All three: one visible sheet, header on row 1, no merged cells, no comments, accessions unique within a file.

## Schema facts
- Column names differ in case and spelling across files (`ACESSION DATE` typo in Fungi; `source` vs `SOURCE`; `Medium ID` vs `MEDIA ID`; `products` only in Prokaryote; Patent has a duplicate `date_accessioned`). Contracts must map by normalized header, not position.
- Common roles: accession, current name, risk group, cross reference, source (depositor), accession date, substrate, location detail, country, type strain (YES/NO; absent in Patent), optimum temp, media, media id.
- Dates are datetime strings `YYYY-MM-DD 00:00:00`; one Fungi value is non-date text, one is HTML-wrapped.
- Cross-reference cells are `=`-delimited alias lists (ATCC, CBS, IMI, IFO, JCM, DSM, ...), mixed with lab designations (`Blakeslee C369`) and legacy `A-nnnn` numbers; `N.A.` placeholder in Patent.
- Patent names carry trailing whitespace on every row. Country is `US`-style codes in Patent, free text elsewhere (`USA`, `United States`).

## Accession forms (the normalizer's closed prefix set, from data)
- Fungi: bare number (20,093), `Y` (5,523), `YB` (1,195), `A` (7).
- Prokaryote: `B` (5,436), `HD`, `NRS`, `ISP`, `BD`, `F`, `WC`, `S`, `L`, a few bare.
- Patent: bare (1,510), `B` (2,206), `Y` (290).
- 90 values do not fit `[prefix-]number[letter]`: sub-isolate forms (`Y-6762-3`, `Y-2435-10`) and word suffixes (`Y-1718BROWN`, `B-733DP`). Pattern needs a free suffix: `[A-Z0-9-]*`.
- Numbers carried by more than one prefix across the public catalogs: 2,218. A bare-number query must return all of them.
- Shared keys across public catalogs: fungi/prokaryote 90, fungi/patent 3, prokaryote/patent 7. Same-key rows are merged on accession with each provenance kept, and field disagreements flagged.

## Decisions that follow
1. Key = `NRRL:<prefix>-<number><suffix>` with the prefix kept. Namespaces never merge by number.
2. The internal 2014 export uses `A-nnnn` for most rows. Its `A-n` is NOT the strain with bare number `n` (genus agreement at chance level on coinciding numbers), so it is a separate namespace; its bare-numbered rows do match public bare accessions (97% genus agreement).
3. Alias code registry seed (top codes in cross references): CBS, ATCC, IMI, IFO(NBRC), JCM, DSM, ICMP, QM, CCRC, BBA, MUCL, NCYC, NCTC, NCIMB, LMG, KCTC, CCUG, CIP, ISP, RIA. Large `(other)` share means many non-collection designations: keep them as `alias_unparsed`, never drop.
