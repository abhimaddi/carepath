"""Export only the existing /hcp page for the Specialist host's Nginx."""
import os
from pathlib import Path
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "frontend"
BUILD = ROOT / "work" / "hcp-export"
BUILD.mkdir(parents=True, exist_ok=True)
for name in ("app/hcp/page.tsx", "app/layout.tsx", "app/globals.css", "components/chrome.tsx",
             "lib/api.ts", "lib/api-types.ts", "package.json", "postcss.config.mjs"):
    dest = BUILD / name
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(SOURCE / name, dest)
if not (BUILD / "node_modules").exists():
    (BUILD / "node_modules").symlink_to(SOURCE / "node_modules", target_is_directory=True)
(BUILD / "tsconfig.json").write_bytes(subprocess.check_output(
    ["git", "show", "HEAD:frontend/tsconfig.json"], cwd=ROOT))
(BUILD / "next.config.mjs").write_text(
    'export default { output: "export", assetPrefix: "/hcp", };\n')
# Only public configuration enters the standalone browser build.
env = {key: value for key, value in os.environ.items()
       if key in ("PATH", "HOME", "TMPDIR", "LANG")}
env.update(NEXT_PUBLIC_API_ORIGIN="https://specialist.trycarepath.us/hcp",
           NEXT_PUBLIC_SPECIALIST_INBOX_URL="https://specialist.trycarepath.us/hcp",
           NEXT_TELEMETRY_DISABLED="1")
subprocess.run(["npm", "run", "build"], cwd=BUILD, env=env, check=True)
print(f"HCP static export: {BUILD / 'out'}")
