"""公開された区域境界の資料を、出典や形状を変えずに読み出す。"""

from hashlib import sha256

from app.core.settings import get_settings


def boundaries():
    content = (get_settings().knowledge_dir / "data" / "area_boundaries.geojson").read_bytes()
    return content, '"' + sha256(content).hexdigest() + '"'
