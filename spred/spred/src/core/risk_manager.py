"""
Risk Manager - Comprehensive risk controls for the arbitrage system
"""
import asyncio
import logging
from typing import Dict, List, Optional, Tuple
from datetime import datetime, timedelta
from enum import Enum

from spred.src.models.order import Order, OrderSide
from spred.src.models.position import Position
from spred.src.models.arbitrage import ArbitrageOpportunity, RiskCheckResult
from spred.src.models.risk import (
    RiskLimits, 
    RiskEvent, 
    AlertSeverity, 
    EmergencyCloseReason, 
    RiskAlert,
    PortfolioRiskMetrics,
    PositionRiskMetrics,
    EmergencyCloseResult
)


class RiskCheckType(Enum):
    POSITION_LIMIT = "position_limit"
    PORTFOLIO_EXPOSURE = "portfolio_exposure"
    DAILY_LOSS = "daily_loss"
    MAX_DRAWDOWN = "max_drawdown"
    CORRELATION = "correlation"
    LIQUIDITY = "liquidity"
    VOLATILITY = "volatility"


class RiskManager:
    """
    Comprehensive risk management system for the arbitrage trading system.
    Handles pre-trade validation, in-flight monitoring, and post-trade reconciliation.
    """
    
    def __init__(self, risk_limits: RiskLimits):
        self.risk_limits = risk_limits
        self.logger = logging.getLogger(__name__)
        
        # Position tracking
        self.positions: Dict[Tuple[str, str], Position] = {}  # (exchange, symbol) -> Position
        self.daily_losses = 0.0
        self.initial_capital = 0.0
        self.current_equity = 0.0
        
        # Risk monitoring
        self.risk_events: List[RiskEvent] = []
        self.alerts: List[RiskAlert] = []
        self.circuit_breakers_triggered = False
        
        # Performance tracking
        self.daily_pnl = 0.0
        self.total_pnl = 0.0
        
    async def validate_opportunity(self, opportunity: ArbitrageOpportunity) -> bool:
        """
        Validate arbitrage opportunity against all risk constraints
        """
        checks = [
            await self._check_position_limits(opportunity),
            await self._check_portfolio_exposure(opportunity),
            await self._check_correlation_risk(opportunity),
            await self._check_liquidity_risk(opportunity),
            await self._check_volatility_adjusted_size(opportunity)
        ]
        
        # All checks must pass
        return all(check.approved for check in checks)
    
    async def _check_position_limits(self, opportunity: ArbitrageOpportunity) -> RiskCheckResult:
        """
        Check position limits for both exchanges involved in the opportunity
        """
        # Check buy exchange position
        buy_pos_key = (opportunity.buy_exchange, opportunity.symbol)
        current_buy_pos = self.positions.get(buy_pos_key, Position(
            symbol=opportunity.symbol,
            exchange=opportunity.buy_exchange,
            quantity=0.0,
            entry_price=0.0
        ))
        
        new_buy_pos = current_buy_pos.quantity + opportunity.position_size
        if abs(new_buy_pos) > self.risk_limits.max_position_per_symbol:
            self._create_risk_event(
                RiskCheckType.POSITION_LIMIT,
                AlertSeverity.HIGH,
                f"Position limit would be exceeded on {opportunity.buy_exchange}",
                opportunity.buy_exchange,
                opportunity.symbol,
                abs(new_buy_pos),
                self.risk_limits.max_position_per_symbol
            )
            return RiskCheckResult(
                approved=False,
                check_type=RiskCheckType.POSITION_LIMIT.value,
                message=f"Position limit exceeded on {opportunity.buy_exchange}: {abs(new_buy_pos)} > {self.risk_limits.max_position_per_symbol}",
                current_value=abs(new_buy_pos),
                limit_value=self.risk_limits.max_position_per_symbol
            )
        
        # Check sell exchange position
        sell_pos_key = (opportunity.sell_exchange, opportunity.symbol)
        current_sell_pos = self.positions.get(sell_pos_key, Position(
            symbol=opportunity.symbol,
            exchange=opportunity.sell_exchange,
            quantity=0.0,
            entry_price=0.0
        ))
        
        new_sell_pos = current_sell_pos.quantity - opportunity.position_size
        if abs(new_sell_pos) > self.risk_limits.max_position_per_symbol:
            self._create_risk_event(
                RiskCheckType.POSITION_LIMIT,
                AlertSeverity.HIGH,
                f"Position limit would be exceeded on {opportunity.sell_exchange}",
                opportunity.sell_exchange,
                opportunity.symbol,
                abs(new_sell_pos),
                self.risk_limits.max_position_per_symbol
            )
            return RiskCheckResult(
                approved=False,
                check_type=RiskCheckType.POSITION_LIMIT.value,
                message=f"Position limit exceeded on {opportunity.sell_exchange}: {abs(new_sell_pos)} > {self.risk_limits.max_position_per_symbol}",
                current_value=abs(new_sell_pos),
                limit_value=self.risk_limits.max_position_per_symbol
            )
        
        return RiskCheckResult(
            approved=True,
            check_type=RiskCheckType.POSITION_LIMIT.value,
            message="Position limits check passed"
        )
    
    async def _check_portfolio_exposure(self, opportunity: ArbitrageOpportunity) -> RiskCheckResult:
        """
        Check total portfolio exposure against limits
        """
        total_exposure = await self._calculate_total_portfolio_exposure()
        
        # Estimate new exposure after this trade
        estimated_new_exposure = total_exposure + (opportunity.buy_price * opportunity.position_size * 2)  # 2x for both sides
        
        if estimated_new_exposure > self.risk_limits.max_total_exposure:
            self._create_risk_event(
                RiskCheckType.PORTFOLIO_EXPOSURE,
                AlertSeverity.HIGH,
                "Total portfolio exposure limit would be exceeded",
                None,
                opportunity.symbol,
                estimated_new_exposure,
                self.risk_limits.max_total_exposure
            )
            return RiskCheckResult(
                approved=False,
                check_type=RiskCheckType.PORTFOLIO_EXPOSURE.value,
                message=f"Portfolio exposure limit would be exceeded: {estimated_new_exposure} > {self.risk_limits.max_total_exposure}",
                current_value=estimated_new_exposure,
                limit_value=self.risk_limits.max_total_exposure
            )
        
        return RiskCheckResult(
            approved=True,
            check_type=RiskCheckType.PORTFOLIO_EXPOSURE.value,
            message="Portfolio exposure check passed"
        )
    
    async def _check_correlation_risk(self, opportunity: ArbitrageOpportunity) -> RiskCheckResult:
        """
        Check for correlation risk with existing positions
        """
        # Count positions on the same exchanges involved in this opportunity
        buy_exchange_count = sum(1 for pos in self.positions.values() if pos.exchange == opportunity.buy_exchange)
        sell_exchange_count = sum(1 for pos in self.positions.values() if pos.exchange == opportunity.sell_exchange)
        
        # If either exchange already has too many positions, flag as risky
        if buy_exchange_count >= 10 or sell_exchange_count >= 10:  # Threshold configurable
            self._create_risk_event(
                RiskCheckType.CORRELATION,
                AlertSeverity.MEDIUM,
                f"High concentration risk on {opportunity.buy_exchange} or {opportunity.sell_exchange}",
                opportunity.buy_exchange,
                opportunity.symbol,
                max(buy_exchange_count, sell_exchange_count),
                10
            )
            return RiskCheckResult(
                approved=False,
                check_type=RiskCheckType.CORRELATION.value,
                message=f"High concentration risk on exchanges: {opportunity.buy_exchange}, {opportunity.sell_exchange}",
                current_value=max(buy_exchange_count, sell_exchange_count),
                limit_value=10
            )
        
        return RiskCheckResult(
            approved=True,
            check_type=RiskCheckType.CORRELATION.value,
            message="Correlation risk check passed"
        )
    
    async def _check_liquidity_risk(self, opportunity: ArbitrageOpportunity) -> RiskCheckResult:
        """
        Check if sufficient liquidity exists for the opportunity
        """
        # This would integrate with the liquidity validation from arbitrage engine
        # For now, we'll assume the opportunity has validated liquidity
        if not opportunity.liquidity_available:
            self._create_risk_event(
                RiskCheckType.LIQUIDITY,
                AlertSeverity.HIGH,
                f"Insufficient liquidity for {opportunity.symbol}",
                None,
                opportunity.symbol,
                0,
                opportunity.position_size
            )
            return RiskCheckResult(
                approved=False,
                check_type=RiskCheckType.LIQUIDITY.value,
                message=f"Insufficient liquidity for {opportunity.symbol}"
            )
        
        return RiskCheckResult(
            approved=True,
            check_type=RiskCheckType.LIQUIDITY.value,
            message="Liquidity risk check passed"
        )
    
    async def _check_volatility_adjusted_size(self, opportunity: ArbitrageOpportunity) -> RiskCheckResult:
        """
        Adjust position size based on market volatility
        """
        # This is a simplified check - in reality, this would use volatility measures
        # For now, we'll just check if the position size is within limits
        if opportunity.position_size > self.risk_limits.max_position_per_symbol:
            self._create_risk_event(
                RiskCheckType.VOLATILITY,
                AlertSeverity.MEDIUM,
                f"Position size exceeds limit for {opportunity.symbol}",
                None,
                opportunity.symbol,
                opportunity.position_size,
                self.risk_limits.max_position_per_symbol
            )
            return RiskCheckResult(
                approved=False,
                check_type=RiskCheckType.VOLATILITY.value,
                message=f"Position size {opportunity.position_size} exceeds limit {self.risk_limits.max_position_per_symbol}",
                current_value=opportunity.position_size,
                limit_value=self.risk_limits.max_position_per_symbol
            )
        
        return RiskCheckResult(
            approved=True,
            check_type=RiskCheckType.VOLATILITY.value,
            message="Volatility adjusted size check passed"
        )
    
    async def _calculate_total_portfolio_exposure(self) -> float:
        """
        Calculate total portfolio exposure across all positions
        """
        total_exposure = 0.0
        for pos in self.positions.values():
            # Use current mark price if available, otherwise use entry price
            # This is a simplified approach - in practice, you'd get real-time prices
            mark_price = pos.entry_price or 0.0  # Placeholder
            total_exposure += abs(pos.quantity) * mark_price
        
        return total_exposure
    
    def _create_risk_event(self, event_type: RiskCheckType, severity: AlertSeverity, 
                          message: str, exchange: Optional[str], symbol: Optional[str], 
                          value: Optional[float], limit: Optional[float]) -> RiskEvent:
        """
        Create and store a risk event
        """
        event = RiskEvent(
            event_type=event_type.value,
            severity=severity,
            message=message,
            timestamp=datetime.utcnow(),
            exchange=exchange,
            symbol=symbol,
            value=value,
            limit=limit
        )
        self.risk_events.append(event)
        
        # Create alert if severity warrants it
        if severity in [AlertSeverity.HIGH, AlertSeverity.CRITICAL]:
            alert = RiskAlert(
                id="",
                severity=severity,
                title=f"Risk Alert: {event_type.value}",
                description=message,
                timestamp=datetime.utcnow(),
                affected_entities=[exchange] if exchange else [],
                action_required=True
            )
            self.alerts.append(alert)
        
        return event
    
    async def update_position(self, exchange: str, symbol: str, quantity_delta: float, 
                            entry_price: float = None) -> Position:
        """
        Update position after a trade
        """
        pos_key = (exchange, symbol)
        current_pos = self.positions.get(pos_key, Position(
            symbol=symbol,
            exchange=exchange,
            quantity=0.0,
            entry_price=0.0
        ))
        
        new_quantity = current_pos.quantity + quantity_delta
        
        # Update entry price for new positions or adjust for additional size
        if new_quantity == 0:
            new_entry_price = 0.0
        elif quantity_delta > 0 and current_pos.quantity >= 0:  # Adding to long or opening long
            new_entry_price = ((current_pos.quantity * current_pos.entry_price) + (quantity_delta * entry_price)) / new_quantity if new_quantity != 0 else 0.0
        elif quantity_delta < 0 and current_pos.quantity <= 0:  # Adding to short or opening short
            new_entry_price = ((abs(current_pos.quantity) * current_pos.entry_price) + (abs(quantity_delta) * entry_price)) / abs(new_quantity) if new_quantity != 0 else 0.0
        else:  # Reducing position size - keep entry price unchanged
            new_entry_price = current_pos.entry_price
        
        updated_pos = Position(
            symbol=symbol,
            exchange=exchange,
            quantity=new_quantity,
            entry_price=new_entry_price if new_entry_price > 0 else current_pos.entry_price,
            timestamp=datetime.utcnow()
        )
        
        self.positions[pos_key] = updated_pos
        return updated_pos
    
    async def update_pnl(self, realized_pnl: float):
        """
        Update P&L tracking
        """
        self.daily_pnl += realized_pnl
        self.total_pnl += realized_pnl
        
        if realized_pnl < 0:
            self.daily_losses += abs(realized_pnl)
        
        # Check if daily loss limit is exceeded
        if self.daily_losses > self.risk_limits.max_daily_loss:
            self._trigger_circuit_breaker("Daily loss limit exceeded")
    
    async def check_daily_loss_limit(self) -> bool:
        """
        Check if daily loss limit has been exceeded
        """
        return self.daily_losses > self.risk_limits.max_daily_loss
    
    async def check_drawdown_limit(self) -> bool:
        """
        Check if drawdown limit has been exceeded
        """
        if self.initial_capital == 0:
            return False  # Can't calculate drawdown without initial capital
        
        current_drawdown = (self.initial_capital - self.current_equity) / self.initial_capital
        return current_drawdown > self.risk_limits.max_drawdown
    
    def _trigger_circuit_breaker(self, reason: str):
        """
        Trigger circuit breaker to halt trading
        """
        self.circuit_breakers_triggered = True
        self.logger.critical(f"CIRCUIT BREAKER ACTIVATED: {reason}")
        
        # Create critical alert
        alert = RiskAlert(
            id="",
            severity=AlertSeverity.CRITICAL,
            title="CIRCUIT BREAKER ACTIVATED",
            description=reason,
            timestamp=datetime.utcnow(),
            affected_entities=["SYSTEM"],
            action_required=True
        )
        self.alerts.append(alert)
    
    async def enforce_circuit_breaker(self) -> bool:
        """
        Check if circuit breaker conditions are met and enforce if needed
        """
        # Check daily loss limit
        if await self.check_daily_loss_limit():
            self._trigger_circuit_breaker("Daily loss limit exceeded")
            return True
        
        # Check drawdown limit
        if await self.check_drawdown_limit():
            self._trigger_circuit_breaker("Max drawdown exceeded")
            return True
        
        return self.circuit_breakers_triggered
    
    async def get_portfolio_metrics(self) -> PortfolioRiskMetrics:
        """
        Get current portfolio risk metrics
        """
        total_exposure = await self._calculate_total_portfolio_exposure()
        num_open_positions = len([pos for pos in self.positions.values() if pos.quantity != 0])
        
        return PortfolioRiskMetrics(
            total_exposure=total_exposure,
            max_exposure=self.risk_limits.max_total_exposure,
            total_unrealized_pnl=sum(pos.unrealized_pnl for pos in self.positions.values()),
            daily_realized_pnl=self.daily_pnl,
            max_daily_loss=self.risk_limits.max_daily_loss,
            current_drawdown=0.0,  # Placeholder - would need real equity calculation
            max_drawdown_limit=self.risk_limits.max_drawdown,
            num_open_positions=num_open_positions,
            num_open_arbitrages=0,  # Would need to track active opportunities
            max_open_arbitrages=self.risk_limits.max_open_arbitrages,
            volatility=0.0,  # Placeholder
            sharpe_ratio=0.0,  # Placeholder
            value_at_risk=0.0  # Placeholder
        )
    
    async def get_position_metrics(self, exchange: str, symbol: str) -> Optional[PositionRiskMetrics]:
        """
        Get risk metrics for a specific position
        """
        pos_key = (exchange, symbol)
        position = self.positions.get(pos_key)
        
        if not position:
            return None
        
        # Calculate exposure
        mark_price = position.entry_price  # Placeholder - would use real mark price
        exposure = abs(position.quantity) * mark_price
        
        return PositionRiskMetrics(
            symbol=symbol,
            exchange=exchange,
            current_position=position.quantity,
            position_limit=self.risk_limits.max_position_per_symbol,
            exposure=exposure,
            max_exposure=self.risk_limits.max_total_exposure,
            unrealized_pnl=position.unrealized_pnl,
            leverage=position.leverage,
            liquidation_risk=0.0  # Placeholder - would calculate based on liquidation price
        )
    
    async def initiate_emergency_close(self, reason: EmergencyCloseReason, context: Dict = None) -> EmergencyCloseResult:
        """
        Initiate emergency close of all open positions
        """
        self.logger.critical(f"EMERGENCY CLOSE INITIATED: {reason.value}")
        
        # This would normally call the execution engine to close all positions
        # For now, we'll just clear the internal position tracking
        open_positions = [(key, pos) for key, pos in self.positions.items() if pos.quantity != 0]
        
        # Clear positions (in a real system, this would happen after actual closure)
        for pos_key, _ in open_positions:
            self.positions[pos_key] = Position(
                symbol=pos_key[1],
                exchange=pos_key[0],
                quantity=0.0,
                entry_price=0.0
            )
        
        self.logger.critical(f"Emergency close completed: {len(open_positions)} positions cleared")
        
        return EmergencyCloseResult(
            success=True,
            positions_impacted=len(open_positions),
            successfully_closed=len(open_positions),
            reason=reason,
            context=context or {},
            timestamp=datetime.utcnow()
        )
    
    async def reset_daily_counters(self):
        """
        Reset daily counters (should be called at start of each trading day)
        """
        self.daily_losses = 0.0
        self.daily_pnl = 0.0
        self.circuit_breakers_triggered = False
        self.logger.info("Daily risk counters reset")
    
    async def get_active_alerts(self) -> List[RiskAlert]:
        """
        Get currently active alerts
        """
        return [alert for alert in self.alerts if not alert.resolved]
    
    async def resolve_alert(self, alert_id: str, notes: str = None):
        """
        Mark an alert as resolved
        """
        for alert in self.alerts:
            if alert.id == alert_id:
                alert.resolved = True
                alert.resolution_notes = notes
                break