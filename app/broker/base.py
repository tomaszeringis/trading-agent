from abc import ABC, abstractmethod
from typing import List

from app.models.domain import Fill, Order


class Broker(ABC):
    @abstractmethod
    def submit_order(self, order: Order) -> Order:
        pass

    @abstractmethod
    def cancel_order(self, order_id: str) -> bool:
        pass

    @abstractmethod
    def get_orders(self) -> List[Order]:
        pass

    @abstractmethod
    def get_fills(self) -> List[Fill]:
        pass
