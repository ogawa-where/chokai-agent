"""Read the published boundary document without changing its sources or geometry."""
from hashlib import sha256

from app.core.settings import get_settings


def boundaries():
    content = (get_settings().knowledge_dir / "data" / "area_boundaries.geojson").read_bytes()
    return content, '"' + sha256(content).hexdigest() + '"'
