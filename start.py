"""Run the packaged frontend and FastAPI together on loopback."""
from pathlib import Path
import os
import sys
import uvicorn
from fastapi.staticfiles import StaticFiles

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / 'backend'))
os.environ.setdefault('SMOKING_RUN_MODE', 'submission_static')
from app.main import app

if __name__ == '__main__':
    app.mount('/', StaticFiles(directory=ROOT / 'frontend/dist', html=True), name='site')
    uvicorn.run(app, host='127.0.0.1', port=18084)

