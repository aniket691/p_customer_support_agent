"""Local development server entry point.

Host and port are read from the environment so the service can run alongside
other local projects, e.g. ``PORT=8010 python start_server.py``.
"""

import os
import sys

import uvicorn

sys.path.insert(0, ".")

if __name__ == "__main__":
    uvicorn.run(
        "app.main:app",
        host=os.getenv("HOST", "0.0.0.0"),
        port=int(os.getenv("PORT", "8000")),
        reload=False,
        log_level=os.getenv("LOG_LEVEL", "info").lower(),
    )
