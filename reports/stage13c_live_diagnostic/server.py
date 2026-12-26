
import sys
from pathlib import Path
sys.path.insert(0, r'C:\CreatorStudioAI\agent')

import uvicorn
import app.main as m
from app.local_auth import LocalAuthenticationMiddleware

m.DB_PATH = Path(r'C:\CreatorStudioAI\agent\reports\stage13c_live_diagnostic\isolated.sqlite3')
m.AUTH_KEY_PATH = Path(r'C:\CreatorStudioAI\agent\reports\stage13c_live_diagnostic\setup_key.txt')

for item in m.app.user_middleware:
    if item.cls is LocalAuthenticationMiddleware:
        item.kwargs["db_path"] = m.DB_PATH

uvicorn.run(m.app, host="127.0.0.1", port=8772, log_level="debug")
