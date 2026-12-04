# Skate POS | Offline enrollment & identifier commissioning v0.6.0

Candidate only; no live inventory mutation, deployment, payment, or hardware access. Baseline: `sp103107/skate_pos` checkout branch `53eaf968a5155c53a15425f9d50d239e0e70a301`. A02 remote lineage is unresolved. Keep this module separate from Core until the actual import contract is reconciled.

## Run

Python 3.10+; install `reportlab` in a virtual environment for PDF generation. Run `python -m unittest -v` in this directory. Run `python enrollment.py Synthetic_Batch.csv Existing_Identifiers.csv demo-output` for a synthetic demonstration. Output directory must not already exist. Never apply synthetic labels to equipment.

For real enrollment, complete the workbook and save the Enrollment A:J and Existing IDs A:E ranges as CSV with row 4 as the header. Existing IDs must include the complete active AND retired identifier history normalized to human-readable canonical targets; this staging contract does not accept raw Core UUIDs as a verified mapping. Do not use the blank snapshot for an existing fleet. Management must reconcile ownership, current pair relationships and reserved IDs. Preserve existing labels; do not relabel a skate merely because it changes pairs. The `suggest_new_pair_ids` function suggests unused numbers, but does not reserve them and cannot establish the completeness of a snapshot. The CLI requires explicit IDs. Standalone assets are not yet supported by this bulk-pair generator.

The generator produces a proposal JSON, alias proposals CSV, NFC text/UID programming CSV, and letter-size composite labels (Code 128, QR, human-readable text). It does not write NFC chips, reserve IDs, approve tags, or update POS. Print at 100%; test physical durability, scan barcode/QR and read NFC before approval. All aliases are normalized to uppercase; UID separators are removed. Retired labels must not be reused. A tag is lookup evidence, never staff authentication. Keep real inventory, completed records, UID lists and venue agreements out of public GitHub. Do not treat the workbook's advisory checks as authorization.

## Next
ID-04 hardware programming and readback; ID-05 adapter; ID-06 authenticated lookup/issue integration; ID-07 usage and maintenance; ID-08 offline reconciliation; ID-09 physical acceptance. Existing Core asset identifiers should be reused after source reconciliation.
