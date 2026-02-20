"""
Arbitrage opportunity-related data models for the multi-exchange crypto arbitrage system
"""
from dataclasses import dataclass
from datetime import datetime
from typing import List, Optional
import uuid


@dataclass
class ArbitrageOpportunity:
    """
    Represents an identified arbitrage opportunity across exchanges
    """
    id: str
    symbol: str
    buy_exchange: str  # Exchange to buy on (lower price)
    sell_exchange: str  # Exchange to sell on (higher price)
    buy_price: float
    sell_price: float
    gross_spread: float  # sell_price - buy_price
    net_spread: float  # After fees
    funding_differential: float  # Annualized funding rate difference
    position_size: float
    estimated_profit: float
    liquidity_available: bool
    timestamp: datetime
    confidence_score: float = 0.0  # 0.0 to 1.0
    min_profit_threshold: float = 0.0  # Minimum acceptable profit
    max_position_size: float = 0.0  # Maximum position allowed for this opp
    execution_priority: int = 0  # Priority for execution queue (higher = more priority)
    
    def __post_init__(self):
        if not self.id:
            self.id = f"ARB_{uuid.uuid4().hex[:8].upper()}"
    
    @property
    def spread_percentage(self) -> float:
        """Spread as percentage of buy price"""
        return (self.net_spread / self.buy_price) * 100 if self.buy_price > 0 else 0.0
    
    @property
    def expected_return(self) -> float:
        """Expected return in quote currency"""
        return self.net_spread * self.position_size
    
    @property
    def is_profitable(self) -> bool:
        """Whether the opportunity is above minimum profit threshold"""
        return self.expected_return >= self.min_profit_threshold


@dataclass
class SpreadAnalysis:
    """
    Analysis of spreads between exchanges for a symbol
    """
    symbol: str
    buy_exchange: str
    sell_exchange: str
    buy_price: float
    sell_price: float
    gross_spread: float
    net_spread: float = 0.0
    timestamp: datetime = None
    
    def __post_init__(self):
        if self.timestamp is None:
            self.timestamp = datetime.utcnow()
    
    @classmethod
    def empty(cls):
        return cls(
            symbol="", 
            buy_exchange="", 
            sell_exchange="", 
            buy_price=0.0, 
            sell_price=0.0, 
            gross_spread=0.0
        )


@dataclass
class LiquidityCheckResult:
    """
    Result of liquidity validation for an order
    """
    sufficient: bool
    available_size: float
    avg_execution_price: float
    volume_at_target_price: float
    slippage_estimate: float = 0.0  # Expected slippage as percentage
    execution_cost: float = 0.0  # Additional cost due to slippage
    
    @property
    def insufficient_reason(self) -> Optional[str]:
        """Reason why liquidity is insufficient"""
        if self.sufficient:
            return None
        return f"Available size {self.available_size} < Required size {self.available_size}"


@dataclass
class SlippageEstimate:
    """
    Estimate of potential slippage based on order book depth
    """
    order_size: float
    estimated_avg_price: float
    slippage_bps: float  # Slippage in basis points
    slippage_amount: float  # Absolute slippage amount
    price_impact: float  # Impact on price as percentage
    confidence: float = 0.5  # Confidence in estimate (0.0 to 1.0)


@dataclass
class ExecutionResult:
    """
    Result of executing an arbitrage opportunity
    """
    success: bool
    execution_id: str
    fills: List = None
    buy_filled_ratio: float = 0.0
    sell_filled_ratio: float = 0.0
    reason: Optional[str] = None
    notes: Optional[str] = None
    orders: List = None
    realized_pnl: float = 0.0
    execution_cost: float = 0.0
    timestamp: datetime = None
    
    def __post_init__(self):
        if self.fills is None:
            self.fills = []
        if self.orders is None:
            self.orders = []
        if self.timestamp is None:
            self.timestamp = datetime.utcnow()


@dataclass
class CloseResult:
    """
    Result of closing a position
    """
    success: bool
    close_orders: int
    results: List
    reason: Optional[str] = None
    timestamp: datetime = None
    
    def __post_init__(self):
        if self.timestamp is None:
            self.timestamp = datetime.utcnow()


@dataclass
class ValidationResult:
    """
    Result of validating an opportunity or trade
    """
    passed: bool
    check_name: str = ""
    message: Optional[str] = None
    failed_field: Optional[str] = None


@dataclass
class MonitorResult:
    """
    Result of monitoring an active execution
    """
    status: str  # "MONITORING", "RISK_VIOLATION", "MARKET_RISK", "COMPLETED"
    reason: Optional[str] = None
    timestamp: datetime = None
    
    def __post_init__(self):
        if self.timestamp is None:
            self.timestamp = datetime.utcnow()


@dataclass
class ReconciliationResult:
    """
    Result of post-trade position reconciliation
    """
    buy_reconciled: bool
    sell_reconciled: bool
    action_taken: str  # "none", "rebalanced", "adjusted"
    notes: Optional[str] = None
    timestamp: datetime = None
    
    def __post_init__(self):
        if self.timestamp is None:
            self.timestamp = datetime.utcnow()