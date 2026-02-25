"""Currency conversion utilities."""

import requests
import os
from datetime import datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP
import yaml
from pathlib import Path


class CurrencyConverter:
    
    OANDA_API_URL = "https://www.oanda.com/rates/api/v2/rates/spot.json"
    
    def __init__(self, api_key: str = None, config_dir: str = None, cache_duration_hours: int = 24):
        self.api_key = api_key or os.getenv("OANDA_API_KEY")
        self.cache_duration = timedelta(hours=cache_duration_hours)
        self._rate_cache = {}
        self._cache_timestamp = None
        self.fallback_rate = 1550.00
        
        if config_dir:
            self._load_fallback_rate(config_dir)
    
    def _load_fallback_rate(self, config_dir: str):
        try:
            config_path = Path(config_dir) / "deductions.yaml"
            with open(config_path, "r") as f:
                config = yaml.safe_load(f)
            self.fallback_rate = config.get("currency", {}).get("fallback_rate", 1550.00)
        except Exception:
            pass
    
    def _is_cache_valid(self) -> bool:
        if not self._cache_timestamp:
            return False
        return datetime.now() - self._cache_timestamp < self.cache_duration
    
    def get_exchange_rate(self, from_currency: str = "NGN", to_currency: str = "USD") -> float:
        cache_key = f"{from_currency}_{to_currency}"
        
        if self._is_cache_valid() and cache_key in self._rate_cache:
            return self._rate_cache[cache_key]
        
        if self.api_key:
            try:
                rate = self._fetch_oanda_rate(from_currency, to_currency)
                self._rate_cache[cache_key] = rate
                self._cache_timestamp = datetime.now()
                return rate
            except Exception:
                pass
        
        try:
            rate = self._fetch_free_rate(from_currency, to_currency)
            self._rate_cache[cache_key] = rate
            self._cache_timestamp = datetime.now()
            return rate
        except Exception:
            pass
        
        return self.fallback_rate
    
    def _fetch_oanda_rate(self, from_currency: str, to_currency: str) -> float:
        headers = {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}
        params = {"base": to_currency, "quote": from_currency}
        
        response = requests.get(self.OANDA_API_URL, headers=headers, params=params, timeout=10)
        response.raise_for_status()
        
        data = response.json()
        rate = data.get("quotes", [{}])[0].get("midpoint", self.fallback_rate)
        return float(rate)
    
    def _fetch_free_rate(self, from_currency: str, to_currency: str) -> float:
        url = "https://api.exchangerate.host/convert"
        params = {"from": to_currency, "to": from_currency, "amount": 1}
        
        response = requests.get(url, params=params, timeout=10)
        response.raise_for_status()
        
        data = response.json()
        if data.get("success"):
            return float(data.get("result", self.fallback_rate))
        
        raise ValueError("API returned unsuccessful response")
    
    def convert(self, amount: Decimal, from_currency: str = "NGN", to_currency: str = "USD", rate: float = None) -> Decimal:
        if rate is None:
            rate = self.get_exchange_rate(from_currency, to_currency)
        
        converted = amount / Decimal(str(rate))
        return converted.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    
    def format_currency(self, amount: Decimal, currency: str, include_symbol: bool = True) -> str:
        symbols = {"NGN": "₦", "USD": "$", "EUR": "€", "GBP": "£"}
        symbol = symbols.get(currency, currency + " ")
        formatted = f"{amount:,.2f}"
        return f"{symbol}{formatted}" if include_symbol else formatted


class MockCurrencyConverter:
    
    def __init__(self, fixed_rate: float = 1550.00):
        self.fixed_rate = fixed_rate
    
    def get_exchange_rate(self, from_currency: str = "NGN", to_currency: str = "USD") -> float:
        return self.fixed_rate
    
    def convert(self, amount: Decimal, from_currency: str = "NGN", to_currency: str = "USD", rate: float = None) -> Decimal:
        rate = rate or self.fixed_rate
        converted = amount / Decimal(str(rate))
        return converted.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    
    def format_currency(self, amount: Decimal, currency: str, include_symbol: bool = True) -> str:
        symbols = {"NGN": "₦", "USD": "$", "EUR": "€", "GBP": "£"}
        symbol = symbols.get(currency, currency + " ")
        formatted = f"{amount:,.2f}"
        return f"{symbol}{formatted}" if include_symbol else formatted


def get_currency_converter(use_mock: bool = False, config_dir: str = None):
    if use_mock:
        return MockCurrencyConverter()
    return CurrencyConverter(config_dir=config_dir)
