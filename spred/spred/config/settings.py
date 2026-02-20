"""
Main configuration settings for the multi-exchange crypto arbitrage system
"""
import os
import json
from typing import Dict, List, Any
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class SystemConfig:
    """System-wide configuration settings"""
    # General settings
    log_level: str = "INFO"
    heartbeat_interval: int = 30  # seconds
    debug_mode: bool = False
    
    # Arbitrage settings
    min_net_spread_threshold: float = 0.001  # 0.1%
    target_position_size: float = 0.1
    max_position_imbalance: float = 0.01  # 1% of target position
    min_fill_ratio: float = 0.95  # 95% minimum fill
    slippage_tolerance: float = 0.001  # 0.1% slippage tolerance
    
    # Timeout settings
    order_placement_timeout: float = 5.0  # seconds
    fill_monitoring_timeout: float = 30.0  # seconds
    websocket_reconnect_delay: float = 5.0  # seconds
    
    # Exchange settings
    exchanges: List[str] = field(default_factory=lambda: ["Binance", "Bybit", "OKX"])
    symbols: List[str] = field(default_factory=lambda: ["BTCUSDT", "ETHUSDT"])
    
    # Data settings
    market_data_refresh_interval: float = 0.1  # seconds
    order_book_depth: int = 20  # number of levels to track


@dataclass
class ExchangeCredentials:
    """Exchange API credentials"""
    api_keys: Dict[str, str] = field(default_factory=dict)  # exchange -> api_key
    secrets: Dict[str, str] = field(default_factory=dict)   # exchange -> secret
    passphrases: Dict[str, str] = field(default_factory=dict)  # For exchanges that require passphrase


@dataclass
class RiskConfig:
    """Risk management configuration"""
    max_position_per_symbol: float = 10.0
    max_total_exposure: float = 1000000.0  # $1M
    max_daily_loss: float = 50000.0  # $50k
    max_drawdown: float = 0.10  # 10%
    max_open_arbitrages: int = 20
    correlation_threshold: float = 0.7
    max_leverage: float = 10.0  # Maximum leverage allowed
    max_volatility_factor: float = 2.0  # Factor to reduce position size in high volatility
    circuit_breaker_enabled: bool = True


@dataclass
class DatabaseConfig:
    """Database configuration"""
    host: str = "localhost"
    port: int = 5432
    username: str = "spred_user"
    password: str = ""
    database: str = "spred_db"
    pool_size: int = 10
    pool_timeout: int = 30
    echo: bool = False  # Enable SQL logging


@dataclass
class RedisConfig:
    """Redis configuration"""
    host: str = "localhost"
    port: int = 6379
    db: int = 0
    password: str = ""
    ssl: bool = False
    connection_timeout: int = 30


@dataclass
class MonitoringConfig:
    """Monitoring and alerting configuration"""
    prometheus_enabled: bool = True
    prometheus_port: int = 9090
    grafana_url: str = "http://localhost:3000"
    alert_email: str = ""
    webhook_urls: List[str] = field(default_factory=list)
    metrics_collection_interval: float = 10.0  # seconds
    alert_on_circuit_breaker: bool = True
    alert_on_high_latency: bool = True
    high_latency_threshold: float = 100.0  # milliseconds


class ConfigManager:
    """
    Centralized configuration manager that loads settings from various sources
    including environment variables, config files, and defaults
    """
    
    def __init__(self, config_path: str = None):
        self.config_path = config_path or "config.json"
        self.system_config = SystemConfig()
        self.exchange_credentials = ExchangeCredentials()
        self.risk_config = RiskConfig()
        self.database_config = DatabaseConfig()
        self.redis_config = RedisConfig()
        self.monitoring_config = MonitoringConfig()
        
        self.load_config()
    
    def load_config(self):
        """
        Load configuration from file and environment variables
        """
        # Load from file if it exists
        if os.path.exists(self.config_path):
            self._load_from_file()
        
        # Override with environment variables
        self._load_from_env()
    
    def _load_from_file(self):
        """
        Load configuration from JSON file
        """
        try:
            with open(self.config_path, 'r') as f:
                config_data = json.load(f)
            
            # Load system config
            if 'system' in config_data:
                sys_config = config_data['system']
                self.system_config.log_level = sys_config.get('log_level', self.system_config.log_level)
                self.system_config.heartbeat_interval = sys_config.get('heartbeat_interval', self.system_config.heartbeat_interval)
                self.system_config.debug_mode = sys_config.get('debug_mode', self.system_config.debug_mode)
                self.system_config.min_net_spread_threshold = sys_config.get('min_net_spread_threshold', self.system_config.min_net_spread_threshold)
                self.system_config.target_position_size = sys_config.get('target_position_size', self.system_config.target_position_size)
                self.system_config.max_position_imbalance = sys_config.get('max_position_imbalance', self.system_config.max_position_imbalance)
                self.system_config.min_fill_ratio = sys_config.get('min_fill_ratio', self.system_config.min_fill_ratio)
                self.system_config.order_placement_timeout = sys_config.get('order_placement_timeout', self.system_config.order_placement_timeout)
                self.system_config.fill_monitoring_timeout = sys_config.get('fill_monitoring_timeout', self.system_config.fill_monitoring_timeout)
                self.system_config.exchanges = sys_config.get('exchanges', self.system_config.exchanges)
                self.system_config.symbols = sys_config.get('symbols', self.system_config.symbols)
            
            # Load risk config
            if 'risk' in config_data:
                risk_config = config_data['risk']
                self.risk_config.max_position_per_symbol = risk_config.get('max_position_per_symbol', self.risk_config.max_position_per_symbol)
                self.risk_config.max_total_exposure = risk_config.get('max_total_exposure', self.risk_config.max_total_exposure)
                self.risk_config.max_daily_loss = risk_config.get('max_daily_loss', self.risk_config.max_daily_loss)
                self.risk_config.max_drawdown = risk_config.get('max_drawdown', self.risk_config.max_drawdown)
                self.risk_config.max_open_arbitrages = risk_config.get('max_open_arbitrages', self.risk_config.max_open_arbitrages)
            
            # Load database config
            if 'database' in config_data:
                db_config = config_data['database']
                self.database_config.host = db_config.get('host', self.database_config.host)
                self.database_config.port = db_config.get('port', self.database_config.port)
                self.database_config.username = db_config.get('username', self.database_config.username)
                self.database_config.password = db_config.get('password', self.database_config.password)
                self.database_config.database = db_config.get('database', self.database_config.database)
            
            # Load Redis config
            if 'redis' in config_data:
                redis_config = config_data['redis']
                self.redis_config.host = redis_config.get('host', self.redis_config.host)
                self.redis_config.port = redis_config.get('port', self.redis_config.port)
                self.redis_config.db = redis_config.get('db', self.redis_config.db)
                self.redis_config.password = redis_config.get('password', self.redis_config.password)
            
            # Load monitoring config
            if 'monitoring' in config_data:
                mon_config = config_data['monitoring']
                self.monitoring_config.prometheus_enabled = mon_config.get('prometheus_enabled', self.monitoring_config.prometheus_enabled)
                self.monitoring_config.prometheus_port = mon_config.get('prometheus_port', self.monitoring_config.prometheus_port)
                self.monitoring_config.alert_email = mon_config.get('alert_email', self.monitoring_config.alert_email)
                self.monitoring_config.webhook_urls = mon_config.get('webhook_urls', self.monitoring_config.webhook_urls)
            
        except FileNotFoundError:
            print(f"Config file {self.config_path} not found, using defaults")
        except json.JSONDecodeError as e:
            print(f"Error parsing config file {self.config_path}: {e}")
    
    def _load_from_env(self):
        """
        Load configuration from environment variables
        Environment variables take precedence over file config
        """
        # System config from env
        self.system_config.log_level = os.getenv('LOG_LEVEL', self.system_config.log_level)
        self.system_config.heartbeat_interval = int(os.getenv('HEARTBEAT_INTERVAL', self.system_config.heartbeat_interval))
        self.system_config.debug_mode = os.getenv('DEBUG_MODE', str(self.system_config.debug_mode)).lower() == 'true'
        self.system_config.min_net_spread_threshold = float(os.getenv('MIN_NET_SPREAD_THRESHOLD', self.system_config.min_net_spread_threshold))
        self.system_config.target_position_size = float(os.getenv('TARGET_POSITION_SIZE', self.system_config.target_position_size))
        self.system_config.max_position_imbalance = float(os.getenv('MAX_POSITION_IMBALANCE', self.system_config.max_position_imbalance))
        self.system_config.min_fill_ratio = float(os.getenv('MIN_FILL_RATIO', self.system_config.min_fill_ratio))
        self.system_config.order_placement_timeout = float(os.getenv('ORDER_PLACEMENT_TIMEOUT', self.system_config.order_placement_timeout))
        self.system_config.fill_monitoring_timeout = float(os.getenv('FILL_MONITORING_TIMEOUT', self.system_config.fill_monitoring_timeout))
        
        exchanges_str = os.getenv('EXCHANGES')
        if exchanges_str:
            self.system_config.exchanges = exchanges_str.split(',')
        
        symbols_str = os.getenv('SYMBOLS')
        if symbols_str:
            self.system_config.symbols = symbols_str.split(',')
        
        # Risk config from env
        self.risk_config.max_position_per_symbol = float(os.getenv('MAX_POSITION_PER_SYMBOL', self.risk_config.max_position_per_symbol))
        self.risk_config.max_total_exposure = float(os.getenv('MAX_TOTAL_EXPOSURE', self.risk_config.max_total_exposure))
        self.risk_config.max_daily_loss = float(os.getenv('MAX_DAILY_LOSS', self.risk_config.max_daily_loss))
        self.risk_config.max_drawdown = float(os.getenv('MAX_DRAWDOWN', self.risk_config.max_drawdown))
        self.risk_config.max_open_arbitrages = int(os.getenv('MAX_OPEN_ARBITRAGES', self.risk_config.max_open_arbitrages))
        
        # Database config from env
        self.database_config.host = os.getenv('DB_HOST', self.database_config.host)
        self.database_config.port = int(os.getenv('DB_PORT', self.database_config.port))
        self.database_config.username = os.getenv('DB_USERNAME', self.database_config.username)
        self.database_config.password = os.getenv('DB_PASSWORD', self.database_config.password)
        self.database_config.database = os.getenv('DB_NAME', self.database_config.database)
        
        # Redis config from env
        self.redis_config.host = os.getenv('REDIS_HOST', self.redis_config.host)
        self.redis_config.port = int(os.getenv('REDIS_PORT', self.redis_config.port))
        self.redis_config.db = int(os.getenv('REDIS_DB', self.redis_config.db))
        self.redis_config.password = os.getenv('REDIS_PASSWORD', self.redis_config.password)
        
        # Monitoring config from env
        self.monitoring_config.prometheus_enabled = os.getenv('PROMETHEUS_ENABLED', str(self.monitoring_config.prometheus_enabled)).lower() == 'true'
        self.monitoring_config.prometheus_port = int(os.getenv('PROMETHEUS_PORT', self.monitoring_config.prometheus_port))
        self.monitoring_config.alert_email = os.getenv('ALERT_EMAIL', self.monitoring_config.alert_email)
        
        # Exchange credentials from env
        for exchange in self.system_config.exchanges:
            api_key_var = f"{exchange.upper()}_API_KEY"
            secret_var = f"{exchange.upper()}_SECRET"
            passphrase_var = f"{exchange.upper()}_PASSPHRASE"
            
            if os.getenv(api_key_var):
                self.exchange_credentials.api_keys[exchange.lower()] = os.getenv(api_key_var)
            if os.getenv(secret_var):
                self.exchange_credentials.secrets[exchange.lower()] = os.getenv(secret_var)
            if os.getenv(passphrase_var):
                self.exchange_credentials.passphrases[exchange.lower()] = os.getenv(passphrase_var)
    
    def save_config(self, path: str = None):
        """
        Save current configuration to file
        """
        path = path or self.config_path
        config_data = {
            'system': {
                'log_level': self.system_config.log_level,
                'heartbeat_interval': self.system_config.heartbeat_interval,
                'debug_mode': self.system_config.debug_mode,
                'min_net_spread_threshold': self.system_config.min_net_spread_threshold,
                'target_position_size': self.system_config.target_position_size,
                'max_position_imbalance': self.system_config.max_position_imbalance,
                'min_fill_ratio': self.system_config.min_fill_ratio,
                'order_placement_timeout': self.system_config.order_placement_timeout,
                'fill_monitoring_timeout': self.system_config.fill_monitoring_timeout,
                'exchanges': self.system_config.exchanges,
                'symbols': self.system_config.symbols
            },
            'risk': {
                'max_position_per_symbol': self.risk_config.max_position_per_symbol,
                'max_total_exposure': self.risk_config.max_total_exposure,
                'max_daily_loss': self.risk_config.max_daily_loss,
                'max_drawdown': self.risk_config.max_drawdown,
                'max_open_arbitrages': self.risk_config.max_open_arbitrages
            },
            'database': {
                'host': self.database_config.host,
                'port': self.database_config.port,
                'username': self.database_config.username,
                'database': self.database_config.database
            },
            'redis': {
                'host': self.redis_config.host,
                'port': self.redis_config.port,
                'db': self.redis_config.db
            },
            'monitoring': {
                'prometheus_enabled': self.monitoring_config.prometheus_enabled,
                'prometheus_port': self.monitoring_config.prometheus_port,
                'alert_email': self.monitoring_config.alert_email,
                'webhook_urls': self.monitoring_config.webhook_urls
            }
        }
        
        with open(path, 'w') as f:
            json.dump(config_data, f, indent=2)
    
    def validate_config(self) -> List[str]:
        """
        Validate configuration and return list of validation errors
        """
        errors = []
        
        # Validate position sizes
        if self.system_config.target_position_size <= 0:
            errors.append("Target position size must be greater than 0")
        
        # Validate spread threshold
        if self.system_config.min_net_spread_threshold <= 0:
            errors.append("Minimum net spread threshold must be greater than 0")
        
        # Validate risk limits
        if self.risk_config.max_position_per_symbol <= 0:
            errors.append("Max position per symbol must be greater than 0")
        
        if self.risk_config.max_total_exposure <= 0:
            errors.append("Max total exposure must be greater than 0")
        
        if self.risk_config.max_daily_loss <= 0:
            errors.append("Max daily loss must be greater than 0")
        
        # Validate exchange credentials
        for exchange in self.system_config.exchanges:
            if exchange.lower() not in self.exchange_credentials.api_keys:
                errors.append(f"No API key found for exchange: {exchange}")
            if exchange.lower() not in self.exchange_credentials.secrets:
                errors.append(f"No secret found for exchange: {exchange}")
        
        return errors
    
    def get_connection_string(self) -> str:
        """
        Get database connection string
        """
        return f"postgresql://{self.database_config.username}:{self.database_config.password}@{self.database_config.host}:{self.database_config.port}/{self.database_config.database}"


# Global config instance
_config_instance = None


def get_config() -> ConfigManager:
    """
    Get the global configuration instance
    """
    global _config_instance
    if _config_instance is None:
        _config_instance = ConfigManager()
    return _config_instance


def init_config(config_path: str = None) -> ConfigManager:
    """
    Initialize the configuration manager
    """
    global _config_instance
    _config_instance = ConfigManager(config_path)
    return _config_instance