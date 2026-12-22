"""Probe the doctorat.gouv.fr API: fetch one page, save it, print the field list."""

from __future__ import annotations

import json
from pathlib import Path

from core.api_client import DoctoratClient


def main() -> None:
    output_dir = Path("data/raw")
    output_dir.mkdir(parents=True, exist_ok=True)

    with DoctoratClient(use_cache=False) as client:
        print("Fetching page 0 from doctorat.gouv.fr API...")
        data = client.fetch_offers_page(page=0, size=5)

    # Save raw response
    output_path = output_dir / "sample.json"
    output_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Saved to {output_path}")

    # Print page-level fields
    print(f"\nPage-level keys: {list(data.keys())}")
    print(f"totalElements: {data.get('totalElements')}")
    print(f"totalPages: {data.get('totalPages')}")
    print(f"last: {data.get('last')}")

    content = data.get("content", [])
    print(f"Offers on this page: {len(content)}")

    if content:
        offer = content[0]
        print(f"\nFields in first offer ({len(offer)} fields):")
        for key in sorted(offer.keys()):
            val = offer[key]
            val_type = type(val).__name__
            preview = str(val)[:80] if val is not None else "null"
            print(f"  {key} ({val_type}): {preview}")


if __name__ == "__main__":
    main()
