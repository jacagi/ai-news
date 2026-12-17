from datetime import datetime, timezone
from html.parser import HTMLParser

import pytest

from ainews.build import build_site, http_url, render_markdown
from ainews.store import Article, Source, save_article

from .conftest import BODY


@pytest.mark.parametrize("body", [
    "Texto [clic][1] fin.\n\n[1]: javascript:alert(1)",
    "Texto [clic]\n\n[clic]: https://evil.example",
    "Texto ![x][1]\n\n[1]: https://evil.example/x.png",
    "Texto [a](javascript:alert(1)) ![b](https://evil.example/x.png)",
    "Texto <https://evil.example> y <yo@evil.example>",
    "Texto\n{: onclick=\"alert(1)\" }",
    "<div onclick=alert(1)>x</div>\n\nTexto <b onclick=x>y</b> <script>alert(1)</script>",
])
def test_markdown_makes_no_links_images_html_or_attributes(body):
    tags = Tags()
    tags.feed(render_markdown(body))
    assert tags.found <= {"p", "h2", "h3", "strong", "em", "ul", "ol", "li", "blockquote", "br"}, tags.found
    assert not tags.attributes


class Tags(HTMLParser):
    def __init__(self):
        super().__init__()
        self.found, self.attributes = set(), []

    def handle_starttag(self, tag, attrs):
        self.found.add(tag)
        self.attributes += attrs


def test_markdown_keeps_article_formatting():
    html = render_markdown("## Contexto\n\nEl **Gobierno** aprobó el *decreto*.\n\n- uno\n- dos\n\n> cita\n\n5 &lt; 6")
    assert "<h2>Contexto</h2>" in html and "<strong>Gobierno</strong>" in html and "<em>decreto</em>" in html
    assert "<li>uno</li>" in html and "<blockquote>" in html and "5 &lt; 6" in html


def test_only_web_addresses_become_links():
    assert http_url("https://www.ine.es/x") == "https://www.ine.es/x"
    assert http_url("javascript://www.ine.es/%0aalert(1)") == ""
    assert http_url("data:text/html,x") == "" and http_url(None) == ""


def test_photo_and_source_links_are_web_addresses_only(settings):
    image = {"image_url": "https://www.lamoncloa.gob.es/x.jpg", "page_url": "javascript:alert(1)",
             "caption": "Foto", "credit": "Pool Moncloa", "license": "Libre",
             "license_url": "javascript:alert(2)", "archive": False, "file": "", "thumb": "", "width": 1, "height": 1}
    article = Article(title="La inflación baja al 4% en noviembre", dek="El INE confirma la moderación.", body=BODY,
                      category="economia", date=datetime.now(timezone.utc), slug="la-inflacion-baja",
                      sources=[Source("INE", "Nota", "javascript:alert(3)")], image=image)
    save_article(settings.content_dir, article)
    build_site(settings)
    html = (settings.output_dir / article.url_path.lstrip("/") / "index.html").read_text()
    assert "javascript:" not in html
