# SPRED - Multi-Exchange Crypto Perpetual Futures Arbitrage System

SPRED is a production-grade multi-exchange crypto perpetual futures arbitrage system designed to identify and execute profitable arbitrage opportunities across multiple centralized exchanges simultaneously.

## Overview

SPRED monitors multiple exchanges (Binance, Bybit, OKX, Bitget, Gate, KuCoin) for price discrepancies in perpetual futures contracts and executes arbitrage trades with sophisticated risk management.

### Key Features

- **Real-time Market Data**: WebSocket connections to multiple exchanges for order book, mark price, and funding rate data
- **Accurate Spread Calculation**: Fee-adjusted net spread calculation using bid/ask prices (not last price)
- **Funding Rate Arbitrage**: Support for funding rate differential opportunities
- **Liquidity Validation**: Cumulative depth checks for target position sizes
- **Slippage Simulation**: Accurate slippage estimation based on order book depth
- **Risk Management**: Comprehensive risk controls with position limits, circuit breakers, and emergency procedures
- **Simultaneous Execution**: Atomic cross-exchange order placement
- **Partial Fill Handling**: Sophisticated handling of partial fills and one-leg failures
- **Async Architecture**: Built with asyncio for high-performance operation

## Architecture

```
┌─────────────────┐    ┌─────────────────┐    ┌─────────────────┐
│   Binance       │    │   Bybit         │    │   OKX           │
│   WebSocket     │    │   WebSocket     │    │   WebSocket     │
└─────────┬───────┘    └─────────┬───────┘    └─────────┬───────┘
          │                      │                      │
          └──────────┬───────────┼──────────────────────┘
                     │           │
        ┌────────────▼───────────▼─────────────┐
        │        Market Data Hub               │
        │  (Order Book, Mark Price, Funding)   │
        └─────────────┬────────────────────────┘
                      │
        ┌─────────────▼─────────────┐
        │     Arbitrage Engine      │
        │  (Spread Calculation &    │
        │   Opportunity Detection)  │
        └─────────────┬─────────────┘
                      │
        ┌─────────────▼─────────────┐
        │      Risk Manager         │
        │  (Position Limits, Stop-  │
        │   losses, Safety Checks)  │
        └─────────────┬─────────────┘
                      │
        ┌─────────────▼─────────────┐
        │     Execution Engine      │
        │  (Order Placement & Fill  │
        │   Management)             │
        └───────────────────────────┘
```

## Components

### Core Modules

- **Market Data Hub**: Centralized aggregation and normalization of market data
- **Arbitrage Engine**: Spread calculation and opportunity detection
- **Risk Manager**: Comprehensive risk controls and position tracking
- **Execution Engine**: Simultaneous order placement and fill management
- **Exchange Adapters**: Standardized interfaces for different exchanges

### Data Models

- **Order**: Trading order representation with status tracking
- **Position**: Position tracking across exchanges
- **ArbitrageOpportunity**: Identified arbitrage opportunities with metrics
- **RiskLimits**: Configuration for all risk parameters

## Configuration

The system is configured through `config.json` and environment variables:

```json
{
  "system": {
    "log_level": "INFO",
    "min_net_spread_threshold": 0.001,
    "target_position_size": 0.1,
    "exchanges": ["Binance", "Bybit", "OKX"],
    "symbols": ["BTCUSDT", "ETHUSDT"]
  },
  "risk": {
    "max_position_per_symbol": 10.0,
    "max_total_exposure": 1000000.0,
    "max_daily_loss": 50000.0
  }
}
```

Environment variables can override configuration values:

```bash
export BINANCE_API_KEY=your_binance_api_key
export BYBIT_API_KEY=your_bybit_api_key
export LOG_LEVEL=DEBUG
```

## Installation

```bash
# Clone the repository
git clone <repository-url>
cd spred

# Install dependencies
pip install -r requirements.txt

# Set up configuration
cp config.json.example config.json
# Edit config.json with your settings
```

## Usage

```bash
# Run the system
python -m spred.src.main
```

## Risk Management

The system implements multiple layers of risk management:

- **Pre-trade Checks**: Position limits, exposure limits, correlation risk
- **In-flight Monitoring**: Real-time position imbalance detection
- **Post-trade Reconciliation**: Position validation and adjustment
- **Circuit Breakers**: Daily loss limits, drawdown limits
- **Emergency Procedures**: Automatic position closure when needed

## Exchange Support

Currently supports:
- Binance
- Bybit
- OKX
- Bitget
- Gate
- KuCoin

Adding new exchanges requires implementing the `ExchangeAdapter` interface.

## Performance Considerations

- Deploy close to exchange data centers to minimize latency
- Use high-performance hardware for low-latency operations
- Monitor network connectivity and performance continuously
- Scale horizontally by distributing exchange connections

## Monitoring and Operations

The system includes:
- Comprehensive logging
- Performance metrics
- Alerting for critical conditions
- Heartbeat monitoring
- Circuit breaker activation alerts

## Development

The system is designed with modularity in mind:

- Easy addition of new exchanges through adapter pattern
- Pluggable risk management modules
- Configurable execution strategies
- Comprehensive testing framework

## Disclaimer

Cryptocurrency trading involves substantial risk. This system is provided for educational and demonstration purposes. Always test thoroughly in simulation mode before deploying with real funds. Past performance does not guarantee future results.# test
