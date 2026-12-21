"""Start the shop with uvicorn (2 worker processes). uvicorn's own lines (process start, worker
death and restart) use the shop's format and go to the root logger, which shop.setup_logging()
gives a stdout handler and a per-process file (/logs/app.<pid>.log), so no two processes ever
write the same file."""

import os

import uvicorn
from shop import DATEFMT, FORMAT  # importing shop also configures the root logger

LOG_CONFIG = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"shop": {"format": FORMAT, "datefmt": DATEFMT}},
    "loggers": {
        "uvicorn": {"level": "INFO", "propagate": True},
        "uvicorn.error": {"level": "INFO"},
        "uvicorn.access": {"level": "WARNING"},
    },
}

if __name__ == "__main__":
    uvicorn.run(
        "shop:app",
        host="0.0.0.0",
        port=8080,
        workers=int(os.environ.get("WORKERS", "2")),
        log_config=LOG_CONFIG,
        timeout_keep_alive=5,
    )
