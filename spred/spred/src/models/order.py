"""
Order-related data models for the multi-exchange crypto arbitrage system
"""
from enum import Enum
from dataclasses import dataclass
from datetime import datetime
from typing import Optional, List
import uuid


class OrderSide(Enum):
    BUY = "buy"
    SELL = "sell"


class OrderType(Enum):
    LIMIT = "limit"
    MARKET = "market"
    FOK = "fok"  # Fill or Kill
    IOC = "ioc"  # Immediate or Cancel


class OrderStatus(Enum):
    PENDING = "pending"
    PLACED = "placed"
    PARTIAL_FILL = "partial_fill"
    FILLED = "filled"
    CANCELLED = "cancelled"
    REJECTED = "rejected"


@dataclass
class Order:
    """
    Represents a trading order to be placed on an exchange
    """
    id: str
    exchange: str
    symbol: str
    side: OrderSide
    quantity: float
    price: float
    order_type: OrderType
    timestamp: datetime
    status: OrderStatus = OrderStatus.PENDING
    filled_quantity: float = 0.0
    average_fill_price: Optional[float] = None
    fee: float = 0.0
    
    def __post_init__(self):
        if not self.id:
            self.id = f"ORDER_{uuid.uuid4().hex[:8].upper()}"
    
    @property
    def remaining_quantity(self) -> float:
        """Quantity that remains unfilled"""
        return self.quantity - self.filled_quantity
    
    @property
    def is_filled(self) -> bool:
        """Whether the order is completely filled"""
        return self.filled_quantity >= self.quantity
    
    @property
    def is_active(self) -> bool:
        """Whether the order is still active (not cancelled or filled)"""
        return self.status in [OrderStatus.PENDING, OrderStatus.PLACED, OrderStatus.PARTIAL_FILL]


@dataclass
class Fill:
    """
    Represents a partial or complete fill of an order
    """
    order_id: str
    exchange: str
    symbol: str
    side: OrderSide
    quantity: float
    price: float
    fee: float
    timestamp: datetime
    fill_id: str = ""
    
    def __post_init__(self):
        if not self.fill_id:
            self.fill_id = f"FILL_{uuid.uuid4().hex[:8].upper()}"


@dataclass
class OrderResponse:
    """
    Response from exchange after placing an order
    """
    order_id: str
    exchange: str
    symbol: str
    status: OrderStatus
    timestamp: datetime
    fills: List[Fill]
    original_order: Order
    
    @property
    def filled_quantity(self) -> float:
        """Total quantity filled"""
        return sum(fill.quantity for fill in self.fills)
    
    @property
    def average_fill_price(self) -> Optional[float]:
        """Weighted average fill price"""
        if not self.fills:
            return None
        total_value = sum(fill.price * fill.quantity for fill in self.fills)
        total_quantity = sum(fill.quantity for fill in self.fills)
        return total_value / total_quantity if total_quantity > 0 else None
    
    @property
    def is_filled(self) -> bool:
        """Whether the order is completely filled"""
        return self.status == OrderStatus.FILLED


@dataclass
class OrderBookLevel:
    """
    A single price level in an order book
    """
    price: float
    quantity: float


@dataclass
class OrderBook:
    """
    Top-of-book and depth information for a trading pair
    """
    symbol: str
    exchange: str
    bids: List[OrderBookLevel]  # Sorted descending by price
    asks: List[OrderBookLevel]  # Sorted ascending by price
    timestamp: datetime
    sequence: int = 0
    
    @property
    def best_bid(self) -> Optional[OrderBookLevel]:
        """Best bid price and quantity"""
        return self.bids[0] if self.bids else None
    
    @property
    def best_ask(self) -> Optional[OrderBookLevel]:
        """Best ask price and quantity"""
        return self.asks[0] if self.asks else None
    
    @property
    def spread(self) -> float:
        """Current bid-ask spread"""
        best_bid = self.best_bid
        best_ask = self.best_ask
        if best_bid and best_ask:
            return best_ask.price - best_bid.price
        return 0.0
    
    @property
    def mid_price(self) -> float:
        """Mid-market price"""
        best_bid = self.best_bid
        best_ask = self.best_ask
        if best_bid and best_ask:
            return (best_bid.price + best_ask.price) / 2
        return 0.0


@dataclass
class FundingRate:
    """
    Funding rate information for perpetual futures
    """
    symbol: str
    exchange: str
    rate: float  # Annualized funding rate
    next_funding_time: datetime
    timestamp: datetime
    predicted_rate: Optional[float] = None  # Predicted next funding rate


@dataclass
class MarkPrice:
    """
    Mark price for a trading pair (used for liquidation calculations)
    """
    symbol: str
    exchange: str
    price: float
    timestamp: datetime