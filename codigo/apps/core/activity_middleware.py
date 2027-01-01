import json
import os
import threading
from datetime import datetime, timezone
from pathlib import Path


class ActivityTrackingMiddleware:
    """Registra actividad HTTP y peticiones en curso para el apagado programado."""

    _lock = threading.Lock()
    _active_requests = 0

    def __init__(self, get_response):
        self.get_response = get_response
        data_dir = Path(os.environ.get("ERP_DATA_DIR", ".")).expanduser().resolve()
        self.state_dir = data_dir / "runtime"
        self.state_file = self.state_dir / "erp_activity.json"
        with self.__class__._lock:
            self._write_state()

    def _write_state(self):
        now = datetime.now(timezone.utc).isoformat()
        payload = {
            "last_activity_utc": now,
            "active_requests": self.__class__._active_requests,
        }
        self.state_dir.mkdir(parents=True, exist_ok=True)
        temporary = self.state_file.with_suffix(".tmp")
        temporary.write_text(json.dumps(payload), encoding="utf-8")
        os.replace(temporary, self.state_file)

    def __call__(self, request):
        cls = self.__class__
        with cls._lock:
            cls._active_requests += 1
            self._write_state()
        try:
            return self.get_response(request)
        finally:
            with cls._lock:
                cls._active_requests = max(0, cls._active_requests - 1)
                self._write_state()
