# CultureClubDB

A searchable, static-hostable database of culture-collection strains. Phase 1 is the USDA-ARS NRRL catalog viewer
(fungi, prokaryotes, patent deposits); later phases cross-reference NCBI BioSample alternate accessions, UNITE and RefSeq
targeted-loci ITS/rDNA so one strain identifier finds everything known about it.

Status: **Phase 0** (schema discovery). No site yet.

- Design brief: `docs/design_brief.md`; design plan: `docs/design_plan.md`.
- Sources are declared in `config/sources.yaml`. A source with `public: false` (the 2014 internal NRRL export,
  `NRRL_2014_internal`) is built into a separate bundle outside git and never into `site/data/public`.
- Data processing runs on the UCR HPCC; this repo holds code, schemas and synthetic fixtures only. No real catalog rows
  are committed.
- Strain acknowledgement: "Microbial strains used in this work were provided by the USDA-ARS Culture Collection (NRRL)".

## Phase 0
`jobs/phase0_schema_discovery.sh` downloads the three public catalogs (links found by link text on
https://apps.ars.usda.gov/nrrl/), archives them, and profiles them with `tools/profile_tabular.py`.

```bash
uv run pytest        # synthetic fixtures only
```
