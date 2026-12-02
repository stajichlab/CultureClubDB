# Data-quality rules and findings (public catalogs; build of 2026-12-02)

The raw value is always kept; cleaning adds a normalized value or moves text aside. Nothing is dropped silently, and every
exception is listed in the build's `report.json`, `conflicts.tsv` and `manifest.json` (`quality` block).

## Rules applied
| Area | Rule | Where |
|---|---|---|
| Accession | `[prefix-]number[suffix]`, closed prefix set; spaced sub-isolates (`Y-1718 BROWN`) lose the space | `accession.py`, `tests/vectors/nrrl_ids.tsv` |
| Accession exceptions | A cell that cannot be parsed is mapped by hand in `schema/id_overrides.tsv`; the raw text is kept (`accession_raw`) and searchable | `schema/id_overrides.tsv` |
| Dates | `YYYY-MM-DD HH:MM:SS` is trimmed to a date; anything else is blanked and listed under `bad_dates` | `build.py` |
| Formatting tags | `<I>`, `<B>`, `<U>`, `<EM>`, `<STRONG>`, `<SUB>`, `<SUP>` are removed from cells; other markup stays and is escaped by the page | `build.py` |
| Country | Years, notes and parentheticals dropped (`Panama(1944)`, `USA 2006`, `Japan?`); known variants, ISO-2 codes and typos mapped by `schema/countries.tsv`; `country_raw` keeps the catalog value | `geo.py` |
| Cross references | Split on `=`; known collection codes go to `aliases`; species names with a genus used in the catalogs go to other names; bare 1-3 digit numbers go to `extra.xref_numeric`; the rest stay as `alias_unparsed` | `build.py`, `schema/collection_codes.tsv` |
| Name disagreements | Classified `spelling`, `synonym` (both names belong to the record's NCBI taxon), `species_differs` or `genus_differs` | `conflicts.tsv` |

## Country mapping: assumptions to know about
- `CH` is Switzerland: every `CH` patent row is Sandoz, Ciba or Hoffmann-La Roche (Basel).
- `Columbia` is read as Colombia (32 rows against 8 spelled `Colombia`); a guess, easy to reverse in `countries.tsv`.
- `England`, `Scotland` and `UK` map to United Kingdom; `West Germany` to Germany. The catalog value is kept in `country_raw`.
- Left as given because they are ambiguous or not countries: `Korea`, `Republic of China`, `Vero-Uruguay`, continents and regions, US states, historical names (`USSR`, `Yugoslavia`, `Zaire`).

## Findings in the public catalogs
- All accessions parse (one needed the override above: `Y-2154X Y-2155 -1`, a cross of Y-2154 and Y-2155).
- Two Fungi rows carry text instead of a date (NRRL 36497, 36459); the date is blanked and listed.
- About 4,965 country values were normalized (all sources); 290 distinct values remain after normalization.
- Patent vs main-catalog name disagreements worth reporting to NRRL (same accession, different organism):

| Accession | Main catalog | Patent catalog | Kind |
|---|---|---|---|
| NRRL B-1667 | Streptomyces thioluteus | Mycobacterium smegmatis | genus differs |
| NRRL B-1821 | Lactococcus lactis subspecies lactis | Streptococcus agalactiae | genus differs |
| NRRL B-1822 | Lactococcus lactis subspecies lactis | Streptococcus agalactiae | genus differs |
| NRRL B-3778 | Gluconobacter oxydans subspecies suboxydans | Gluconobacter suboxydans | same taxon in practice |
| NRRL 3190 | Anthostona avocetta | Anthostoma avocetta | spelling (catalog typo) |
| NRRL B-1797 | Arthrobacter viscosus | Arthrobacter viscous | spelling |

## Still open
- About 670 cross-reference tokens remain as free designations (`Santa Maria 119`, `HB 101`, `MRC 2187`, `AJ ...`): depositor or lab codes, not
  culture collections. Add a code to `schema/collection_codes.tsv` if one turns out to be a collection.
- Roughly 1,500 strains have names NCBI Taxonomy does not carry (obscure or old names), and about 4,950 are `Genus sp.`; neither gets a taxid.
