import sys
from pathlib import Path

root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root))

import uvicorn
import app.main as m

diagnostic = Path(__file__).resolve().parent
m.DB_PATH = diagnostic / "isolated.sqlite3"
m.AUTH_KEY_PATH = diagnostic / "setup_key.txt"

for item in m.app.user_middleware:
    if item.cls.__name__ == "LocalAuthenticationMiddleware":
        item.kwargs["db_path"] = m.DB_PATH

uvicorn.run(m.app, host="127.0.0.1", port=8772, log_level="info")
