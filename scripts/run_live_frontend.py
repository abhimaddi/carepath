"""Build and serve the live frontend with origins from backend configuration."""
import os
from pathlib import Path
import subprocess
import sys
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))
from app.config import settings

s = settings()
origin = urlsplit(s.public_app_origin)
if origin.hostname not in ('localhost', '127.0.0.1') or not origin.port:
    raise SystemExit('This local launcher requires an explicitly configured loopback PUBLIC_APP_ORIGIN and port')
env = {**os.environ, 'NEXT_PUBLIC_API_ORIGIN': s.public_api_origin,
       'NEXT_PUBLIC_SPECIALIST_INBOX_URL': f'https://{s.specialist_host}/hcp',
       'PUBLIC_APP_ORIGIN': s.public_app_origin, 'NEXT_DIST_DIR': '.next-live'}
# Never copy backend credential settings into the frontend environment.
subprocess.run(['npm', 'run', 'build'], cwd=ROOT/'frontend', env=env, check=True)
subprocess.run(['npm', 'run', 'start', '--', '--hostname', '0.0.0.0', '--port', str(origin.port)], cwd=ROOT/'frontend', env=env, check=True)
