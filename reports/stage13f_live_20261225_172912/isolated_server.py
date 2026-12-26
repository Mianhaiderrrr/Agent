import sys
from pathlib import Path

root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root))

from app.local_auth import LocalAuthenticationMiddleware
import app.main as main

isolated_db = Path(sys.argv[1])
main.DB_PATH = isolated_db
main.AUTH_KEY_PATH = Path(sys.argv[2])

main.app.user_middleware = [
    middleware for middleware in main.app.user_middleware
    if middleware.cls is not LocalAuthenticationMiddleware
]
main.app.add_middleware(
    LocalAuthenticationMiddleware,
    db_path=isolated_db
)

import uvicorn
uvicorn.run(main.app, host="127.0.0.1", port=8773, log_level="warning")
