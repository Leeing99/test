"""
Position-related data models for the multi-exchange crypto arbitrage system
"""
from dataclasses import dataclass
from datetime import datetime
from typing import Optional


@dataclass
class Position:
    """
    Represents an open position on an exchange
    """
    symbol: str
    exchange: str
    quantity: float  # Positive for long, negative for short
    entry_price: float
    unrealized_pnl: float = 0.0
    realized_pnl: float = 0.0
    timestamp: datetime = None
    leverage: float = 1.0
    liquidation_price: Optional[float] = None
    margin_used: float = 0.0
    
    def __post_init__(self):
        if self.timestamp is None:
            self.timestamp = datetime.utcnow()
    
    @property
    def is_long(self) -> bool:
        """Whether this is a long position"""
        return self.quantity > 0
    
    @property
    def is_short(self) -> bool:
        """Whether this is a short position"""
        return self.quantity < 0
    
    @property
    def absolute_quantity(self) -> float:
        """Absolute value of position quantity"""
        return abs(self.quantity)
    
    @property
    def direction(self) -> str:
        """Position direction as string"""
        if self.quantity > 0:
            return "LONG"
        elif self.quantity < 0:
            return "SHORT"
        else:
            return "FLAT"
    
    @property
    def value(self) -> float:
        """Current value of position"""
        return abs(self.quantity) * self.entry_price if self.entry_price else 0.0


@dataclass
class PositionUpdate:
    """
    Represents an update to a position (from fills, funding, etc.)
    """
    symbol: str
    exchange: str
    old_position: Position
    new_position: Position
    update_type: str  # 'FILL', 'FUNDING', 'LIQUIDATION', 'ADJUSTMENT'
    timestamp: datetime
    fill_details: Optional[str] = None  # Details if update from fill
    funding_payment: Optional[float] = None  # Amount if update from funding
    pnl_change: float = 0.0  # Change in P&L from this update