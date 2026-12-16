import io
from pathlib import Path

import httpx
from PIL import Image

from ainews.cards import render_card
from ainews.photos import Photo, PhotoFinder, moncloa_photo

PAGE = "https://www.lamoncloa.gob.es/consejodeministros/resumenes/Paginas/2026/151226-rueda-prensa-ministros.aspx"

MONCLOA_HTML = """
<img src="/gobierno/PublishingImages/CarasGobierno/ministra.png" alt="Retrato" class="itemImage" />
<p>Texto de la noticia.</p>
<p><img src="/multimedia/fotos/agencia.jpg?RenditionID=34" alt="Foto de agencia" /><span class="AutorF rs_skip"><span class="semibold">Una foto de agencia</span> | EFE / Fotógrafo</span></span></p>
<p><img src="/multimedia/fotos/consejoministros/PublishingImages/2026/151226-rueda-prensa-saiz.jpg?RenditionID=34" alt="La ministra Elma Saiz" /><span class="AutorF rs_skip renditionid34"><span class="semibold">La ministra Elma Saiz, durante la rueda de prensa tras el Consejo de Ministros.</span> | Pool Moncloa/ Borja Puig de la Bellacasa</span></span></p>
"""


def jpeg(width=1600, height=1000) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (width, height), (120, 80, 40)).save(buf, "JPEG")
    return buf.getvalue()


def test_moncloa_photo_needs_pool_moncloa_credit_right_after_the_image():
    photo = moncloa_photo(MONCLOA_HTML, PAGE)
    assert photo.image_url == ("https://www.lamoncloa.gob.es/multimedia/fotos/consejoministros/"
                               "PublishingImages/2026/151226-rueda-prensa-saiz.jpg")
    assert photo.credit == "Pool Moncloa / Borja Puig de la Bellacasa"
    assert photo.caption.startswith("La ministra Elma Saiz, durante la rueda de prensa")
    assert not photo.archive and "lamoncloa.gob.es" in photo.license
    # Agency photos only: nothing.
    assert moncloa_photo(MONCLOA_HTML.split("<p><img src=\"/multimedia/fotos/consejo")[0], PAGE) is None


def wiki_transport(license_name="CC BY-SA 4.0", disambiguation=False, mime="image/jpeg"):
    def handler(request: httpx.Request) -> httpx.Response:
        host = request.url.host
        if host == "es.wikipedia.org":
            page = {"title": "Elma Saiz", "pageimage": "Elma_Saiz_2024.jpg"}
            if disambiguation:
                page["pageprops"] = {"disambiguation": ""}
            return httpx.Response(200, json={"query": {"pages": [page]}})
        if host == "commons.wikimedia.org":
            info = {
                "url": "https://upload.wikimedia.org/a/Elma_Saiz_2024.jpg",
                "thumburl": "https://upload.wikimedia.org/a/1200px-Elma_Saiz_2024.jpg",
                "descriptionurl": "https://commons.wikimedia.org/wiki/File:Elma_Saiz_2024.jpg",
                "mime": mime,
                "extmetadata": {
                    "LicenseShortName": {"value": license_name},
                    "LicenseUrl": {"value": "https://creativecommons.org/licenses/by-sa/4.0"},
                    "Artist": {"value": '<a href="//commons.wikimedia.org/wiki/User:X">Pool Moncloa</a>'},
                },
            }
            return httpx.Response(200, json={"query": {"pages": [{"imageinfo": [info]}]}})
        if host == "upload.wikimedia.org":
            return httpx.Response(200, content=jpeg(900, 1200), headers={"content-type": "image/jpeg"})
        if host == "www.lamoncloa.gob.es" and request.url.path.endswith(".aspx"):
            return httpx.Response(200, text=MONCLOA_HTML)
        if host == "www.lamoncloa.gob.es":
            return httpx.Response(200, content=jpeg(), headers={"content-type": "image/jpeg"})
        return httpx.Response(404)
    return httpx.MockTransport(handler)


def finder(**kwargs) -> PhotoFinder:
    return PhotoFinder("test", client=httpx.Client(transport=wiki_transport(**kwargs)))


def test_wikipedia_photo_only_with_a_free_licence():
    photo = finder().wikipedia_photo("Elma Saiz")
    assert photo.archive and photo.caption == "Elma Saiz"
    assert photo.credit == "Pool Moncloa / Wikimedia Commons" and photo.license == "CC BY-SA 4.0"
    assert photo.image_url.endswith("1200px-Elma_Saiz_2024.jpg")
    assert finder(license_name="Fair use").wikipedia_photo("Elma Saiz") is None
    assert finder(disambiguation=True).wikipedia_photo("Elma Saiz") is None
    assert finder(mime="image/svg+xml").wikipedia_photo("Elma Saiz") is None


def test_find_prefers_moncloa_page_then_wikipedia():
    f = finder()
    assert f.find(["https://www.ine.es/x", PAGE], "Elma Saiz").credit.startswith("Pool Moncloa / Borja")
    assert f.find(["https://www.ine.es/x"], "Elma Saiz").archive
    assert f.find(["https://www.ine.es/x"], "") is None


def test_download_stores_full_and_thumbnail_webp(tmp_path):
    f = finder()
    photo = moncloa_photo(MONCLOA_HTML, PAGE)
    assert f.download(photo, tmp_path, "2026/12")
    full = Image.open(tmp_path / photo.file)
    thumb = Image.open(tmp_path / photo.thumb)
    assert full.format == "WEBP" and full.size == (1200, 750) and (photo.width, photo.height) == (1200, 750)
    assert thumb.size == (600, 375)


def test_failed_download_is_not_fatal(tmp_path):
    f = PhotoFinder("test", client=httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(500))))
    photo = Photo(image_url="https://www.lamoncloa.gob.es/x.jpg", page_url=PAGE, caption="", credit="Pool Moncloa",
                  license="", license_url="")
    assert not f.download(photo, tmp_path, "2026/12")
    assert f.find([PAGE], "Elma Saiz") is None


def test_render_card(tmp_path):
    path = tmp_path / "c.png"
    render_card("Un titular muy largo " * 12, "Economía", ("Notic", "ia", "s"), "15 de diciembre de 2026", path)
    image = Image.open(path)
    assert image.size == (1200, 630) and image.format == "PNG"


def test_brand_parts():
    from ainews.build import brand_parts

    assert brand_parts("NoticIAs") == ("Notic", "ia", "s")
    assert brand_parts("Diario") == ("Diario", "", "")
