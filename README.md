# Catalysis-Hub activation energy dataset

An independently exported, reproducible subset of the [Catalysis-Hub.org Surface Reactions database](https://www.catalysis-hub.org/energies), containing reaction records with a non-null numerical `activationEnergy`. The source values are not recalculated, corrected, rounded, imputed, or deduplicated by chemical formula. Different reaction IDs are retained, even if chemical descriptions are similar.

## Verified snapshot (2026-12-29 UTC)

| Metric | Count |
|---|---:|
| Unique reactions with non-null activation energy | 1,764 |
| Positive / zero / negative activation energy | 1,551 / 151 / 62 |
| Reactions with reaction energy | 1,764 |
| Source publication identifiers | 34 |
| Unique ASE systems retrieved | 3,356 |
| Reaction–system relationships | 6,385 |
| Unresolved relationships | 0 |
| Systems with parseable ASE JSON | 3,356 |

A notable source outlier has activation energy 481.827835888 eV and reaction energy 448.389788715 eV (`Schlexer2019pH`). It is retained but flagged, together with the zero and negative barriers and 22 records without a reported DOI.

## Data files

- `data/reactions.csv`: one row per source reaction, including activation energy and reaction energy (eV), equation, surface composition, facet, reactants, products, adsorption site and coverage, DFT code/functional, publication DOI/title/year, and structure IDs.
- `data/reactions.jsonl.gz`: complete reaction records queried from the API, including nested publication and reaction-system metadata and linked structure IDs. Original GraphQL JSON-string fields are preserved as returned.
- `data/structures.jsonl.gz`: unique linked systems, indexed by `uniqueId` (ASE ID); includes source ASE JSON (`Trajdata`), total energy, calculator, and calculator parameters when returned. This is a collection of available configurations, not a claim that a full NEB trajectory is present for each reaction. Some older database entries may have sparse/dummy geometries or missing metadata.
- `data/reaction_systems.jsonl.gz`: reaction ID, ASE ID, system role/name and energy correction.
- `data/publication_counts.csv`: counts grouped by source publication ID.
- `data/missing_structure_links.json`: unresolved reaction-to-structure relationships, if any.
- `data/summary.json`: export date, exact source counts and completeness statistics.
- `data/qc_flags.csv`, `data/qc_summary.json`: non-destructive flags for zero/negative/heavy-tail energy values and incomplete metadata or structures. Flags do not assert errors. Inspect the cited calculations before training.
- `data/SHA256SUMS`: file integrity checks.

## Reproduction

Use Python 3.10+ and the standard library. Obtain your own free API key via the [official ORCID login](https://api-catalysis-hub.slac.stanford.edu/auth/login). Store it in the local environment variable `CATHUB_API_KEY`, not in code or in Git. The official service permits 10 requests/minute and 500 requests/day. These scripts are sequential and respect the limits; checkpoints allow resuming without duplicate requests.

```sh
python fetch.py --checkpoint .checkpoints --output .metadata-draft --page-size 200
python fetch_structures.py --checkpoint .checkpoints --structure-checkpoint .structure-checkpoints --output data --batch-size 100
python quality_check.py data
(cd data && sha256sum -c SHA256SUMS)
```

The query covers two disjoint sets: `activationEnergy > 0` and `activationEnergy <= 0`. Explicit ID ordering and cursor pagination are used to ensure that each source result ID is counted once. Each partition's observed unique row count must equal the API's `totalCount`. Null activation energies are excluded; zero and negative energies remain as reported by the source. The dataset is a snapshot; subsequent source additions may change the counts.

In the analysis table, reaction energy may be an adsorption energy according to the source reaction convention. Energies come from heterogeneous DFT workflows and are not necessarily comparable without considering reaction direction, units, reference energies, surface composition, adsorption sites, and calculation method. Use publication DOI and reaction IDs for provenance, and avoid mixing data splits by near-duplicate reactions or common publications without evaluating leakage. Coordinates are the available source structures, not reconstructed transition states.

## Source, attribution and license

Data source: Catalysis-Hub.org, SUNCAT Center, Stanford/SLAC, with individual contributors and cited original publications. The website states that content is available under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) unless otherwise noted. This derived snapshot is a repackaging/filtering of that source, not original DFT calculations, and does not override any source-specific exceptions. Cite the originating publication DOI/title in the data when using an individual dataset; where missing, refer to the publication identifier and source site.

Please cite the database descriptor:

> Winther, K. T.; Hoffmann, M. J.; Boes, J. R.; Mamun, O.; Bajdich, M.; Bligaard, T. Catalysis-Hub.org, an open electronic structure database for surface reactions. *Scientific Data* **6**, 75 (2019). https://doi.org/10.1038/s41597-019-0081-y

Official API documentation: https://docs.catalysis-hub.org/en/latest/topics/index.html and https://github.com/SUNCAT-Center/CatHub.

No API key, credentials, local checkpoints or unrelated user data are included.
