# Skate POS | Identity commissioning v0.7.0

Candidate, offline only. Extends v0.6.0 enrollment (parent 3ced51e7bd8ffea9ec6a5dee27236f22296f8723). No device control or live inventory effects. Existing enrollment code is preserved. The resolver reads a complete, supervisor-reviewed **ACTIVE / RETIRED** alias snapshot with canonical human-readable targets. Proposed aliases must first be reconciled and approved in authorized staging; approval here does not activate them in Core. Do not use an empty or partial snapshot for real equipment.

## Run (Python 3.10+)

```sh
python -m unittest -v
python identity.py encode SKT-9002-L
python identity.py lookup Synthetic_Active_Identifiers.csv NFC_UID 04:11:22:33:44:55:66
python identity.py verify Synthetic_Active_Identifiers.csv SKT-9002-L Synthetic_Observations.json --nfc-required
```

The synthetic data are not production assignments. `encode` emits NFC Forum NDEF message bytes (single UTF-8 English Text record), not a raw Type 2 memory image or hardware write. An authorized writer app/device must handle tag memory layout and report actual readback. `lookup` resolves manual, barcode, QR, NFC text or UID input against the snapshot. When both NFC text and UID are provided, use `resolve_nfc()` to verify both. `verify` expects actual observations (manual, barcode, QR, ndef_hex, uid). The required NFC profile needs a registered UID plus a matching exact message. If NFC is not required, partial NFC evidence still causes a hold. Exit code 2 means hold/error. A matching observation returns READY_FOR_SUPERVISOR_REVIEW, not a physical acceptance or checkout grant.

Use Commissioning_Register.xlsx in batches of 400 physical label/tag records. The workbook compares typed values only, does not validate an authoritative alias snapshot, NFC bytes or tag authenticity. Keep IDs as text, preserve leading zeros and enter normalized hex UID. Workbook generation uses artifact_tool (development dependency); runtime identity.py uses only Python standard library plus existing enrollment.py. The generator also prints a synthetic fixture check after exporting the blank master.

Hardware selection: test USB HID 2D scanner (Code 128 and QR) and NFC Forum Type 2 tag/compatible reader-writer. No vendor driver is implemented. Avoid irreversible locks in the pilot. Tag UID is not authentication. Use durable labels and test moisture, cold, cleaning and abrasion before fleet rollout. A tag read never bypasses staff login, current pair association, availability, hold, checkout or return rules.

Sources: Android NDEF record API https://developer.android.com/reference/android/nfc/NdefRecord ; NXP NTAG family https://www.nxp.com/products/NTAG213_215_216 .

Next: ID-04 physical writer/readback acceptance, ID-05 actual HID/NFC adapter, ID-06 authenticated Core binding after A02 lineage recovery. Management workbook consolidation remains separate. No checkout transaction or production database mutation is claimed.
