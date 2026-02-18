# Supply Chain Disruption Game Copilot

Local/offline Streamlit decision-support tool for the Supply Chain Disruption Game weekly loop.

## Features

- Config setup with multiple parameter sets
- Two-screen weekly flow:
  - `Order Decision`
  - `Week Results`
- Policy engines:
  - Dual-index base-stock (default)
  - Single base-stock (single-supplier fallback)
- Monte Carlo parameter tuning for dual-index policy
- Setup-time supplier recommendation via simulation
- Session save/load (JSON)
- Weekly history table + CSV export

## Quickstart

```bash
cd sc_game_copilot
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
streamlit run app.py
```

## Tests

```bash
cd sc_game_copilot
pytest tests
```

## Notes

- Setup costs are included once at session start and included in cumulative cost.
- Reconciliation defaults to `trust_game` to keep alignment with observed game screens.
- Simulation uses deterministic seeds by default.
