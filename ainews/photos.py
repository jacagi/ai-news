"""Finds a properly licensed photo for an article and stores it as WebP.

Only two kinds of photo are used, and both are credited on the page:

1. Photos signed "Pool Moncloa" on a La Moncloa page the article cites. La Moncloa's
   legal notice allows reuse of its content with the source cited, except material
   whose rights belong to third parties, and says "Las imágenes firmadas Pool Moncloa
   son de libre acceso". Photos with any other credit (news agencies) are skipped.
2. The lead image of the Spanish Wikipedia article on the story's main subject, only
   when Wikimedia Commons lists it under a free licence (public domain, CC0, CC BY,
   CC BY-SA). It is shown as an archive image ("imagen de archivo").

No image is ever generated.
"""

from __future__ import annotations

import hashlib
import html
import io
import logging
import re
from dataclasses import asdict, dataclass
from pathlib import Path
from urllib.parse import urljoin, urlparse

import httpx
from PIL import Image

log = logging.getLogger(__name__)

MAX_DOWNLOAD = 20 * 1024 * 1024
FULL_WIDTH = 1200
THUMB_WIDTH = 600
MONCLOA_HOST = "lamoncloa.gob.es"
MONCLOA_ORIGIN = "Origen de los datos: sitio web de lamoncloa.gob.es. Ministerio de la Presidencia"
MONCLOA_LEGAL = "https://www.lamoncloa.gob.es/Paginas/es_AvisoLegal.aspx"
FREE_LICENSES = re.compile(r"^(public domain|dominio público|cc0|cc[ -]by(-sa)?\b)", re.IGNORECASE)

_IMG_RE = re.compile(r"<img\b[^>]*>", re.IGNORECASE)
_ATTR_RE = re.compile(r'(\w[\w-]*)\s*=\s*"([^"]*)"')
# The credit must come right after the image, so it can't be taken from a different photo.
_CREDIT_RE = re.compile(r'\s*<span class="AutorF[^"]*">(.*?)</span>\s*</span>', re.IGNORECASE | re.DOTALL)
_TAG_RE = re.compile(r"<[^>]+>")


@dataclass
class Photo:
    image_url: str     # where the image file was downloaded from
    page_url: str      # page that shows the photo with its credit
    caption: str
    credit: str        # photographer / author as published
    license: str       # licence name, or the terms it is used under
    license_url: str
    archive: bool = False  # a file photo of the subject, not of this event
    file: str = ""     # stored image, relative to content/images (full size)
    thumb: str = ""    # stored thumbnail, relative to content/images
    width: int = 0
    height: int = 0

    def to_dict(self) -> dict:
        return asdict(self)


def _text(fragment: str) -> str:
    return " ".join(html.unescape(_TAG_RE.sub(" ", fragment)).split())


def is_moncloa(url: str) -> bool:
    host = (urlparse(url).hostname or "").lower()
    return host == MONCLOA_HOST or host.endswith("." + MONCLOA_HOST)


def moncloa_photo(page_html: str, page_url: str) -> Photo | None:
    """The first photo on a La Moncloa page whose published credit is 'Pool Moncloa'."""
    for match in _IMG_RE.finditer(page_html):
        attrs = dict(_ATTR_RE.findall(match.group(0)))
        src = attrs.get("src", "")
        if not re.search(r"\.(jpe?g|png)(\?|$)", src, re.IGNORECASE):
            continue
        # The credit follows the image: <span class="AutorF"><span>caption</span> | Pool Moncloa/ Name</span>
        credit_match = _CREDIT_RE.match(page_html, match.end(), match.end() + 2000)
        if not credit_match:
            continue
        caption_html, _, credit_html = credit_match.group(1).rpartition("|")
        credit = _text(credit_html)
        if not credit.lower().startswith("pool moncloa"):
            continue
        name = credit.split("/", 1)[1].strip() if "/" in credit else ""
        image_url = urljoin(page_url, src.split("?", 1)[0])
        if not is_moncloa(image_url):
            continue
        return Photo(
            image_url=image_url,
            page_url=page_url,
            caption=_text(caption_html) or _text(attrs.get("alt", "")),
            credit=f"Pool Moncloa / {name}" if name else "Pool Moncloa",
            license=MONCLOA_ORIGIN,
            license_url=MONCLOA_LEGAL,
        )
    return None


class PhotoFinder:
    def __init__(self, user_agent: str, client: httpx.Client | None = None):
        self.client = client or httpx.Client(
            timeout=20, follow_redirects=True, headers={"User-Agent": user_agent}
        )

    def find(self, source_urls: list[str], subject: str) -> Photo | None:
        for url in [u for u in source_urls if is_moncloa(u)][:3]:
            try:
                response = self.client.get(url)
                response.raise_for_status()
            except httpx.HTTPError as exc:
                log.info("Could not read %s for a photo: %s", url, exc)
                continue
            photo = moncloa_photo(response.text, str(response.url))
            if photo:
                return photo
        if subject:
            try:
                return self.wikipedia_photo(subject)
            except (httpx.HTTPError, ValueError, KeyError) as exc:
                log.info("Wikipedia photo lookup failed for %r: %s", subject, exc)
        return None

    def wikipedia_photo(self, subject: str) -> Photo | None:
        """Lead image of the Spanish Wikipedia article on `subject`, if freely licensed."""
        response = self.client.get("https://es.wikipedia.org/w/api.php", params={
            "action": "query", "format": "json", "formatversion": "2", "redirects": "1",
            "titles": subject, "prop": "pageimages|pageprops", "piprop": "name", "pilicense": "free",
        })
        response.raise_for_status()
        pages = response.json().get("query", {}).get("pages", [])
        page = pages[0] if pages else {}
        if page.get("missing") or "disambiguation" in (page.get("pageprops") or {}) or not page.get("pageimage"):
            return None
        title = page["title"]

        response = self.client.get("https://commons.wikimedia.org/w/api.php", params={
            "action": "query", "format": "json", "formatversion": "2",
            "titles": f"File:{page['pageimage']}", "prop": "imageinfo",
            "iiprop": "url|extmetadata|mime", "iiurlwidth": str(FULL_WIDTH),
        })
        response.raise_for_status()
        files = response.json().get("query", {}).get("pages", [])
        info = (files[0].get("imageinfo") or [{}])[0] if files else {}
        if info.get("mime") not in ("image/jpeg", "image/png", "image/webp"):
            return None
        meta = info.get("extmetadata") or {}
        license_name = _text(meta.get("LicenseShortName", {}).get("value", ""))
        if not FREE_LICENSES.match(license_name):
            log.info("Wikipedia image for %r has licence %r; not used", subject, license_name)
            return None
        artist = _text(meta.get("Artist", {}).get("value", "")) or "Autor desconocido"
        return Photo(
            image_url=info.get("thumburl") or info["url"],
            page_url=info.get("descriptionurl", ""),
            caption=title,
            credit=f"{artist} / Wikimedia Commons",
            license=license_name,
            license_url=meta.get("LicenseUrl", {}).get("value", ""),
            archive=True,
        )

    def download(self, photo: Photo, images_dir: Path, date_path: str) -> bool:
        """Fetch the image and store a full-size and a thumbnail WebP. False if it fails."""
        try:
            with self.client.stream("GET", photo.image_url) as response:
                response.raise_for_status()
                data = bytearray()
                for chunk in response.iter_bytes():
                    data.extend(chunk)
                    if len(data) > MAX_DOWNLOAD:
                        raise ValueError("image too large")
            image = Image.open(io.BytesIO(bytes(data)))
            image.load()
        except (httpx.HTTPError, ValueError, OSError) as exc:
            log.warning("Photo download failed (%s): %s", photo.image_url, exc)
            return False
        image = image.convert("RGB")
        name = hashlib.sha1(photo.image_url.encode()).hexdigest()[:12]
        folder = images_dir / date_path
        folder.mkdir(parents=True, exist_ok=True)
        full = _resized(image, FULL_WIDTH)
        thumb = _resized(image, THUMB_WIDTH)
        full.save(folder / f"{name}.webp", "WEBP", quality=78, method=6)
        thumb.save(folder / f"{name}-{THUMB_WIDTH}.webp", "WEBP", quality=75, method=6)
        photo.file = f"{date_path}/{name}.webp"
        photo.thumb = f"{date_path}/{name}-{THUMB_WIDTH}.webp"
        photo.width, photo.height = full.size
        return True


def _resized(image: Image.Image, width: int) -> Image.Image:
    if image.width <= width:
        return image.copy()
    height = round(image.height * width / image.width)
    return image.resize((width, height), Image.LANCZOS)
