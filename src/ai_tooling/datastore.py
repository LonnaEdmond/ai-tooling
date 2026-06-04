"""Data access layer with source-freshness tracking.

Every dataset read returns the records plus a FreshnessInfo describing how old
the source data is. Tools attach this to their responses so a model (and its
user) always knows whether it is reasoning over current or stale data.

In synthetic mode, dataset timestamps are set at server start and age naturally
while the server runs — so freshness behavior is observable in the demo, not
just claimed.
"""
from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parents[2] / "data" / "synthetic"

DEFAULT_FRESHNESS_WINDOW = int(os.environ.get("FRESHNESS_WINDOW_SECONDS", "300"))


@dataclass
class FreshnessInfo:
    source: str
    age_seconds: int
    window_seconds: int
    stale: bool

    def to_dict(self) -> dict:
        return {
            "source": self.source,
            "age_seconds": self.age_seconds,
            "window_seconds": self.window_seconds,
            "stale": self.stale,
            "note": (
                "SOURCE DATA IS STALE — older than the freshness window. "
                "Treat figures as potentially out of date and say so."
                if self.stale
                else "source data is within the freshness window"
            ),
        }


class DataStore:
    """Loads bundled synthetic datasets and tracks their age."""

    def __init__(self, data_dir: Path = DATA_DIR, window: int = DEFAULT_FRESHNESS_WINDOW):
        self._data_dir = data_dir
        self._window = window
        self._loaded_at: dict[str, float] = {}
        self._cache: dict[str, list[dict]] = {}

    def get(self, dataset: str) -> tuple[list[dict], FreshnessInfo]:
        """Return (records, freshness) for a named dataset.

        Raises FileNotFoundError with a clear message if the dataset is unknown —
        a tool should never silently return an empty list for a typo.
        """
        if dataset not in self._cache:
            path = self._data_dir / f"{dataset}.json"
            if not path.exists():
                known = sorted(p.stem for p in self._data_dir.glob("*.json"))
                raise FileNotFoundError(
                    f"Unknown dataset '{dataset}'. Known datasets: {known}"
                )
            with open(path) as f:
                payload = json.load(f)
            self._cache[dataset] = payload["records"]
            self._loaded_at[dataset] = time.time()

        age = int(time.time() - self._loaded_at[dataset])
        freshness = FreshnessInfo(
            source=f"synthetic:{dataset}",
            age_seconds=age,
            window_seconds=self._window,
            stale=age > self._window,
        )
        return self._cache[dataset], freshness

    def refresh(self, dataset: str | None = None) -> None:
        """Drop cached data so the next read re-loads (and resets freshness)."""
        if dataset is None:
            self._cache.clear()
            self._loaded_at.clear()
        else:
            self._cache.pop(dataset, None)
            self._loaded_at.pop(dataset, None)


store = DataStore()
