import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import app.main as main

main.DB_PATH = Path(sys.argv[1])
main.AUTH_KEY_PATH = Path(sys.argv[2])

import uvicorn
uvicorn.run(main.app, host="127.0.0.1", port=8773, log_level="warning")
