"""
Main entry point for the multi-exchange crypto perpetual futures arbitrage system
"""
import asyncio
import logging
import signal
import sys
from datetime import datetime
from typing import Dict, List

from spred.config.settings import get_config, init_config
from spred.src.models.risk import RiskLimits
from spred.src.core.market_data_hub import MarketDataHub
from spred.src.core.arbitrage_engine import ArbitrageEngine
from spred.src.core.risk_manager import RiskManager
from spred.src.core.execution_engine import ExecutionEngine
from spred.src.exchanges.base_adapter import ExchangeAdapter


class SpredSystem:
    """
    Main system orchestrator that manages all components of the arbitrage system
    """
    
    def __init__(self, config_path: str = None):
        # Initialize configuration
        self.config = init_config(config_path)
        self.logger = self._setup_logging()
        
        # Validate configuration
        validation_errors = self.config.validate_config()
        if validation_errors:
            self.logger.error(f"Configuration validation errors: {validation_errors}")
            raise ValueError(f"Invalid configuration: {validation_errors}")
        
        # Initialize core components
        self.market_data_hub = MarketDataHub()
        self.risk_limits = RiskLimits(
            max_position_per_symbol=self.config.risk_config.max_position_per_symbol,
            max_total_exposure=self.config.risk_config.max_total_exposure,
            max_daily_loss=self.config.risk_config.max_daily_loss,
            max_drawdown=self.config.risk_config.max_drawdown,
            max_open_arbitrages=self.config.risk_config.max_open_arbitrages,
            correlation_threshold=self.config.risk_config.correlation_threshold,
            max_position_imbalance=self.config.risk_config.max_position_imbalance,
            min_fill_ratio=self.config.risk_config.min_fill_ratio
        )
        self.risk_manager = RiskManager(self.risk_limits)
        self.arbitrage_engine = ArbitrageEngine(
            market_data_hub=self.market_data_hub,
            risk_limits=self.risk_limits,
            config={
                'min_net_spread_threshold': self.config.system_config.min_net_spread_threshold,
                'target_position_size': self.config.system_config.target_position_size,
            }
        )
        
        # Initialize exchange adapters
        self.adapters: Dict[str, ExchangeAdapter] = {}
        self._initialize_adapters()
        
        # Initialize execution engine
        self.execution_engine = ExecutionEngine(
            adapters=self.adapters,
            risk_manager=self.risk_manager,
            config={
                'order_placement_timeout': self.config.system_config.order_placement_timeout,
                'fill_monitoring_timeout': self.config.system_config.fill_monitoring_timeout,
                'min_fill_ratio': self.config.system_config.min_fill_ratio,
                'max_position_imbalance': self.config.risk_config.max_position_imbalance
            }
        )
        
        # System state
        self.running = False
        self.heartbeat_task = None
        
    def _setup_logging(self) -> logging.Logger:
        """
        Setup logging configuration
        """
        logging.basicConfig(
            level=getattr(logging, self.config.system_config.log_level.upper()),
            format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
            handlers=[
                logging.FileHandler('spred.log'),
                logging.StreamHandler(sys.stdout)
            ]
        )
        return logging.getLogger(__name__)
    
    def _initialize_adapters(self):
        """
        Initialize exchange adapters based on configuration
        """
        # For demonstration purposes, we'll create mock adapters
        # In a real implementation, you would import and instantiate
        # the specific exchange adapter classes
        
        # Import the specific exchange adapters
        # This would normally be done based on the configured exchanges
        for exchange_name in self.config.system_config.exchanges:
            # In a real implementation, you would import and instantiate the specific adapter
            # For example: from spred.src.exchanges.binance_adapter import BinanceAdapter
            # Then create an instance with the appropriate credentials
            pass
    
    async def start(self):
        """
        Start the arbitrage system
        """
        self.logger.info("Starting SPRED arbitrage system...")
        self.running = True
        
        # Start heartbeat
        self.heartbeat_task = asyncio.create_task(self._heartbeat())
        
        # Connect to exchanges
        await self._connect_to_exchanges()
        
        # Subscribe to market data
        await self._subscribe_to_market_data()
        
        # Start the main arbitrage loop
        await self._main_loop()
    
    async def _connect_to_exchanges(self):
        """
        Connect to all configured exchanges
        """
        self.logger.info("Connecting to exchanges...")
        
        connect_tasks = []
        for exchange_name, adapter in self.adapters.items():
            task = asyncio.create_task(adapter.connect())
            connect_tasks.append(task)
        
        results = await asyncio.gather(*connect_tasks, return_exceptions=True)
        
        for i, (exchange_name, result) in enumerate(zip(self.adapters.keys(), results)):
            if isinstance(result, Exception):
                self.logger.error(f"Failed to connect to {exchange_name}: {result}")
            else:
                self.logger.info(f"Successfully connected to {exchange_name}")
    
    async def _subscribe_to_market_data(self):
        """
        Subscribe to market data feeds for all configured symbols
        """
        self.logger.info("Subscribing to market data...")
        
        for symbol in self.config.system_config.symbols:
            for exchange_name, adapter in self.adapters.items():
                # Subscribe to order book
                try:
                    await adapter.subscribe_to_order_book(symbol)
                    self.logger.debug(f"Subscribed to order book for {symbol} on {exchange_name}")
                except Exception as e:
                    self.logger.error(f"Failed to subscribe to order book for {symbol} on {exchange_name}: {e}")
                
                # Subscribe to mark price
                try:
                    await adapter.subscribe_to_mark_price(symbol)
                    self.logger.debug(f"Subscribed to mark price for {symbol} on {exchange_name}")
                except Exception as e:
                    self.logger.error(f"Failed to subscribe to mark price for {symbol} on {exchange_name}: {e}")
                
                # Subscribe to funding rate
                try:
                    await adapter.subscribe_to_funding_rate(symbol)
                    self.logger.debug(f"Subscribed to funding rate for {symbol} on {exchange_name}")
                except Exception as e:
                    self.logger.error(f"Failed to subscribe to funding rate for {symbol} on {exchange_name}: {e}")
    
    async def _main_loop(self):
        """
        Main arbitrage detection and execution loop
        """
        self.logger.info("Starting main arbitrage loop...")
        
        while self.running:
            try:
                # Check for circuit breaker
                if await self.risk_manager.enforce_circuit_breaker():
                    self.logger.critical("Circuit breaker activated, pausing operations")
                    await asyncio.sleep(60)  # Wait 1 minute before checking again
                    continue
                
                # Detect arbitrage opportunities
                opportunities = await self.arbitrage_engine.detect_opportunities(
                    symbols=self.config.system_config.symbols
                )
                
                # Execute opportunities based on priority
                for opportunity in opportunities[:5]:  # Execute top 5 opportunities
                    if not self.running:
                        break
                    
                    execution_result = await self.execution_engine.execute_arbitrage(opportunity)
                    
                    if execution_result.success:
                        self.logger.info(f"Successfully executed arbitrage: {opportunity.id}, P&L: {execution_result.realized_pnl}")
                    else:
                        self.logger.warning(f"Failed to execute arbitrage: {opportunity.id}, reason: {execution_result.reason}")
                
                # Wait before next iteration
                await asyncio.sleep(self.config.system_config.market_data_refresh_interval)
                
            except Exception as e:
                self.logger.error(f"Error in main loop: {e}", exc_info=True)
                await asyncio.sleep(1)  # Brief pause before continuing
    
    async def _heartbeat(self):
        """
        Heartbeat task to monitor system health
        """
        while self.running:
            try:
                # Log system stats periodically
                market_stats = await self.market_data_hub.get_statistics()
                exec_stats = await self.execution_engine.get_execution_stats()
                
                self.logger.debug(f"Heartbeat - Market updates: {market_stats.get('update_counts', {})}, Active orders: {exec_stats.get('active_orders_count', 0)}")
                
                # Check for stale data
                current_time = datetime.utcnow().timestamp()
                for key, last_update in market_stats.get('last_update_times', {}).items():
                    if current_time - last_update > 30:  # 30 seconds
                        self.logger.warning(f"Stale data detected for {key}")
                
                await asyncio.sleep(self.config.system_config.heartbeat_interval)
                
            except Exception as e:
                self.logger.error(f"Error in heartbeat: {e}", exc_info=True)
                await asyncio.sleep(self.config.system_config.heartbeat_interval)
    
    async def stop(self):
        """
        Stop the arbitrage system gracefully
        """
        self.logger.info("Stopping SPRED arbitrage system...")
        self.running = False
        
        # Stop heartbeat
        if self.heartbeat_task:
            self.heartbeat_task.cancel()
            try:
                await self.heartbeat_task
            except asyncio.CancelledError:
                pass
        
        # Disconnect from exchanges
        disconnect_tasks = []
        for adapter in self.adapters.values():
            if adapter.is_connected:
                task = asyncio.create_task(adapter.disconnect())
                disconnect_tasks.append(task)
        
        if disconnect_tasks:
            await asyncio.gather(*disconnect_tasks, return_exceptions=True)
        
        self.logger.info("SPRED system stopped")


def signal_handler(system: SpredSystem, signal_num, frame):
    """
    Signal handler for graceful shutdown
    """
    print(f"Received signal {signal_num}, shutting down...")
    asyncio.create_task(system.stop())


async def main():
    """
    Main function to run the arbitrage system
    """
    system = SpredSystem()
    
    # Register signal handlers for graceful shutdown
    signal.signal(signal.SIGINT, lambda s, f: asyncio.create_task(system.stop()))
    signal.signal(signal.SIGTERM, lambda s, f: asyncio.create_task(system.stop()))
    
    try:
        await system.start()
    except KeyboardInterrupt:
        print("Keyboard interrupt received, shutting down...")
        await system.stop()
    except Exception as e:
        print(f"Unexpected error: {e}")
        await system.stop()
        raise


if __name__ == "__main__":
    asyncio.run(main())