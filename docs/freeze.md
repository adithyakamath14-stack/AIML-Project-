# System freeze (New Day 25)

Frozen on 2026-11-23T00:03:18. Machine-readable copy: `docs/frozen_config.json`.

After this point no parser, rule, threshold or model changes until the test has run. `src/final_test.py` checks every fingerprint and refuses to run if one has changed.

## Final system

- **Router:** B2 (word and character TF-IDF with logistic regression).
- **Deferral:** D, the schema-aware logistic regression.
- **Rules:** least-sold direction and the "we do not have that" gate (`src/scope_rules.py`, `docs/results_rules.md`).

## Thresholds, chosen from development data only

A question is deferred when its risk is above the threshold.

| Setting | Threshold | Development questions answered |
|---|---:|---:|
| **D, 90% (main setting)** | 0.51 | 551 of 612 (90.0%) |
| Ordinary thresholding, 90% | 0.43 | 551 of 612 (90.0%) |
| D, 80% | 0.342 | 490 of 612 (80.1%) |
| Ordinary thresholding, 80% | 0.353 | 490 of 612 (80.1%) |

**Why 90%:** a shop assistant that asks about more than 1 question in 10 quickly becomes annoying. This reason was written down before the test split was loaded.

## Frozen files

| File | SHA-256 (first 16 characters) |
|---|---|
| `src/pipeline.py` | `3d96ae13300f8d0a` |
| `src/scope_rules.py` | `aa5e6721b6498792` |
| `src/query_templates.py` | `901d1f5e56b939d1` |
| `src/sql_validator.py` | `5f85e669ed9b7cad` |
| `src/slots.py` | `5df7dbd41caff512` |
| `src/period_parser.py` | `0fd2a24220948617` |
| `src/product_matcher.py` | `914b6d355ad5d4cc` |
| `src/schema_grounding.py` | `b352e65d6dc20ed1` |
| `src/ambiguity_cues.py` | `71967f5235b03178` |
| `src/keyword_router.py` | `d71a1f9801ba8414` |
| `src/probability_passthrough.py` | `958b57655d39a722` |
| `src/answers.py` | `75853c7ec4d78f1a` |
| `src/synonyms.json` | `5071a7c76a2b9d0d` |
| `src/final_test.py` | `03a7aa2b1886e7cc` |
| `models/router_final.joblib` | `1c9992cb49f024b3` |
| `models/deferral_D.joblib` | `0a3e69ac8b8120ca` |
| `models/query_type_B2.joblib` | `52239a3df82057ec` |
| `data/questions.csv` | `921e26f44b9876b9` |
| `data/splits/splits.csv` | `8b694a5e7d38be17` |
| `db/kirana.db` | `3914cd25f0d84dc3` |
