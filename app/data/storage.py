import pathlib
from typing import List

import pandas as pd

from app.models.domain import Bar


class ParquetStorage:
    def __init__(self, base_path: str = "data/parquet"):
        self.base_path = pathlib.Path(base_path)
        self.base_path.mkdir(parents=True, exist_ok=True)

    def store_bars(self, symbol: str, bars: List[Bar]):
        if not bars:
            return

        df = pd.DataFrame([b.model_dump() for b in bars])
        file_path = self.base_path / f"{symbol}_bars.parquet"

        # If exists, append (simplified: just overwrite for MVP or read and concat)
        if file_path.exists():
            existing_df = pd.read_parquet(file_path)
            df = (
                pd.concat([existing_df, df])
                .drop_duplicates(subset=["timestamp"])
                .sort_values("timestamp")
            )

        df.to_parquet(file_path, index=False)

    def load_bars(self, symbol: str) -> List[Bar]:
        file_path = self.base_path / f"{symbol}_bars.parquet"
        if not file_path.exists():
            return []

        df = pd.read_parquet(file_path)
        return [Bar(**row) for _, row in df.iterrows()]
