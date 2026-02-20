# Technical Specification: Multi-Exchange Crypto Perpetual Futures Arbitrage System

## 1. System Requirements

### Functional Requirements
- Monitor real-time market data from 6+ exchanges simultaneously
- Calculate fee-adjusted cross-exchange spreads using bid/ask prices
- Support funding rate arbitrage opportunities
- Validate liquidity for target position sizes
- Execute simultaneous orders across exchanges
- Handle partial fills and execution failures gracefully
- Provide emergency close functionality
- Track positions and enforce risk limits

### Non-functional Requirements
- Sub-100ms latency for arbitrage detection
- 99.9% uptime requirement
- Support for 100+ trading pairs simultaneously
- Resilient to individual exchange connection failures
- Scalable to handle 1000+ concurrent opportunities
- Comprehensive logging and monitoring

## 2. Core Data Models

### Order Model
```python
from enum import Enum
from dataclasses import dataclass
from datetime import datetime
from typing import Optional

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
```

### Market Data Models
```python
@dataclass
class OrderBookLevel:
    price: float
    quantity: float

@dataclass
class OrderBook:
    symbol: str
    exchange: str
    bids: List[OrderBookLevel]  # Sorted descending by price
    asks: List[OrderBookLevel]  # Sorted ascending by price
    timestamp: datetime
    sequence: int

@dataclass
class FundingRate:
    symbol: str
    exchange: str
    rate: float
    next_funding_time: datetime
    timestamp: datetime

@dataclass
class MarkPrice:
    symbol: str
    exchange: str
    price: float
    timestamp: datetime
```

### Arbitrage Opportunity Model
```python
@dataclass
class ArbitrageOpportunity:
    id: str
    symbol: str
    buy_exchange: str
    sell_exchange: str
    buy_price: float
    sell_price: float
    gross_spread: float
    net_spread: float  # After fees
    funding_differential: float  # Annualized funding rate difference
    position_size: float
    estimated_profit: float
    liquidity_available: bool
    timestamp: datetime
    confidence_score: float  # 0.0 to 1.0
```

### Position and Risk Models
```python
@dataclass
class Position:
    symbol: str
    exchange: str
    quantity: float  # Positive for long, negative for short
    entry_price: float
    unrealized_pnl: float
    realized_pnl: float
    timestamp: datetime

@dataclass
class RiskLimits:
    max_position_per_symbol: float
    max_total_exposure: float
    max_daily_loss: float
    max_drawdown: float
    max_open_arbitrages: int
    correlation_threshold: float
```

## 3. Exchange Adapter Interface

### Base Adapter Implementation
```python
import asyncio
from abc import ABC, abstractmethod
from typing import Dict, List, Optional

class ExchangeAdapter(ABC):
    def __init__(self, api_key: str, secret: str, config: Dict):
        self.api_key = api_key
        self.secret = secret
        self.config = config
        self.websocket = None
        self.is_connected = False
        
    @abstractmethod
    async def connect(self) -> bool:
        """Establish WebSocket connection to exchange"""
        pass
    
    @abstractmethod
    async def disconnect(self) -> bool:
        """Close WebSocket connection"""
        pass
    
    @abstractmethod
    async def subscribe_to_order_book(self, symbol: str) -> None:
        """Subscribe to order book updates for symbol"""
        pass
    
    @abstractmethod
    async def subscribe_to_mark_price(self, symbol: str) -> None:
        """Subscribe to mark price updates for symbol"""
        pass
    
    @abstractmethod
    async def subscribe_to_funding_rate(self, symbol: str) -> None:
        """Subscribe to funding rate updates for symbol"""
        pass
    
    @abstractmethod
    async def place_order(self, order: Order) -> OrderResponse:
        """Place an order on the exchange"""
        pass
    
    @abstractmethod
    async def cancel_order(self, order_id: str, symbol: str) -> bool:
        """Cancel an order"""
        pass
    
    @abstractmethod
    async def get_account_info(self) -> AccountInfo:
        """Get account balance and position information"""
        pass
    
    @abstractmethod
    def calculate_fee(self, amount: float, side: OrderSide) -> float:
        """Calculate trading fees for given amount and side"""
        pass
    
    @abstractmethod
    def get_min_order_size(self, symbol: str) -> float:
        """Get minimum order size for symbol"""
        pass
```

## 4. Market Data Hub Implementation

### Central Aggregation Component
```python
import asyncio
import logging
from collections import defaultdict
from typing import Dict, List, Tuple

class MarketDataHub:
    def __init__(self):
        self.logger = logging.getLogger(__name__)
        self.order_books: Dict[str, Dict[str, OrderBook]] = defaultdict(dict)  # symbol -> exchange -> book
        self.mark_prices: Dict[str, Dict[str, MarkPrice]] = defaultdict(dict)  # symbol -> exchange -> mark_price
        self.funding_rates: Dict[str, Dict[str, FundingRate]] = defaultdict(dict)  # symbol -> exchange -> funding_rate
        self.data_lock = asyncio.Lock()
        
    async def update_order_book(self, exchange: str, symbol: str, book: OrderBook) -> None:
        """Update order book for specific exchange/symbol"""
        async with self.data_lock:
            self.order_books[symbol][exchange] = book
            self.logger.debug(f"Updated order book for {exchange}:{symbol}")
    
    async def update_mark_price(self, exchange: str, symbol: str, mark_price: MarkPrice) -> None:
        """Update mark price for specific exchange/symbol"""
        async with self.data_lock:
            self.mark_prices[symbol][exchange] = mark_price
            self.logger.debug(f"Updated mark price for {exchange}:{symbol}")
    
    async def update_funding_rate(self, exchange: str, symbol: str, funding_rate: FundingRate) -> None:
        """Update funding rate for specific exchange/symbol"""
        async with self.data_lock:
            self.funding_rates[symbol][exchange] = funding_rate
            self.logger.debug(f"Updated funding rate for {exchange}:{symbol}")
    
    def get_best_bid_ask(self, symbol: str) -> Dict[str, Tuple[float, float]]:
        """Get best bid/ask across all exchanges for a symbol"""
        async with self.data_lock:
            result = {}
            for exchange, book in self.order_books[symbol].items():
                best_bid = book.bids[0].price if book.bids else 0.0
                best_ask = book.asks[0].price if book.asks else float('inf')
                result[exchange] = (best_bid, best_ask)
            return result
    
    def get_cross_exchange_spread(self, symbol: str) -> SpreadAnalysis:
        """Calculate spreads between exchanges for a symbol"""
        async with self.data_lock:
            best_bids = {}
            best_asks = {}
            
            for exchange, book in self.order_books[symbol].items():
                if book.bids:
                    best_bids[exchange] = book.bids[0].price
                if book.asks:
                    best_asks[exchange] = book.asks[0].price
            
            if not best_bids or not best_asks:
                return SpreadAnalysis.empty()
            
            best_bid_exchange = max(best_bids.items(), key=lambda x: x[1])
            best_ask_exchange = min(best_asks.items(), key=lambda x: x[1])
            
            return SpreadAnalysis(
                symbol=symbol,
                buy_exchange=best_ask_exchange[0],
                sell_exchange=best_bid_exchange[0],
                buy_price=best_ask_exchange[1],
                sell_price=best_bid_exchange[1],
                gross_spread=best_bid_exchange[1] - best_ask_exchange[1]
            )

@dataclass
class SpreadAnalysis:
    symbol: str
    buy_exchange: str
    sell_exchange: str
    buy_price: float
    sell_price: float
    gross_spread: float
    
    @classmethod
    def empty(cls):
        return cls("", "", "", 0.0, 0.0, 0.0)
```

## 5. Arbitrage Detection Engine

### Core Detection Logic
```python
import math
from typing import List, Optional
from decimal import Decimal

class ArbitrageEngine:
    def __init__(self, market_data_hub: MarketDataHub, risk_manager: RiskManager, config: Config):
        self.market_data_hub = market_data_hub
        self.risk_manager = risk_manager
        self.config = config
        self.opportunities: List[ArbitrageOpportunity] = []
        self.logger = logging.getLogger(__name__)
    
    async def detect_opportunities(self) -> List[ArbitrageOpportunity]:
        """Detect arbitrage opportunities across all symbols/exchanges"""
        opportunities = []
        
        # Get all symbols being monitored
        symbols = set(list(self.market_data_hub.order_books.keys()))
        
        for symbol in symbols:
            # Calculate cross-exchange spreads
            spread_analysis = self.market_data_hub.get_cross_exchange_spread(symbol)
            
            if spread_analysis.gross_spread <= 0:
                continue  # No arbitrage opportunity
            
            # Calculate fee-adjusted spread
            buy_fee = self.calculate_fee_adjustment(
                spread_analysis.buy_exchange, 
                spread_analysis.buy_price, 
                spread_analysis.sell_price - spread_analysis.buy_price,  # position size estimation
                OrderSide.BUY
            )
            
            sell_fee = self.calculate_fee_adjustment(
                spread_analysis.sell_exchange, 
                spread_analysis.sell_price, 
                spread_analysis.sell_price - spread_analysis.buy_price,  # position size estimation
                OrderSide.SELL
            )
            
            net_spread = spread_analysis.gross_spread - (buy_fee + sell_fee)
            
            # Check minimum profitability threshold
            if net_spread < self.config.MIN_NET_SPREAD_THRESHOLD:
                continue
            
            # Validate liquidity for target position size
            position_size = self.config.TARGET_POSITION_SIZE
            liquidity_check = await self.validate_liquidity(
                spread_analysis.buy_exchange, 
                symbol, 
                OrderSide.BUY, 
                position_size
            )
            
            if not liquidity_check.sufficient:
                continue
            
            # Calculate funding rate differential if available
            funding_diff = await self.calculate_funding_rate_differential(
                symbol, 
                spread_analysis.sell_exchange, 
                spread_analysis.buy_exchange
            )
            
            # Create opportunity
            opportunity = ArbitrageOpportunity(
                id=self.generate_opportunity_id(),
                symbol=symbol,
                buy_exchange=spread_analysis.buy_exchange,
                sell_exchange=spread_analysis.sell_exchange,
                buy_price=spread_analysis.buy_price,
                sell_price=spread_analysis.sell_price,
                gross_spread=spread_analysis.gross_spread,
                net_spread=net_spread,
                funding_differential=funding_diff,
                position_size=position_size,
                estimated_profit=net_spread * position_size,
                liquidity_available=True,
                timestamp=datetime.utcnow(),
                confidence_score=self.calculate_confidence_score(
                    symbol, 
                    spread_analysis.buy_exchange, 
                    spread_analysis.sell_exchange
                )
            )
            
            # Run risk validation
            if await self.risk_manager.validate_opportunity(opportunity):
                opportunities.append(opportunity)
        
        return opportunities
    
    def calculate_fee_adjustment(self, exchange: str, price: float, quantity: float, side: OrderSide) -> float:
        """Calculate fee adjustment for order"""
        # Get the appropriate adapter for this exchange
        adapter = self.get_exchange_adapter(exchange)
        fee_amount = adapter.calculate_fee(quantity * price, side)
        # Convert fee to spread equivalent
        return fee_amount / quantity
    
    async def validate_liquidity(self, exchange: str, symbol: str, side: OrderSide, size: float) -> LiquidityCheckResult:
        """Validate sufficient liquidity for target position size"""
        book = self.market_data_hub.order_books[symbol][exchange]
        
        if side == OrderSide.BUY:
            levels = book.asks
        else:
            levels = book.bids
            
        cumulative_size = 0.0
        avg_price = 0.0
        volume_at_target = 0.0
        
        for level in levels:
            if cumulative_size >= size:
                break
            available = min(level.quantity, size - cumulative_size)
            cumulative_size += available
            avg_price = (avg_price * (cumulative_size - available) + level.price * available) / cumulative_size
            if cumulative_size >= size:
                volume_at_target = available
        
        return LiquidityCheckResult(
            sufficient=cumulative_size >= size,
            available_size=cumulative_size,
            avg_execution_price=avg_price,
            volume_at_target_price=volume_at_target
        )
    
    async def calculate_funding_rate_differential(self, symbol: str, long_exchange: str, short_exchange: str) -> float:
        """Calculate annualized funding rate differential between exchanges"""
        long_rate = self.market_data_hub.funding_rates[symbol].get(long_exchange)
        short_rate = self.market_data_hub.funding_rates[symbol].get(short_exchange)
        
        if not long_rate or not short_rate:
            return 0.0  # Cannot calculate without both rates
            
        # Return annualized differential (rates are typically 8-hourly)
        return (long_rate.rate - short_rate.rate) * 3 * 365  # 3 funding periods per day * 365 days
    
    def calculate_confidence_score(self, symbol: str, buy_exchange: str, sell_exchange: str) -> float:
        """Calculate confidence score based on various factors"""
        # Factors affecting confidence:
        # - Spread size relative to recent volatility
        # - Trading volume on both exchanges
        # - Historical success rate of similar opportunities
        # - Time to next funding period
        
        # Simplified implementation - in practice this would be more sophisticated
        spread_analysis = self.market_data_hub.get_cross_exchange_spread(symbol)
        normalized_spread = spread_analysis.gross_spread / spread_analysis.buy_price  # Spread as percentage
        
        # Score between 0 and 1 based on normalized spread
        confidence = min(normalized_spread * 1000, 1.0)  # Adjust multiplier as needed
        return max(0.0, min(confidence, 1.0))

@dataclass
class LiquidityCheckResult:
    sufficient: bool
    available_size: float
    avg_execution_price: float
    volume_at_target_price: float
```

## 6. Risk Management Implementation

### Comprehensive Risk Controls
```python
class RiskManager:
    def __init__(self, config: RiskLimits, position_tracker: PositionTracker):
        self.config = config
        self.position_tracker = position_tracker
        self.daily_losses = 0.0
        self.max_daily_losses = config.max_daily_loss
        self.open_positions_value = 0.0
        self.max_exposure = config.max_total_exposure
        self.logger = logging.getLogger(__name__)
    
    async def validate_opportunity(self, opportunity: ArbitrageOpportunity) -> bool:
        """Validate arbitrage opportunity against all risk constraints"""
        # Check position limits for each exchange
        buy_pos = self.position_tracker.get_position(opportunity.buy_exchange, opportunity.symbol)
        sell_pos = self.position_tracker.get_position(opportunity.sell_exchange, opportunity.symbol)
        
        new_buy_pos = buy_pos.quantity + opportunity.position_size if buy_pos else opportunity.position_size
        new_sell_pos = sell_pos.quantity - opportunity.position_size if sell_pos else -opportunity.position_size
        
        if abs(new_buy_pos) > self.config.max_position_per_symbol:
            self.logger.warning(f"Position limit exceeded for {opportunity.buy_exchange}:{opportunity.symbol}")
            return False
            
        if abs(new_sell_pos) > self.config.max_position_per_symbol:
            self.logger.warning(f"Position limit exceeded for {opportunity.sell_exchange}:{opportunity.symbol}")
            return False
        
        # Check total portfolio exposure
        current_exposure = await self.get_total_portfolio_exposure()
        potential_new_exposure = current_exposure + (opportunity.buy_price * opportunity.position_size * 2)  # 2x for both sides
        
        if potential_new_exposure > self.config.max_total_exposure:
            self.logger.warning(f"Total exposure limit would be exceeded")
            return False
        
        # Check correlation risk with existing positions
        if await self.has_correlation_risk(opportunity):
            self.logger.warning(f"Correlation risk detected with existing positions")
            return False
        
        # Check maximum open arbitrages
        if len(self.position_tracker.get_open_arbitrages()) >= self.config.max_open_arbitrages:
            self.logger.warning("Maximum open arbitrages reached")
            return False
        
        return True
    
    async def get_total_portfolio_exposure(self) -> float:
        """Calculate total portfolio exposure across all positions"""
        total_exposure = 0.0
        positions = self.position_tracker.get_all_positions()
        
        for pos in positions:
            mark_price = self.get_current_mark_price(pos.exchange, pos.symbol)
            total_exposure += abs(pos.quantity) * mark_price if mark_price else abs(pos.quantity) * pos.entry_price
            
        return total_exposure
    
    async def has_correlation_risk(self, opportunity: ArbitrageOpportunity) -> bool:
        """Check if opportunity introduces unacceptable correlation risk"""
        # Check if this would increase concentration in a particular exchange or symbol
        existing_positions = self.position_tracker.get_all_positions()
        
        # Count positions on the same exchanges involved in this opportunity
        buy_exchange_count = sum(1 for p in existing_positions if p.exchange == opportunity.buy_exchange)
        sell_exchange_count = sum(1 for p in existing_positions if p.exchange == opportunity.sell_exchange)
        
        # If either exchange already has too many positions, flag as risky
        if buy_exchange_count >= 5 or sell_exchange_count >= 5:  # Threshold configurable
            return True
            
        return False
    
    def check_daily_loss_limit(self, new_loss: float) -> bool:
        """Check if taking this trade would exceed daily loss limit"""
        return (self.daily_losses + new_loss) <= self.max_daily_losses
    
    def update_daily_losses(self, realized_pnl: float):
        """Update daily loss tracking"""
        if realized_pnl < 0:
            self.daily_losses += abs(realized_pnl)
    
    async def enforce_circuit_breaker(self) -> bool:
        """Check if circuit breaker conditions are met"""
        total_exposure = await self.get_total_portfolio_exposure()
        drawdown = (total_exposure - self.initial_capital) / self.initial_capital if self.initial_capital > 0 else 0
        
        if abs(drawdown) > self.config.max_drawdown:
            self.logger.critical("Circuit breaker activated due to excessive drawdown")
            return True
            
        return False
```

## 7. Execution Engine Implementation

### Simultaneous Order Placement
```python
class ExecutionEngine:
    def __init__(self, adapters: Dict[str, ExchangeAdapter], risk_manager: RiskManager, config: Config):
        self.adapters = adapters
        self.risk_manager = risk_manager
        self.config = config
        self.active_orders: Dict[str, Order] = {}
        self.pending_executions: Dict[str, asyncio.Future] = {}
        self.logger = logging.getLogger(__name__)
    
    async def execute_arbitrage(self, opportunity: ArbitrageOpportunity) -> ExecutionResult:
        """Execute arbitrage trade across multiple exchanges simultaneously"""
        execution_id = self.generate_execution_id()
        self.logger.info(f"Starting arbitrage execution: {execution_id} for {opportunity.symbol}")
        
        # Create orders for both legs
        buy_order = Order(
            id=self.generate_order_id(),
            exchange=opportunity.buy_exchange,
            symbol=opportunity.symbol,
            side=OrderSide.BUY,
            quantity=opportunity.position_size,
            price=opportunity.buy_price,
            order_type=OrderType.LIMIT,
            timestamp=datetime.utcnow()
        )
        
        sell_order = Order(
            id=self.generate_order_id(),
            exchange=opportunity.sell_exchange,
            symbol=opportunity.symbol,
            side=OrderSide.SELL,
            quantity=opportunity.position_size,
            price=opportunity.sell_price,
            order_type=OrderType.LIMIT,
            timestamp=datetime.utcnow()
        )
        
        orders = [buy_order, sell_order]
        
        # Pre-execution risk validation
        if not await self.risk_manager.validate_opportunity(opportunity):
            self.logger.error(f"Opportunity failed pre-execution risk check: {opportunity.id}")
            return ExecutionResult(
                success=False,
                execution_id=execution_id,
                reason="Failed pre-execution risk validation",
                orders=orders
            )
        
        try:
            # Place orders simultaneously with timeout
            start_time = time.time()
            order_responses = await asyncio.wait_for(
                self.place_simultaneous_orders(orders),
                timeout=self.config.ORDER_PLACEMENT_TIMEOUT
            )
            
            self.logger.info(f"Orders placed successfully: {len(order_responses)} orders")
            
            # Monitor fills until completion or timeout
            fill_results = await asyncio.wait_for(
                self.monitor_fills(order_responses, execution_id),
                timeout=self.config.FILL_MONITORING_TIMEOUT
            )
            
            # Validate execution completeness
            execution_result = await self.validate_execution_completeness(fill_results, opportunity)
            
            if execution_result.success:
                self.logger.info(f"Successful arbitrage execution: {execution_id}")
            else:
                self.logger.warning(f"Incomplete execution: {execution_id}, initiating remediation")
                # Attempt remediation for partial fills
                execution_result = await self.handle_partial_execution(execution_result, opportunity)
            
            return execution_result
            
        except asyncio.TimeoutError:
            self.logger.error(f"Execution timed out: {execution_id}")
            # Cancel any unfilled orders
            await self.cancel_unfilled_orders(orders)
            # Emergency close if partial fill occurred
            await self.emergency_close_if_needed(opportunity.symbol, [opportunity.buy_exchange, opportunity.sell_exchange])
            
            return ExecutionResult(
                success=False,
                execution_id=execution_id,
                reason="Execution timeout",
                orders=orders
            )
        
        except Exception as e:
            self.logger.error(f"Execution error: {execution_id}, error: {str(e)}")
            # Attempt emergency close if positions are imbalanced
            await self.emergency_close_if_needed(opportunity.symbol, [opportunity.buy_exchange, opportunity.sell_exchange])
            
            return ExecutionResult(
                success=False,
                execution_id=execution_id,
                reason=f"Execution error: {str(e)}",
                orders=orders
            )
    
    async def place_simultaneous_orders(self, orders: List[Order]) -> List[OrderResponse]:
        """Place orders simultaneously across exchanges"""
        tasks = []
        for order in orders:
            adapter = self.adapters[order.exchange]
            task = asyncio.create_task(adapter.place_order(order))
            tasks.append(task)
        
        # Wait for all orders to be placed
        responses = await asyncio.gather(*tasks, return_exceptions=True)
        
        # Process responses and handle exceptions
        order_responses = []
        for i, response in enumerate(responses):
            if isinstance(response, Exception):
                self.logger.error(f"Failed to place order {orders[i].id}: {str(response)}")
                # Still add to active orders to track that we attempted placement
                self.active_orders[orders[i].id] = orders[i]
                orders[i].status = OrderStatus.REJECTED
            else:
                order_responses.append(response)
                orders[i].status = OrderStatus.PLACED
                self.active_orders[orders[i].id] = orders[i]
        
        return order_responses
    
    async def monitor_fills(self, order_responses: List[OrderResponse], execution_id: str) -> List[Fill]:
        """Monitor orders until filled or timeout"""
        fills = []
        remaining_orders = {resp.order_id: resp for resp in order_responses if not resp.is_filled}
        
        start_time = time.time()
        while remaining_orders and (time.time() - start_time) < self.config.FILL_MONITORING_TIMEOUT:
            await asyncio.sleep(0.01)  # 10ms polling interval
            
            for order_id in list(remaining_orders.keys()):
                response = remaining_orders[order_id]
                adapter = self.adapters[response.exchange]
                
                # Get updated order status
                updated_response = await adapter.get_order_status(order_id)
                
                if updated_response.status == OrderStatus.FILLED:
                    fills.extend(updated_response.fills)
                    del remaining_orders[order_id]
                elif updated_response.status == OrderStatus.PARTIAL_FILL:
                    fills.extend(updated_response.new_fills)
                elif updated_response.status in [OrderStatus.CANCELLED, OrderStatus.REJECTED]:
                    del remaining_orders[order_id]
        
        # If orders remain unfilled after timeout, cancel them
        for order_id in remaining_orders:
            adapter = self.adapters[remaining_orders[order_id].exchange]
            await adapter.cancel_order(order_id, remaining_orders[order_id].symbol)
        
        return fills
    
    async def validate_execution_completeness(self, fills: List[Fill], opportunity: ArbitrageOpportunity) -> ExecutionResult:
        """Validate that execution was completed as expected"""
        buy_fills = [f for f in fills if f.side == OrderSide.BUY and f.exchange == opportunity.buy_exchange]
        sell_fills = [f for f in fills if f.side == OrderSide.SELL and f.exchange == opportunity.sell_exchange]
        
        buy_filled_qty = sum(f.quantity for f in buy_fills)
        sell_filled_qty = sum(f.quantity for f in sell_fills)
        
        # Check if both sides filled adequately
        min_expected_fill = opportunity.position_size * self.config.MIN_FILL_RATIO  # e.g., 95%
        
        buy_filled_sufficient = buy_filled_qty >= min_expected_fill
        sell_filled_sufficient = sell_filled_qty >= min_expected_fill
        
        if buy_filled_sufficient and sell_filled_sufficient:
            return ExecutionResult(
                success=True,
                fills=fills,
                buy_filled_ratio=buy_filled_qty/opportunity.position_size,
                sell_filled_ratio=sell_filled_qty/opportunity.position_size
            )
        else:
            return ExecutionResult(
                success=False,
                fills=fills,
                buy_filled_ratio=buy_filled_qty/opportunity.position_size,
                sell_filled_ratio=sell_filled_qty/opportunity.position_size,
                reason=f"Insufficient fill: Buy {buy_filled_qty}/{opportunity.position_size}, Sell {sell_filled_qty}/{opportunity.position_size}"
            )
    
    async def handle_partial_execution(self, result: ExecutionResult, opportunity: ArbitrageOpportunity) -> ExecutionResult:
        """Handle partial fills and attempt remediation"""
        buy_filled_qty = sum(f.quantity for f in result.fills if f.side == OrderSide.BUY)
        sell_filled_qty = sum(f.quantity for f in result.fills if f.side == OrderSide.SELL)
        
        position_imbalance = abs(buy_filled_qty - sell_filled_qty)
        
        if position_imbalance > self.config.MAX_POSITION_IMBALANCE:
            # Position imbalance exceeds threshold, initiate emergency close
            self.logger.warning(f"Position imbalance detected: {position_imbalance}, initiating emergency close")
            close_result = await self.emergency_close(
                opportunity.symbol,
                [opportunity.buy_exchange, opportunity.sell_exchange]
            )
            
            return ExecutionResult(
                success=False,
                fills=result.fills,
                reason="Position imbalance exceeded threshold, emergency close executed",
                emergency_close_result=close_result
            )
        else:
            # Accept partial fill as within tolerance
            self.logger.info(f"Partial fill accepted: imbalance {position_imbalance} within tolerance")
            return ExecutionResult(
                success=True,
                fills=result.fills,
                notes=f"Partial fill accepted, imbalance: {position_imbalance}"
            )
    
    async def emergency_close(self, symbol: str, exchanges: List[str]) -> CloseResult:
        """Emergency close positions on specified exchanges"""
        self.logger.warning(f"Initiating emergency close for {symbol} on exchanges: {exchanges}")
        
        tasks = []
        for exchange in exchanges:
            pos = self.position_tracker.get_position(exchange, symbol)
            if pos and pos.quantity != 0:
                # Create closing order
                side = OrderSide.BUY if pos.quantity < 0 else OrderSide.SELL
                quantity = abs(pos.quantity)
                
                close_order = Order(
                    id=self.generate_order_id(),
                    exchange=exchange,
                    symbol=symbol,
                    side=side,
                    quantity=quantity,
                    price=0.0,  # Market order
                    order_type=OrderType.MARKET,
                    timestamp=datetime.utcnow()
                )
                
                adapter = self.adapters[exchange]
                task = asyncio.create_task(adapter.place_order(close_order))
                tasks.append(task)
        
        if tasks:
            results = await asyncio.gather(*tasks, return_exceptions=True)
            return CloseResult(success=True, close_orders=len(tasks), results=results)
        else:
            return CloseResult(success=True, close_orders=0, results=[])

@dataclass
class ExecutionResult:
    success: bool
    execution_id: Optional[str] = None
    reason: Optional[str] = None
    fills: List[Fill] = None
    buy_filled_ratio: float = 0.0
    sell_filled_ratio: float = 0.0
    notes: Optional[str] = None
    orders: List[Order] = None
    emergency_close_result: Optional[CloseResult] = None

@dataclass
class CloseResult:
    success: bool
    close_orders: int
    results: List
```

## 8. Configuration Management

### System Configuration
```python
from dataclasses import dataclass
from typing import Dict, List

@dataclass
class SystemConfig:
    # General settings
    log_level: str = "INFO"
    heartbeat_interval: int = 30  # seconds
    
    # Arbitrage settings
    min_net_spread_threshold: float = 0.001  # 0.1%
    target_position_size: float = 0.1
    max_position_imbalance: float = 0.01  # 1% of target position
    min_fill_ratio: float = 0.95  # 95% minimum fill
    
    # Timeout settings
    order_placement_timeout: float = 5.0  # seconds
    fill_monitoring_timeout: float = 30.0  # seconds
    websocket_reconnect_delay: float = 5.0  # seconds
    
    # Exchange settings
    exchanges: List[str] = None  # ["Binance", "Bybit", "OKX", ...]
    symbols: List[str] = None  # ["BTCUSDT", "ETHUSDT", ...]

@dataclass
class ExchangeCredentials:
    api_keys: Dict[str, str]  # exchange -> api_key
    secrets: Dict[str, str]   # exchange -> secret
    passphrases: Dict[str, str] = None  # For exchanges that require passphrase

@dataclass
class RiskConfig:
    max_position_per_symbol: float = 10.0
    max_total_exposure: float = 1000000.0  # $1M
    max_daily_loss: float = 50000.0  # $50k
    max_drawdown: float = 0.10  # 10%
    max_open_arbitrages: int = 20
    correlation_threshold: float = 0.7
```

## 9. Error Handling and Monitoring

### Error Recovery Patterns
```python
class ErrorHandler:
    def __init__(self, execution_engine: ExecutionEngine, risk_manager: RiskManager):
        self.execution_engine = execution_engine
        self.risk_manager = risk_manager
        self.logger = logging.getLogger(__name__)
    
    async def handle_websocket_error(self, exchange: str, error: Exception):
        """Handle WebSocket connection errors"""
        self.logger.error(f"WebSocket error for {exchange}: {str(error)}")
        
        # Attempt reconnection with exponential backoff
        await self.reconnect_with_backoff(exchange)
    
    async def reconnect_with_backoff(self, exchange: str, max_retries: int = 5):
        """Reconnect to exchange with exponential backoff"""
        for attempt in range(max_retries):
            try:
                adapter = self.execution_engine.adapters[exchange]
                await adapter.disconnect()
                await asyncio.sleep(min(2 ** attempt, 60))  # Max 1 minute delay
                success = await adapter.connect()
                
                if success:
                    self.logger.info(f"Successfully reconnected to {exchange} after {attempt + 1} attempts")
                    return
            except Exception as e:
                self.logger.error(f"Reconnection attempt {attempt + 1} failed for {exchange}: {str(e)}")
        
        self.logger.critical(f"Failed to reconnect to {exchange} after {max_retries} attempts")
        # Trigger circuit breaker or alert
        await self.risk_manager.enforce_circuit_breaker()
    
    async def handle_order_failure(self, order: Order, error: Exception):
        """Handle order placement/cancellation failures"""
        self.logger.error(f"Order failure for {order.id} on {order.exchange}: {str(error)}")
        
        # If it was a buy order that failed, try to close any corresponding sell position
        if order.side == OrderSide.BUY:
            # Look for corresponding sell position that might be exposed
            pass  # Implementation depends on tracking mechanism
        
        # Record failure for analysis
        self.record_failure(order, error)
    
    def record_failure(self, order: Order, error: Exception):
        """Record order failure for later analysis"""
        failure_record = {
            'timestamp': datetime.utcnow(),
            'order_id': order.id,
            'exchange': order.exchange,
            'symbol': order.symbol,
            'side': order.side.value,
            'error': str(error),
            'error_type': type(error).__name__
        }
        
        # Store in database or monitoring system
        self.store_failure_record(failure_record)
```

This technical specification provides a comprehensive blueprint for implementing the multi-exchange crypto perpetual futures arbitrage system. It covers all major components including data models, core engines, risk management, execution logic, and error handling.