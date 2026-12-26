import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

# Import the auth middleware class, then configure the isolated DB
# before the FastAPI application is imported.
from app.local_auth import LocalAuthenticationMiddleware

import app.main as main

isolated_db = Path(sys.argv[1])
main.AUTH_KEY_PATH = Path(sys.argv[2])
main.DB_PATH = isolated_db

# Replace only the middleware instance in this isolated test app.
# Preserve the browser security middleware and all other middleware.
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
