"""
Base Exchange Adapter - Abstract interface for all exchange implementations
"""
import asyncio
from abc import ABC, abstractmethod
from typing import Dict, List, Optional
from datetime import datetime

from spred.src.models.order import Order, OrderResponse, OrderBook, MarkPrice, FundingRate


class ExchangeAdapter(ABC):
    """
    Abstract base class for all exchange adapters.
    Defines the common interface that all exchange implementations must follow.
    """
    
    def __init__(self, api_key: str, secret: str, config: Dict):
        self.api_key = api_key
        self.secret = secret
        self.config = config
        self.websocket = None
        self.is_connected = False
        self._connection_lock = asyncio.Lock()
    
    @abstractmethod
    async def connect(self) -> bool:
        """
        Establish WebSocket connection to exchange
        """
        pass
    
    @abstractmethod
    async def disconnect(self) -> bool:
        """
        Close WebSocket connection
        """
        pass
    
    @abstractmethod
    async def subscribe_to_order_book(self, symbol: str) -> None:
        """
        Subscribe to order book updates for symbol
        """
        pass
    
    @abstractmethod
    async def subscribe_to_mark_price(self, symbol: str) -> None:
        """
        Subscribe to mark price updates for symbol
        """
        pass
    
    @abstractmethod
    async def subscribe_to_funding_rate(self, symbol: str) -> None:
        """
        Subscribe to funding rate updates for symbol
        """
        pass
    
    @abstractmethod
    async def place_order(self, order: Order) -> OrderResponse:
        """
        Place an order on the exchange
        """
        pass
    
    @abstractmethod
    async def cancel_order(self, order_id: str, symbol: str) -> bool:
        """
        Cancel an order
        """
        pass
    
    @abstractmethod
    async def get_order_status(self, order_id: str) -> OrderResponse:
        """
        Get status of an order
        """
        pass
    
    @abstractmethod
    async def get_account_info(self) -> Dict:
        """
        Get account balance and position information
        """
        pass
    
    @abstractmethod
    def calculate_fee(self, amount: float, side: str) -> float:
        """
        Calculate trading fees for given amount and side
        """
        pass
    
    @abstractmethod
    def get_min_order_size(self, symbol: str) -> float:
        """
        Get minimum order size for symbol
        """
        pass
    
    @abstractmethod
    async def get_open_orders(self, symbol: str = None) -> List[OrderResponse]:
        """
        Get all open orders, optionally filtered by symbol
        """
        pass
    
    @abstractmethod
    async def get_position(self, symbol: str) -> Optional[Dict]:
        """
        Get current position for a symbol
        """
        pass
    
    @abstractmethod
    async def get_balance(self) -> Dict:
        """
        Get account balance information
        """
        pass
    
    @abstractmethod
    async def get_trading_fees(self) -> Dict:
        """
        Get current trading fee structure
        """
        pass
    
    @abstractmethod
    async def get_server_time(self) -> datetime:
        """
        Get exchange server time
        """
        pass
    
    async def handle_error(self, error: Exception, operation: str):
        """
        Handle errors from exchange operations
        """
        print(f"Error in {operation} on {self.__class__.__name__}: {str(error)}")
        # In a real implementation, this would log to a proper logging system
        # and potentially trigger error recovery mechanisms
    
    def _generate_client_order_id(self) -> str:
        """
        Generate a unique client order ID
        """
        import uuid
        return f"CL_{uuid.uuid4().hex[:16].upper()}"
    
    def _normalize_symbol(self, symbol: str) -> str:
        """
        Normalize symbol format for this exchange
        """
        # Default implementation - can be overridden by subclasses
        return symbol.upper()
    
    async def batch_place_orders(self, orders: List[Order]) -> List[OrderResponse]:
        """
        Place multiple orders in a batch
        Default implementation places orders sequentially
        Subclasses can override for exchange-specific batch functionality
        """
        responses = []
        for order in orders:
            try:
                response = await self.place_order(order)
                responses.append(response)
            except Exception as e:
                # Create a failed response
                responses.append(OrderResponse(
                    order_id=order.id,
                    exchange=self.__class__.__name__,
                    symbol=order.symbol,
                    status=None,  # Will be determined by subclass
                    timestamp=datetime.utcnow(),
                    fills=[],
                    original_order=order
                ))
        return responses