
import os
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent

if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

from config.wsgi import application
from waitress import serve


def main():
    host = os.getenv("ERP_SERVER_HOST", "127.0.0.1").strip()
    port = int(os.getenv("ERP_SERVER_PORT", "8000"))
    threads = int(os.getenv("ERP_SERVER_THREADS", "8"))

    print(
        f"Iniciando MiProyecto ERP en {host}:{port}",
        flush=True,
    )

    serve(
        application,
        host=host,
        port=port,
        threads=threads,
        connection_limit=100,
        channel_timeout=120,
        cleanup_interval=30,
    )


if __name__ == "__main__":
    main()
