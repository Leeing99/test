"""
Arbitrage Engine - Core logic for detecting and evaluating arbitrage opportunities
"""
import asyncio
import logging
from typing import List, Dict, Optional, Tuple
from datetime import datetime
import time

from spred.src.models.order import OrderBook, OrderSide
from spred.src.models.arbitrage import (
    ArbitrageOpportunity, 
    SpreadAnalysis, 
    LiquidityCheckResult, 
    SlippageEstimate
)
from spred.src.models.risk import RiskLimits
from spred.src.core.market_data_hub import MarketDataHub


class ArbitrageEngine:
    """
    Core engine for detecting and evaluating arbitrage opportunities across exchanges.
    Calculates fee-adjusted spreads, validates liquidity, and estimates profitability.
    """
    
    def __init__(
        self, 
        market_data_hub: MarketDataHub, 
        risk_limits: RiskLimits,
        config: Dict = None
    ):
        self.market_data_hub = market_data_hub
        self.risk_limits = risk_limits
        self.config = config or {}
        self.logger = logging.getLogger(__name__)
        
        # Default configuration
        self.min_net_spread_threshold = self.config.get('min_net_spread_threshold', 0.001)  # 0.1%
        self.target_position_size = self.config.get('target_position_size', 0.1)
        self.fee_buffer = self.config.get('fee_buffer', 0.0005)  # 0.05% buffer for fees
        self.slippage_tolerance = self.config.get('slippage_tolerance', 0.001)  # 0.1%
    
    async def detect_opportunities(self, symbols: List[str] = None) -> List[ArbitrageOpportunity]:
        """
        Detect arbitrage opportunities across all symbols/exchanges
        """
        opportunities = []
        
        # If no symbols specified, get all available symbols from market data hub
        if symbols is None:
            # We need to get all symbols that have data in our hub
            # This would require checking all the stored data
            # For now, we'll process the symbols parameter if provided
            return opportunities
        
        for symbol in symbols:
            try:
                # Calculate cross-exchange spreads
                spread_analysis = await self.market_data_hub.get_cross_exchange_spread(symbol)
                
                if spread_analysis.gross_spread <= 0:
                    continue  # No arbitrage opportunity
                
                # Calculate fee-adjusted spread
                buy_fee = await self._calculate_fee_adjustment(
                    spread_analysis.buy_exchange,
                    spread_analysis.buy_price,
                    self.target_position_size,
                    OrderSide.BUY
                )
                
                sell_fee = await self._calculate_fee_adjustment(
                    spread_analysis.sell_exchange,
                    spread_analysis.sell_price,
                    self.target_position_size,
                    OrderSide.SELL
                )
                
                # Include slippage estimate in fee calculation
                buy_slippage = await self._estimate_slippage(
                    spread_analysis.buy_exchange,
                    symbol,
                    OrderSide.BUY,
                    self.target_position_size
                )
                
                sell_slippage = await self._estimate_slippage(
                    spread_analysis.sell_exchange,
                    symbol,
                    OrderSide.SELL,
                    self.target_position_size
                )
                
                total_costs = buy_fee + sell_fee + buy_slippage.slippage_amount + sell_slippage.slippage_amount
                net_spread = spread_analysis.gross_spread - total_costs
                
                # Check minimum profitability threshold
                if net_spread < self.min_net_spread_threshold:
                    continue
                
                # Validate liquidity for target position size
                liquidity_check = await self._validate_liquidity(
                    spread_analysis.buy_exchange,
                    symbol,
                    OrderSide.BUY,
                    self.target_position_size
                )
                
                if not liquidity_check.sufficient:
                    continue
                
                # Calculate funding rate differential if available
                funding_diff = await self._calculate_funding_rate_differential(
                    symbol,
                    spread_analysis.sell_exchange,
                    spread_analysis.buy_exchange
                )
                
                # Calculate confidence score based on various factors
                confidence_score = await self._calculate_confidence_score(
                    symbol,
                    spread_analysis.buy_exchange,
                    spread_analysis.sell_exchange,
                    net_spread
                )
                
                # Create opportunity
                opportunity = ArbitrageOpportunity(
                    id="",
                    symbol=symbol,
                    buy_exchange=spread_analysis.buy_exchange,
                    sell_exchange=spread_analysis.sell_exchange,
                    buy_price=spread_analysis.buy_price,
                    sell_price=spread_analysis.sell_price,
                    gross_spread=spread_analysis.gross_spread,
                    net_spread=net_spread,
                    funding_differential=funding_diff,
                    position_size=self.target_position_size,
                    estimated_profit=net_spread * self.target_position_size,
                    liquidity_available=True,
                    timestamp=datetime.utcnow(),
                    confidence_score=confidence_score,
                    min_profit_threshold=self.min_net_spread_threshold * self.target_position_size,
                    max_position_size=self.risk_limits.max_position_per_symbol,
                    execution_priority=int(confidence_score * 100)  # Higher confidence = higher priority
                )
                
                opportunities.append(opportunity)
                
            except Exception as e:
                self.logger.error(f"Error detecting opportunity for {symbol}: {str(e)}")
                continue
        
        # Sort opportunities by priority (highest first)
        opportunities.sort(key=lambda x: x.execution_priority, reverse=True)
        
        return opportunities
    
    async def _calculate_fee_adjustment(self, exchange: str, price: float, quantity: float, side: OrderSide) -> float:
        """
        Calculate fee adjustment for order (convert fee to spread equivalent)
        Note: Actual fee calculation would depend on exchange-specific fee structures
        """
        # This is a simplified fee model - in reality, this would call exchange adapters
        # to get actual fee rates based on trading volume, VIP tier, etc.
        fee_rate = 0.001  # 0.1% as placeholder
        fee_amount = price * quantity * fee_rate
        # Convert fee to spread equivalent per unit
        return fee_amount / quantity
    
    async def _validate_liquidity(self, exchange: str, symbol: str, side: OrderSide, size: float) -> LiquidityCheckResult:
        """
        Validate sufficient liquidity for target position size
        """
        book = await self.market_data_hub.get_order_book(exchange, symbol)
        if not book:
            return LiquidityCheckResult(
                sufficient=False,
                available_size=0.0,
                avg_execution_price=0.0,
                volume_at_target_price=0.0
            )
        
        levels = book.asks if side == OrderSide.BUY else book.bids
        levels = levels if side == OrderSide.BUY else list(reversed(levels))  # bids are in descending order
        
        cumulative_size = 0.0
        total_value = 0.0
        volume_at_target = 0.0
        
        for level in levels:
            if cumulative_size >= size:
                break
            available = min(level.quantity, size - cumulative_size)
            cumulative_size += available
            total_value += level.price * available
            if cumulative_size >= size:
                volume_at_target = available
        
        avg_price = total_value / cumulative_size if cumulative_size > 0 else 0.0
        
        return LiquidityCheckResult(
            sufficient=cumulative_size >= size,
            available_size=cumulative_size,
            avg_execution_price=avg_price,
            volume_at_target_price=volume_at_target,
            slippage_estimate=abs(avg_price - levels[0].price) / levels[0].price if levels else 0.0
        )
    
    async def _estimate_slippage(self, exchange: str, symbol: str, side: OrderSide, size: float) -> SlippageEstimate:
        """
        Estimate slippage based on order book depth
        """
        book = await self.market_data_hub.get_order_book(exchange, symbol)
        if not book:
            return SlippageEstimate(
                order_size=size,
                estimated_avg_price=0.0,
                slippage_bps=0.0,
                slippage_amount=0.0,
                price_impact=0.0
            )
        
        levels = book.asks if side == OrderSide.BUY else book.bids
        levels = levels if side == OrderSide.BUY else list(reversed(levels))
        
        if not levels:
            return SlippageEstimate(
                order_size=size,
                estimated_avg_price=0.0,
                slippage_bps=0.0,
                slippage_amount=0.0,
                price_impact=0.0
            )
        
        initial_price = levels[0].price
        cumulative_size = 0.0
        total_value = 0.0
        
        for level in levels:
            if cumulative_size >= size:
                break
            available = min(level.quantity, size - cumulative_size)
            cumulative_size += available
            total_value += level.price * available
        
        if cumulative_size == 0:
            return SlippageEstimate(
                order_size=size,
                estimated_avg_price=initial_price,
                slippage_bps=0.0,
                slippage_amount=0.0,
                price_impact=0.0
            )
        
        avg_execution_price = total_value / cumulative_size
        slippage_amount = avg_execution_price - initial_price
        slippage_bps = (slippage_amount / initial_price) * 10000 if initial_price > 0 else 0.0
        price_impact = (slippage_amount / initial_price) * 100 if initial_price > 0 else 0.0
        
        return SlippageEstimate(
            order_size=size,
            estimated_avg_price=avg_execution_price,
            slippage_bps=slippage_bps,
            slippage_amount=slippage_amount,
            price_impact=price_impact,
            confidence=0.8  # High confidence in shallow markets, lower in deep markets
        )
    
    async def _calculate_funding_rate_differential(self, symbol: str, long_exchange: str, short_exchange: str) -> float:
        """
        Calculate annualized funding rate differential between exchanges
        """
        long_rate_data = await self.market_data_hub.get_funding_rate(long_exchange, symbol)
        short_rate_data = await self.market_data_hub.get_funding_rate(short_exchange, symbol)
        
        if not long_rate_data or not short_rate_data:
            return 0.0  # Cannot calculate without both rates
        
        # Return annualized differential (rates are typically 8-hourly)
        # Assuming funding happens every 8 hours (3 times per day)
        return (long_rate_data.rate - short_rate_data.rate) * 3 * 365
    
    async def _calculate_confidence_score(self, symbol: str, buy_exchange: str, sell_exchange: str, net_spread: float) -> float:
        """
        Calculate confidence score based on various factors
        """
        # Factors affecting confidence:
        # - Spread size relative to recent volatility
        # - Trading volume on both exchanges
        # - Historical success rate of similar opportunities
        # - Time to next funding period
        # - Data freshness and quality
        
        # Basic confidence based on normalized spread
        normalized_spread = net_spread / ((await self.market_data_hub.get_mark_price(buy_exchange, symbol)).price if await self.market_data_hub.get_mark_price(buy_exchange, symbol) else 1.0)
        
        # Data quality factor (check if data is fresh)
        data_quality = await self.market_data_hub.validate_data_quality(symbol)
        quality_factor = sum(data_quality.values()) / len(data_quality) if data_quality else 0.5
        
        # Combine factors (simple weighted average)
        base_score = min(normalized_spread * 1000, 1.0)  # Adjust multiplier as needed
        confidence = (base_score * 0.7) + (quality_factor * 0.3)
        
        return max(0.0, min(confidence, 1.0))
    
    async def calculate_net_spread(self, buy_exchange: str, sell_exchange: str, symbol: str, position_size: float) -> float:
        """
        Calculate fee-adjusted net spread for a potential trade
        """
        spread_analysis = await self.market_data_hub.get_cross_exchange_spread(symbol)
        
        if spread_analysis.buy_exchange != buy_exchange or spread_analysis.sell_exchange != sell_exchange:
            # The optimal exchanges might have changed, recalculate for specified exchanges
            buy_book = await self.market_data_hub.get_order_book(buy_exchange, symbol)
            sell_book = await self.market_data_hub.get_order_book(sell_exchange, symbol)
            
            if not buy_book or not sell_book:
                return 0.0
            
            buy_price = buy_book.asks[0].price if buy_book.asks else 0.0
            sell_price = sell_book.bids[0].price if sell_book.bids else 0.0
            gross_spread = sell_price - buy_price
            
            if gross_spread <= 0:
                return 0.0
        else:
            gross_spread = spread_analysis.gross_spread
        
        # Calculate costs
        buy_fee = await self._calculate_fee_adjustment(buy_exchange, spread_analysis.buy_price, position_size, OrderSide.BUY)
        sell_fee = await self._calculate_fee_adjustment(sell_exchange, spread_analysis.sell_price, position_size, OrderSide.SELL)
        
        buy_slippage = await self._estimate_slippage(buy_exchange, symbol, OrderSide.BUY, position_size)
        sell_slippage = await self._estimate_slippage(sell_exchange, symbol, OrderSide.SELL, position_size)
        
        total_costs = buy_fee + sell_fee + buy_slippage.slippage_amount + sell_slippage.slippage_amount
        net_spread = gross_spread - total_costs
        
        return net_spread if net_spread > 0 else 0.0
    
    async def rank_opportunities(self, opportunities: List[ArbitrageOpportunity]) -> List[ArbitrageOpportunity]:
        """
        Rank opportunities by various criteria (profitability, confidence, risk-adjusted return)
        """
        def opportunity_score(opp: ArbitrageOpportunity) -> float:
            # Weighted score based on multiple factors
            profitability_score = opp.net_spread * opp.position_size / self.target_position_size
            confidence_score = opp.confidence_score
            # Consider funding rate differential for longer-term plays
            funding_score = abs(opp.funding_differential) * 0.1 if abs(opp.funding_differential) > 0.01 else 0  # Only significant diffs
            
            # Weight the factors (adjust weights as needed)
            return (profitability_score * 0.6) + (confidence_score * 0.3) + (funding_score * 0.1)
        
        ranked = sorted(opportunities, key=opportunity_score, reverse=True)
        
        # Update priorities based on ranking
        for i, opp in enumerate(ranked):
            opp.execution_priority = len(ranked) - i  # Higher priority = higher number
        
        return ranked