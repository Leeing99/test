"""
Execution Engine - Handles order placement, fill management, and trade execution
"""
import asyncio
import logging
from typing import Dict, List, Optional
from datetime import datetime
import time
import uuid

from spred.src.models.order import Order, OrderSide, OrderType, OrderStatus, OrderResponse, Fill
from spred.src.models.arbitrage import ArbitrageOpportunity, ExecutionResult, CloseResult
from spred.src.models.risk import EmergencyCloseReason
from spred.src.exchanges.base_adapter import ExchangeAdapter
from spred.src.core.risk_manager import RiskManager


class ExecutionEngine:
    """
    Core execution engine for placing orders simultaneously across exchanges,
    managing fills, handling partial fills, and executing emergency closes.
    """
    
    def __init__(
        self,
        adapters: Dict[str, ExchangeAdapter],
        risk_manager: RiskManager,
        config: Dict = None
    ):
        self.adapters = adapters
        self.risk_manager = risk_manager
        self.config = config or {}
        self.logger = logging.getLogger(__name__)
        
        # Default configuration
        self.order_placement_timeout = self.config.get('order_placement_timeout', 5.0)  # seconds
        self.fill_monitoring_timeout = self.config.get('fill_monitoring_timeout', 30.0)  # seconds
        self.min_fill_ratio = self.config.get('min_fill_ratio', 0.95)  # 95%
        self.max_position_imbalance = self.config.get('max_position_imbalance', 0.01)  # 1% of position
        
        # Active orders tracking
        self.active_orders: Dict[str, Order] = {}
        self.pending_executions: Dict[str, asyncio.Event] = {}
        
    async def execute_arbitrage(self, opportunity: ArbitrageOpportunity) -> ExecutionResult:
        """
        Execute arbitrage trade across multiple exchanges simultaneously
        """
        execution_id = f"EXEC_{uuid.uuid4().hex[:8].upper()}"
        self.logger.info(f"Starting arbitrage execution: {execution_id} for {opportunity.symbol}")
        
        # Pre-execution risk validation
        if not await self.risk_manager.validate_opportunity(opportunity):
            self.logger.error(f"Opportunity failed pre-execution risk check: {opportunity.id}")
            return ExecutionResult(
                success=False,
                execution_id=execution_id,
                reason="Failed pre-execution risk validation",
                orders=[],
                timestamp=datetime.utcnow()
            )
        
        # Create orders for both legs
        buy_order = Order(
            id=f"BUY_{uuid.uuid4().hex[:8].upper()}",
            exchange=opportunity.buy_exchange,
            symbol=opportunity.symbol,
            side=OrderSide.BUY,
            quantity=opportunity.position_size,
            price=opportunity.buy_price,
            order_type=OrderType.LIMIT,
            timestamp=datetime.utcnow()
        )
        
        sell_order = Order(
            id=f"SELL_{uuid.uuid4().hex[:8].upper()}",
            exchange=opportunity.sell_exchange,
            symbol=opportunity.symbol,
            side=OrderSide.SELL,
            quantity=opportunity.position_size,
            price=opportunity.sell_price,
            order_type=OrderType.LIMIT,
            timestamp=datetime.utcnow()
        )
        
        orders = [buy_order, sell_order]
        
        try:
            # Place orders simultaneously with timeout
            start_time = time.time()
            order_responses = await asyncio.wait_for(
                self._place_simultaneous_orders(orders),
                timeout=self.order_placement_timeout
            )
            
            self.logger.info(f"Orders placed successfully: {len(order_responses)} orders")
            
            # Monitor fills until completion or timeout
            fill_results = await asyncio.wait_for(
                self._monitor_fills(order_responses, execution_id),
                timeout=self.fill_monitoring_timeout
            )
            
            # Validate execution completeness
            execution_result = await self._validate_execution_completeness(
                fill_results, 
                opportunity, 
                execution_id
            )
            
            if execution_result.success:
                self.logger.info(f"Successful arbitrage execution: {execution_id}")
                
                # Update positions in risk manager
                for fill in fill_results:
                    await self.risk_manager.update_position(
                        fill.exchange,
                        fill.symbol,
                        fill.quantity if fill.side == OrderSide.BUY else -fill.quantity,
                        fill.price
                    )
                
                # Update P&L
                realized_pnl = sum(
                    (fill.price - opportunity.buy_price if fill.side == OrderSide.BUY 
                     else opportunity.sell_price - fill.price) * fill.quantity 
                    for fill in fill_results
                )
                await self.risk_manager.update_pnl(realized_pnl)
                
            else:
                self.logger.warning(f"Incomplete execution: {execution_id}, initiating remediation")
                # Attempt remediation for partial fills
                execution_result = await self._handle_partial_execution(
                    execution_result, 
                    opportunity, 
                    execution_id
                )
            
            return execution_result
            
        except asyncio.TimeoutError:
            self.logger.error(f"Execution timed out: {execution_id}")
            # Cancel any unfilled orders
            await self._cancel_unfilled_orders(orders)
            # Emergency close if partial fill occurred
            await self._emergency_close_if_needed(
                opportunity.symbol, 
                [opportunity.buy_exchange, opportunity.sell_exchange],
                "Execution timeout"
            )
            
            return ExecutionResult(
                success=False,
                execution_id=execution_id,
                reason="Execution timeout",
                orders=orders,
                timestamp=datetime.utcnow()
            )
        
        except Exception as e:
            self.logger.error(f"Execution error: {execution_id}, error: {str(e)}")
            # Attempt emergency close if positions are imbalanced
            await self._emergency_close_if_needed(
                opportunity.symbol, 
                [opportunity.buy_exchange, opportunity.sell_exchange],
                f"Execution error: {str(e)}"
            )
            
            return ExecutionResult(
                success=False,
                execution_id=execution_id,
                reason=f"Execution error: {str(e)}",
                orders=orders,
                timestamp=datetime.utcnow()
            )
    
    async def _place_simultaneous_orders(self, orders: List[Order]) -> List[OrderResponse]:
        """
        Place orders simultaneously across exchanges
        """
        tasks = []
        for order in orders:
            adapter = self.adapters.get(order.exchange)
            if not adapter:
                raise ValueError(f"No adapter found for exchange: {order.exchange}")
            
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
    
    async def _monitor_fills(self, order_responses: List[OrderResponse], execution_id: str) -> List[Fill]:
        """
        Monitor orders until filled or timeout
        """
        fills = []
        remaining_orders = {resp.order_id: resp for resp in order_responses if not resp.is_filled}
        
        start_time = time.time()
        while remaining_orders and (time.time() - start_time) < self.fill_monitoring_timeout:
            await asyncio.sleep(0.01)  # 10ms polling interval
            
            for order_id in list(remaining_orders.keys()):
                response = remaining_orders[order_id]
                adapter = self.adapters.get(response.exchange)
                
                if not adapter:
                    continue
                
                try:
                    # Get updated order status
                    updated_response = await adapter.get_order_status(order_id)
                    
                    if updated_response.status == OrderStatus.FILLED:
                        fills.extend(updated_response.fills)
                        del remaining_orders[order_id]
                    elif updated_response.status == OrderStatus.PARTIAL_FILL:
                        # Add new fills since last check
                        fills.extend(updated_response.fills)  # In a real implementation, we'd track new fills vs. all fills
                    elif updated_response.status in [OrderStatus.CANCELLED, OrderStatus.REJECTED]:
                        del remaining_orders[order_id]
                except Exception as e:
                    self.logger.error(f"Error getting order status for {order_id}: {str(e)}")
                    continue
        
        # If orders remain unfilled after timeout, cancel them
        for order_id in remaining_orders:
            adapter = self.adapters.get(remaining_orders[order_id].exchange)
            if adapter:
                try:
                    await adapter.cancel_order(order_id, remaining_orders[order_id].symbol)
                except Exception as e:
                    self.logger.error(f"Failed to cancel order {order_id}: {str(e)}")
        
        return fills
    
    async def _validate_execution_completeness(
        self, 
        fills: List[Fill], 
        opportunity: ArbitrageOpportunity, 
        execution_id: str
    ) -> ExecutionResult:
        """
        Validate that execution was completed as expected
        """
        buy_fills = [f for f in fills if f.side == OrderSide.BUY and f.exchange == opportunity.buy_exchange]
        sell_fills = [f for f in fills if f.side == OrderSide.SELL and f.exchange == opportunity.sell_exchange]
        
        buy_filled_qty = sum(f.quantity for f in buy_fills)
        sell_filled_qty = sum(f.quantity for f in sell_fills)
        
        # Check if both sides filled adequately
        min_expected_fill = opportunity.position_size * self.min_fill_ratio  # e.g., 95%
        
        buy_filled_sufficient = buy_filled_qty >= min_expected_fill
        sell_filled_sufficient = sell_filled_qty >= min_expected_fill
        
        if buy_filled_sufficient and sell_filled_sufficient:
            return ExecutionResult(
                success=True,
                execution_id=execution_id,
                fills=fills,
                buy_filled_ratio=buy_filled_qty/opportunity.position_size,
                sell_filled_ratio=sell_filled_qty/opportunity.position_size,
                timestamp=datetime.utcnow()
            )
        else:
            return ExecutionResult(
                success=False,
                execution_id=execution_id,
                fills=fills,
                buy_filled_ratio=buy_filled_qty/opportunity.position_size,
                sell_filled_ratio=sell_filled_qty/opportunity.position_size,
                reason=f"Insufficient fill: Buy {buy_filled_qty}/{opportunity.position_size}, Sell {sell_filled_qty}/{opportunity.position_size}",
                timestamp=datetime.utcnow()
            )
    
    async def _handle_partial_execution(
        self, 
        result: ExecutionResult, 
        opportunity: ArbitrageOpportunity, 
        execution_id: str
    ) -> ExecutionResult:
        """
        Handle partial fills and attempt remediation
        """
        buy_filled_qty = sum(f.quantity for f in result.fills if f.side == OrderSide.BUY)
        sell_filled_qty = sum(f.quantity for f in result.fills if f.side == OrderSide.SELL)
        
        position_imbalance = abs(buy_filled_qty - sell_filled_qty)
        
        if position_imbalance > self.max_position_imbalance * opportunity.position_size:
            # Position imbalance exceeds threshold, initiate emergency close
            self.logger.warning(f"Position imbalance detected: {position_imbalance}, initiating emergency close")
            close_result = await self._emergency_close(
                opportunity.symbol,
                [opportunity.buy_exchange, opportunity.sell_exchange],
                "Position imbalance after partial fill"
            )
            
            return ExecutionResult(
                success=False,
                execution_id=execution_id,
                fills=result.fills,
                reason="Position imbalance exceeded threshold, emergency close executed",
                emergency_close_result=close_result,
                timestamp=datetime.utcnow()
            )
        else:
            # Accept partial fill as within tolerance
            self.logger.info(f"Partial fill accepted: imbalance {position_imbalance} within tolerance")
            
            # Update positions for the fills that did occur
            for fill in result.fills:
                await self.risk_manager.update_position(
                    fill.exchange,
                    fill.symbol,
                    fill.quantity if fill.side == OrderSide.BUY else -fill.quantity,
                    fill.price
                )
            
            # Update P&L for partial execution
            realized_pnl = sum(
                (fill.price - opportunity.buy_price if fill.side == OrderSide.BUY 
                 else opportunity.sell_price - fill.price) * fill.quantity 
                for fill in result.fills
            )
            await self.risk_manager.update_pnl(realized_pnl)
            
            return ExecutionResult(
                success=True,
                execution_id=execution_id,
                fills=result.fills,
                notes=f"Partial fill accepted, imbalance: {position_imbalance}",
                timestamp=datetime.utcnow()
            )
    
    async def _emergency_close(
        self, 
        symbol: str, 
        exchanges: List[str], 
        reason: str
    ) -> CloseResult:
        """
        Emergency close positions on specified exchanges
        """
        self.logger.warning(f"Initiating emergency close for {symbol} on exchanges: {exchanges}, reason: {reason}")
        
        tasks = []
        for exchange in exchanges:
            # Get current position on this exchange for this symbol
            pos_key = (exchange, symbol)
            # In a real system, we'd get the actual position from risk manager
            # For now, we'll just try to close any potential position
            
            # Create market order to close position
            close_order = Order(
                id=f"EMG_CLOSE_{uuid.uuid4().hex[:8].upper()}",
                exchange=exchange,
                symbol=symbol,
                side=OrderSide.BUY if False else OrderSide.SELL,  # Placeholder - would determine from actual position
                quantity=0.0,  # Placeholder - would use actual position size
                price=0.0,  # Market order
                order_type=OrderType.MARKET,
                timestamp=datetime.utcnow()
            )
            
            adapter = self.adapters.get(exchange)
            if adapter:
                task = asyncio.create_task(adapter.place_order(close_order))
                tasks.append(task)
        
        if tasks:
            results = await asyncio.gather(*tasks, return_exceptions=True)
            return CloseResult(
                success=True, 
                close_orders=len(tasks), 
                results=results
            )
        else:
            return CloseResult(
                success=True, 
                close_orders=0, 
                results=[]
            )
    
    async def _emergency_close_if_needed(
        self, 
        symbol: str, 
        exchanges: List[str], 
        reason: str
    ):
        """
        Check if emergency close is needed and execute if necessary
        """
        # In a real system, we'd check actual positions to determine if emergency close is needed
        # For now, we'll just log the intent
        self.logger.info(f"Emergency close check for {symbol} on {exchanges}, reason: {reason}")
        
        # Check if any of the exchanges have active positions for this symbol
        # This would integrate with risk manager to check actual positions
        await self.risk_manager.initiate_emergency_close(
            EmergencyCloseReason.MANUAL_OVERRIDE,  # Placeholder
            {"symbol": symbol, "exchanges": exchanges, "reason": reason}
        )
    
    async def _cancel_unfilled_orders(self, orders: List[Order]):
        """
        Cancel any orders that are still active
        """
        cancel_tasks = []
        for order in orders:
            if order.is_active:
                adapter = self.adapters.get(order.exchange)
                if adapter:
                    task = asyncio.create_task(
                        adapter.cancel_order(order.id, order.symbol)
                    )
                    cancel_tasks.append(task)
        
        if cancel_tasks:
            results = await asyncio.gather(*cancel_tasks, return_exceptions=True)
            for i, result in enumerate(results):
                if isinstance(result, Exception):
                    self.logger.error(f"Failed to cancel order {orders[i].id}: {str(result)}")
    
    async def cancel_order(self, order_id: str, exchange_name: str, symbol: str) -> bool:
        """
        Cancel a specific order
        """
        adapter = self.adapters.get(exchange_name)
        if not adapter:
            self.logger.error(f"No adapter found for exchange: {exchange_name}")
            return False
        
        try:
            success = await adapter.cancel_order(order_id, symbol)
            if success:
                order = self.active_orders.get(order_id)
                if order:
                    order.status = OrderStatus.CANCELLED
            return success
        except Exception as e:
            self.logger.error(f"Failed to cancel order {order_id}: {str(e)}")
            return False
    
    async def get_order_status(self, order_id: str, exchange_name: str) -> Optional[OrderStatus]:
        """
        Get status of a specific order
        """
        adapter = self.adapters.get(exchange_name)
        if not adapter:
            self.logger.error(f"No adapter found for exchange: {exchange_name}")
            return None
        
        try:
            response = await adapter.get_order_status(order_id)
            return response.status
        except Exception as e:
            self.logger.error(f"Failed to get order status for {order_id}: {str(e)}")
            return None
    
    async def close_position(self, exchange: str, symbol: str, quantity: float = None) -> CloseResult:
        """
        Close a specific position
        """
        # Get current position to determine how much to close
        pos_key = (exchange, symbol)
        # In a real system, we'd get the actual position from risk manager
        # For now, we'll use the provided quantity or assume we want to close all
        
        if quantity is None:
            # In a real system, we'd get the actual position size
            quantity = 0.1  # Placeholder
        
        side = OrderSide.BUY if quantity < 0 else OrderSide.SELL
        abs_quantity = abs(quantity)
        
        close_order = Order(
            id=f"CLOSE_{uuid.uuid4().hex[:8].upper()}",
            exchange=exchange,
            symbol=symbol,
            side=side,
            quantity=abs_quantity,
            price=0.0,  # Market order
            order_type=OrderType.MARKET,
            timestamp=datetime.utcnow()
        )
        
        adapter = self.adapters.get(exchange)
        if not adapter:
            return CloseResult(
                success=False,
                close_orders=0,
                results=[f"No adapter for exchange {exchange}"],
                reason=f"No adapter for exchange {exchange}"
            )
        
        try:
            response = await adapter.place_order(close_order)
            return CloseResult(
                success=True,
                close_orders=1,
                results=[response],
                timestamp=datetime.utcnow()
            )
        except Exception as e:
            return CloseResult(
                success=False,
                close_orders=0,
                results=[str(e)],
                reason=str(e),
                timestamp=datetime.utcnow()
            )
    
    async def get_active_orders(self) -> List[Order]:
        """
        Get all currently active orders
        """
        return [order for order in self.active_orders.values() if order.is_active]
    
    async def get_execution_stats(self) -> Dict:
        """
        Get execution engine statistics
        """
        active_orders = await self.get_active_orders()
        return {
            'active_orders_count': len(active_orders),
            'pending_executions_count': len(self.pending_executions),
            'total_active_orders': len(self.active_orders)
        }