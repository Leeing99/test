"""
Market Data Hub - Central component for aggregating and normalizing market data from multiple exchanges
"""
import asyncio
import logging
from collections import defaultdict
from typing import Dict, List, Tuple, Optional
from datetime import datetime
import time

from spred.src.models.order import OrderBook, MarkPrice, FundingRate
from spred.src.models.arbitrage import SpreadAnalysis


class MarketDataHub:
    """
    Central hub for collecting, storing, and serving market data from multiple exchanges.
    Provides normalized access to order books, mark prices, and funding rates across exchanges.
    """
    
    def __init__(self):
        self.logger = logging.getLogger(__name__)
        
        # Data storage: symbol -> exchange -> data
        self.order_books: Dict[str, Dict[str, OrderBook]] = defaultdict(dict)
        self.mark_prices: Dict[str, Dict[str, MarkPrice]] = defaultdict(dict)
        self.funding_rates: Dict[str, Dict[str, FundingRate]] = defaultdict(dict)
        
        # Locks for thread safety
        self.data_lock = asyncio.Lock()
        
        # Statistics
        self.update_counts = defaultdict(int)
        self.last_update_times = {}
        
    async def update_order_book(self, exchange: str, symbol: str, book: OrderBook) -> None:
        """
        Update order book for specific exchange/symbol
        """
        async with self.data_lock:
            self.order_books[symbol][exchange] = book
            self.update_counts[f'order_book_{exchange}_{symbol}'] += 1
            self.last_update_times[f'order_book_{exchange}_{symbol}'] = time.time()
            
            self.logger.debug(f"Updated order book for {exchange}:{symbol}")
    
    async def update_mark_price(self, exchange: str, symbol: str, mark_price: MarkPrice) -> None:
        """
        Update mark price for specific exchange/symbol
        """
        async with self.data_lock:
            self.mark_prices[symbol][exchange] = mark_price
            self.update_counts[f'mark_price_{exchange}_{symbol}'] += 1
            self.last_update_times[f'mark_price_{exchange}_{symbol}'] = time.time()
            
            self.logger.debug(f"Updated mark price for {exchange}:{symbol}")
    
    async def update_funding_rate(self, exchange: str, symbol: str, funding_rate: FundingRate) -> None:
        """
        Update funding rate for specific exchange/symbol
        """
        async with self.data_lock:
            self.funding_rates[symbol][exchange] = funding_rate
            self.update_counts[f'funding_rate_{exchange}_{symbol}'] += 1
            self.last_update_times[f'funding_rate_{exchange}_{symbol}'] = time.time()
            
            self.logger.debug(f"Updated funding rate for {exchange}:{symbol}")
    
    async def get_best_bid_ask(self, symbol: str) -> Dict[str, Tuple[float, float]]:
        """
        Get best bid/ask across all exchanges for a symbol
        Returns dict: {exchange: (best_bid, best_ask)}
        """
        async with self.data_lock:
            result = {}
            for exchange, book in self.order_books[symbol].items():
                best_bid = book.bids[0].price if book.bids else 0.0
                best_ask = book.asks[0].price if book.asks else float('inf')
                result[exchange] = (best_bid, best_ask)
            return result
    
    async def get_cross_exchange_spread(self, symbol: str) -> SpreadAnalysis:
        """
        Calculate spreads between exchanges for a symbol
        Finds the best bid and best ask across all exchanges
        """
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
                gross_spread=best_bid_exchange[1] - best_ask_exchange[1],
                timestamp=datetime.utcnow()
            )
    
    async def get_best_bid_for_symbol(self, symbol: str) -> Tuple[Optional[str], Optional[float]]:
        """
        Get the best bid price and exchange for a symbol
        """
        async with self.data_lock:
            best_bid_exchange = None
            best_bid_price = 0.0
            
            for exchange, book in self.order_books[symbol].items():
                if book.bids and book.bids[0].price > best_bid_price:
                    best_bid_price = book.bids[0].price
                    best_bid_exchange = exchange
            
            return best_bid_exchange, best_bid_price if best_bid_exchange else None
    
    async def get_best_ask_for_symbol(self, symbol: str) -> Tuple[Optional[str], Optional[float]]:
        """
        Get the best ask price and exchange for a symbol
        """
        async with self.data_lock:
            best_ask_exchange = None
            best_ask_price = float('inf')
            
            for exchange, book in self.order_books[symbol].items():
                if book.asks and book.asks[0].price < best_ask_price:
                    best_ask_price = book.asks[0].price
                    best_ask_exchange = exchange
            
            return best_ask_exchange, best_ask_price if best_ask_exchange else None
    
    async def get_all_exchanges_for_symbol(self, symbol: str) -> List[str]:
        """
        Get all exchanges that have data for a symbol
        """
        async with self.data_lock:
            exchanges = set()
            exchanges.update(self.order_books[symbol].keys())
            exchanges.update(self.mark_prices[symbol].keys())
            exchanges.update(self.funding_rates[symbol].keys())
            return list(exchanges)
    
    async def get_order_book(self, exchange: str, symbol: str) -> Optional[OrderBook]:
        """
        Get order book for specific exchange and symbol
        """
        async with self.data_lock:
            return self.order_books[symbol].get(exchange)
    
    async def get_mark_price(self, exchange: str, symbol: str) -> Optional[MarkPrice]:
        """
        Get mark price for specific exchange and symbol
        """
        async with self.data_lock:
            return self.mark_prices[symbol].get(exchange)
    
    async def get_funding_rate(self, exchange: str, symbol: str) -> Optional[FundingRate]:
        """
        Get funding rate for specific exchange and symbol
        """
        async with self.data_lock:
            return self.funding_rates[symbol].get(exchange)
    
    async def get_liquidity_at_price(self, exchange: str, symbol: str, side: str, target_price: float) -> float:
        """
        Calculate available liquidity at or better than a target price
        side: 'bid' for buying (asks), 'ask' for selling (bids)
        """
        async with self.data_lock:
            book = self.order_books[symbol].get(exchange)
            if not book:
                return 0.0
            
            total_liquidity = 0.0
            
            if side.lower() == 'bid':  # Looking for asks (to buy)
                for level in book.asks:
                    if level.price <= target_price:
                        total_liquidity += level.quantity
                    else:
                        break
            elif side.lower() == 'ask':  # Looking for bids (to sell)
                for level in book.bids:
                    if level.price >= target_price:
                        total_liquidity += level.quantity
                    else:
                        break
            
            return total_liquidity
    
    async def get_statistics(self) -> Dict:
        """
        Get statistics about the market data hub
        """
        async with self.data_lock:
            total_symbols = len(set(
                list(self.order_books.keys()) +
                list(self.mark_prices.keys()) +
                list(self.funding_rates.keys())
            ))
            
            return {
                'total_symbols': total_symbols,
                'update_counts': dict(self.update_counts),
                'last_update_times': dict(self.last_update_times),
                'order_books_count': sum(len(exchanges) for exchanges in self.order_books.values()),
                'mark_prices_count': sum(len(exchanges) for exchanges in self.mark_prices.values()),
                'funding_rates_count': sum(len(exchanges) for exchanges in self.funding_rates.values())
            }
    
    async def validate_data_quality(self, symbol: str, max_age_seconds: float = 30.0) -> Dict[str, bool]:
        """
        Validate data quality for a symbol
        Checks if data is fresh and consistent
        """
        current_time = time.time()
        exchanges = await self.get_all_exchanges_for_symbol(symbol)
        result = {}
        
        for exchange in exchanges:
            # Check if order book is fresh
            book_time_key = f'order_book_{exchange}_{symbol}'
            book_is_fresh = (
                book_time_key in self.last_update_times and
                (current_time - self.last_update_times[book_time_key]) < max_age_seconds
            )
            
            # Check if mark price is fresh
            mark_time_key = f'mark_price_{exchange}_{symbol}'
            mark_is_fresh = (
                mark_time_key in self.last_update_times and
                (current_time - self.last_update_times[mark_time_key]) < max_age_seconds
            )
            
            result[exchange] = book_is_fresh and mark_is_fresh
        
        return result