from __future__ import annotations

import json
import urllib.request


def main() -> None:
    for path in ["/health", "/ready", "/api/storage/status", "/api/integrations/status"]:
        with urllib.request.urlopen(f"http://127.0.0.1:8000{path}", timeout=10) as response:
            print(f"\n{path}")
            print(json.dumps(json.loads(response.read().decode("utf-8")), indent=2))


if __name__ == "__main__":
    main()

