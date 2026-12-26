import os, sys
sys.path.insert(0, os.getcwd())
import uvicorn
import app.main as main
main.DB_PATH = os.environ["JARVIS_TEST_DB"]
uvicorn.run(main.app, host="127.0.0.1", port=8772, log_level="error")
