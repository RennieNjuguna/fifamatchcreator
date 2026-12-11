import os
import shutil
import sys
from pathlib import Path

# Add the project root directory to sys.path so Passenger can import config
BASE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE_DIR))


def _sync_project_static_files():
    """Keep cPanel's symlinked staticfiles/ updated when static/ assets change via git pull."""
    src_dir = BASE_DIR / "static"
    dest_dir = BASE_DIR / "staticfiles"
    if not (src_dir.is_dir() and dest_dir.is_dir()):
        return
    for src_file in src_dir.rglob("*"):
        if not src_file.is_file():
            continue
        rel = src_file.relative_to(src_dir)
        dst_file = dest_dir / rel
        if not dst_file.exists():
            dst_file.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src_file, dst_file)
            continue
        src_stat = src_file.stat()
        dst_stat = dst_file.stat()
        if src_stat.st_size != dst_stat.st_size or src_stat.st_mtime > dst_stat.st_mtime + 1e-6:
            shutil.copy2(src_file, dst_file)


try:
    _sync_project_static_files()
except Exception:
    pass

# Set default Django settings module
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

# Expose 'application' WSGI callable
from django.core.wsgi import get_wsgi_application

application = get_wsgi_application()
