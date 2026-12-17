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


def _story(settings, **kw):
    from ainews.store import Correction
    corrections = [Correction(**c) for c in kw.pop("corrections", [])]
    article = Article(title=kw.pop("title", "El Gobierno aprueba la subida del salario mínimo"),
                      dek="La medida afecta a 2,5 millones de trabajadores.", body=BODY, category="economia",
                      date=datetime(2026, 12, 15, 9, 30, tzinfo=timezone.utc), slug=kw.pop("slug", "salario-minimo"),
                      model="claude-opus-5-5", sources=[Source("La Moncloa", "Referencia", "https://www.lamoncloa.gob.es/x")],
                      corrections=corrections, **kw)
    save_article(settings.content_dir, article)
    return article


def _page(settings, path):
    return (settings.output_dir / path.lstrip("/") / "index.html").read_text()


def test_ai_label_comes_before_the_text(settings):
    article = _story(settings)
    build_site(settings)
    html = _page(settings, article.url_path)
    label = html.index("Noticia redactada por inteligencia artificial")
    assert html.index("<h1>") < label < html.index('class="story-body"')
    assert "sin revisión humana previa" in html and "revisada por una persona" not in html
    assert "(Redactada por IA)" in (settings.output_dir / "feed.xml").read_text()


def test_reviewed_article_says_so(settings):
    article = _story(settings, reviewed=True)
    build_site(settings)
    html = _page(settings, article.url_path)
    assert "Noticia redactada por inteligencia artificial y revisada por una persona" in html
    assert "una persona lo revisó antes de publicarlo" in html and "sin revisión humana previa" not in html


def test_corrections_are_shown_on_the_article_and_listed(settings):
    article = _story(settings, corrections=[
        {"date": datetime(2026, 12, 16, 8, 0, tzinfo=timezone.utc), "text": "La cifra procede del Ministerio de Trabajo."},
        {"date": datetime(2026, 12, 17, 8, 0, tzinfo=timezone.utc), "kind": "rectificacion",
         "author": "Confederación Ejemplo", "text": "Primer párrafo <b>remitido</b>.\n\nSegundo párrafo."}])
    build_site(settings)
    html = _page(settings, article.url_path)
    box = html[html.index('id="correcciones"'):html.index('class="story-body"')]
    assert "La cifra procede del Ministerio de Trabajo." in box and "16 de diciembre de 2026" in box
    assert "Confederación Ejemplo nos remite la siguiente rectificación" in box
    assert "<p>Primer párrafo &lt;b&gt;remitido&lt;/b&gt;.</p><p>Segundo párrafo.</p>" in box  # verbatim, escaped
    assert ">Rectificada</a>" in html
    assert 'property="article:modified_time" content="2026-12-17T08:00:00+00:00"' in html
    legal = _page(settings, "/aviso-legal/")
    log = legal[legal.index('id="registro"'):]
    assert log.index("17 de diciembre de 2026</time> · Rectificación en") \
        < log.index("16 de diciembre de 2026</time> · Corrección en")  # newest first
    assert f'href="/ai-news{article.url_path}#correcciones"' in log
    assert "<lastmod>2026-12-17</lastmod>" in (settings.output_dir / "sitemap.xml").read_text()


def test_legal_page_without_contact(settings, caplog):
    article = _story(settings)
    build_site(settings)
    legal = _page(settings, "/aviso-legal/")
    assert "Derecho de rectificación" in legal and "siete días naturales" in legal
    assert "mailto:" not in legal and "mailto:" not in _page(settings, article.url_path)
    assert "Todavía no hay correcciones" in legal and "GoatCounter" not in legal
    assert "No publisher email" in caplog.text
    assert 'href="/ai-news/aviso-legal/"' in _page(settings, "/")  # footer link on every page


def test_contact_and_analytics_when_configured(settings):
    settings.publisher.name, settings.publisher.email = "Nombre Apellido", "correcciones@example.org"
    settings.analytics.goatcounter = "noticias"
    article = _story(settings, title="El paro baja en 20.000 personas & sube la afiliación")
    build_site(settings)
    legal = _page(settings, "/aviso-legal/")
    assert "Responsable: Nombre Apellido" in legal and 'href="mailto:correcciones@example.org"' in legal
    assert "GoatCounter" in legal and "Agencia Española de Protección de Datos" in legal
    html = _page(settings, article.url_path)
    assert ('href="mailto:correcciones@example.org?subject=Error%20en%3A%20El%20paro%20baja%20en%2020.000%20'
            'personas%20%26%20sube%20la%20afiliaci%C3%B3n&amp;body=https%3A//example.github.io/ai-news'
            f'{article.url_path}"') in html
    script = '<script data-goatcounter="https://noticias.goatcounter.com/count" async src="https://gc.zgo.at/count.js">'
    assert script in html and script in legal


def test_bad_analytics_code_is_left_out(settings, caplog):
    settings.analytics.goatcounter = 'x" onload="alert(1)'
    build_site(settings)
    assert "goatcounter" not in (settings.output_dir / "index.html").read_text()
    assert "analytics stay off" in caplog.text


def test_before_launch_only_the_holding_page_is_online(settings, caplog):
    settings.launched = False
    article = _story(settings)
    assert build_site(settings) == 0
    out = settings.output_dir
    for page in ("index.html", "404.html"):
        html = (out / page).read_text()
        assert "Próximamente" in html and '<meta name="robots" content="noindex, nofollow">' in html
        assert 'href="/ai-news/static/style.css"' in html and "<a " not in html  # nothing to follow
    assert sorted(p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file()) == [
        ".nojekyll", "404.html", "index.html", "robots.txt", "static/style.css"]
    assert "Sitemap" not in (out / "robots.txt").read_text()
    assert "No publisher email" not in caplog.text  # only a launched site needs the contact
    # The whole site can still be built to look at locally.
    assert build_site(settings, full=True) == 1
    assert (out / article.url_path.lstrip("/") / "index.html").exists() and (out / "aviso-legal").exists()


def test_launched_setting_must_be_true_or_false(site_root):
    import re

    from ainews.config import load_settings
    path = site_root / "config" / "site.yaml"
    text, found = re.subn(r"\nlaunched: \w+\n", "\n", path.read_text())
    assert found == 1
    path.write_text(text)
    assert load_settings(site_root).launched is True  # no setting: a normal, launched site
    for value, launched in (("false", False), ("true", True)):
        path.write_text(text + f"\nlaunched: {value}\n")
        assert load_settings(site_root).launched is launched
    path.write_text(text + '\nlaunched: "false"\n')
    with pytest.raises(ValueError, match="true or false"):
        load_settings(site_root)
