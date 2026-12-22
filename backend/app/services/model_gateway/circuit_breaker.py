"""Thread-safe per-tenant/provider circuit breaker for resilient LLM fallback."""
import threading
import time
from dataclasses import dataclass
from typing import Dict, Tuple


@dataclass
class _CircuitState:
    failures: int = 0
    opened_at: float = 0.0
    state: str = "closed"  # closed | open | half_open


class ProviderCircuitBreaker:
    def __init__(self, failure_threshold: int = 3, recovery_seconds: float = 60.0) -> None:
        self.failure_threshold = failure_threshold
        self.recovery_seconds = recovery_seconds
        self._lock = threading.Lock()
        self._states: Dict[Tuple[str, str], _CircuitState] = {}

    def allow_request(self, organization_id: str, provider: str) -> bool:
        key = (organization_id, provider)
        with self._lock:
            st = self._states.get(key)
            if not st or st.state == "closed":
                return True
            if st.state == "open":
                if (time.monotonic() - st.opened_at) >= self.recovery_seconds:
                    st.state = "half_open"
                    return True
                return False
            return True

    def record_success(self, organization_id: str, provider: str) -> None:
        key = (organization_id, provider)
        with self._lock:
            self._states[key] = _CircuitState(failures=0, opened_at=0.0, state="closed")

    def record_failure(self, organization_id: str, provider: str) -> None:
        key = (organization_id, provider)
        with self._lock:
            st = self._states.setdefault(key, _CircuitState())
            st.failures += 1
            if st.failures >= self.failure_threshold:
                st.state = "open"
                st.opened_at = time.monotonic()

    def get_status(self, organization_id: str, provider: str) -> str:
        key = (organization_id, provider)
        with self._lock:
            st = self._states.get(key)
            if not st:
                return "closed"
            if st.state == "open" and (time.monotonic() - st.opened_at) >= self.recovery_seconds:
                return "half_open"
            return st.state

    def reset(self) -> None:
        with self._lock:
            self._states.clear()


global_circuit_breaker = ProviderCircuitBreaker()
