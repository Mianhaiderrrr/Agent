import sys
import uvicorn
import app.main as main
main.DB_PATH = sys.argv[1]
uvicorn.run(main.app, host="127.0.0.1", port=8773, log_level="error")
