# Data Provenance and Usage

The first benchmark uses original synthetic ground truth. A historical integration may use a public sample or a user-supplied local file after its terms are reviewed for the intended use. Provider and dataset eligibility are evaluated per integration.

| Data tier | Intended handling |
| --- | --- |
| Original synthetic fixtures | Version the generator or small authored fixtures. Record the generator version, seed, and parameters. |
| Public historical samples | Identify the exact sample and review the source terms for use, reporting, and redistribution before versioning files. |
| Bring your own data | Load the user's local files through the adapter. Keep raw and derived files in ignored directories. |
| Institutional data | Use a separately authorized feed or dataset under its applicable terms. |

Record the origin, dataset or generator identifier, version, acquisition date if applicable, checksum, format, and selected time range. For historical datasets, capture the product, venue, timestamp meanings and units, sequence semantics, and any known gaps. Record the applicable terms, review date, and sharing restrictions before preparing a reproducible public artifact.

Label each run as synthetic or historical. Report synthetic results against the implemented scenario and controls. Historical results should identify the observed coverage and the assumptions required to replay it.
