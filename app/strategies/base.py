from abc import ABC, abstractmethod
from typing import Any, Dict, List

from app.models.domain import Bar, Signal


class Strategy(ABC):
    def __init__(self, strategy_id: str, parameters: Dict[str, Any] = None):
        self.strategy_id = strategy_id
        self.parameters = parameters or {}

    @abstractmethod
    def generate_signal(self, bars: List[Bar]) -> Signal:
        pass

    def get_metadata(self) -> Dict[str, Any]:
        return {"strategy_id": self.strategy_id, "parameters": self.parameters}
