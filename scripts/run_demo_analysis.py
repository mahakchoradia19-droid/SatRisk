from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.models.analysis_models import demo_request_payload
from app.pipeline.analysis import run_asset_risk_analysis


def main() -> None:
    result = run_asset_risk_analysis(demo_request_payload())
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
