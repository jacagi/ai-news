"""Renders the static site from the stored articles."""

from __future__ import annotations

import hashlib
import logging
import re
import shutil
from datetime import datetime, timezone
from email.utils import format_datetime
from urllib.parse import quote, urlparse
from zoneinfo import ZoneInfo

import markdown
from jinja2 import Environment, FileSystemLoader, select_autoescape

from .cards import render_card
from .config import Settings
from .store import Article, load_all
from .textutil import truncate

log = logging.getLogger(__name__)

PAGE_SIZE = 30
INDEX_SIZE = 40
MONTHS = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
          "septiembre", "octubre", "noviembre", "diciembre"]
WEEKDAYS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]


# Markdown features that could put a link, an image, raw HTML or attributes into the page. Article
# bodies come from a model that read web pages (or from a desk pull request), so they are switched
# off here, whatever the body contains: [text][ref] links, ![x][ref] images, <autolinks>, raw HTML.
_UNSAFE_INLINE = ("reference", "link", "image_link", "image_reference", "short_reference",
                  "short_image_ref", "autolink", "automail", "html")


def render_markdown(text: str) -> str:
    """Article body to HTML: paragraphs, headings, lists, quotes and emphasis only."""
    md = markdown.Markdown(extensions=["sane_lists", "smarty"], output_format="html")
    for name in _UNSAFE_INLINE:
        md.inlinePatterns.deregister(name, strict=False)
    md.preprocessors.deregister("html_block", strict=False)
    return md.convert(text)


def http_url(url: object) -> str:
    """`url` if it is a web address, else nothing: keeps javascript: and other schemes out of links."""
    text = str(url or "")
    return text if urlparse(text).scheme in ("http", "https") else ""


def excerpt(article: Article, limit: int = 420) -> str:
    """First paragraph of the body as plain text, for the front-page lead."""
    for para in article.body.split("\n\n"):
        para = para.strip()
        if para and not para.startswith("#"):
            text = para.replace("**", "").replace("&lt;", "<")
            return truncate(text, limit)
    return ""


def brand_parts(title: str) -> tuple[str, str, str]:
    """Split the site name for the logo: 'NoticIAs' -> ('Notic', 'ia', 's'), the middle part shown in red."""
    before, sep, after = title.partition("IA")
    return (before, sep.lower(), after) if sep else (title, "", "")


def words(text: str) -> int:
    return len(text.split())


class SiteBuilder:
    def __init__(self, settings: Settings):
        self.s = settings
        self.tz = ZoneInfo(settings.timezone)
        self.env = Environment(
            loader=FileSystemLoader(settings.root / "templates"),
            autoescape=select_autoescape(["html", "xml"]),
            trim_blocks=True,
            lstrip_blocks=True,
        )
        self.env.filters["date_es"] = self.date_es
        self.env.filters["time_es"] = lambda d: d.astimezone(self.tz).strftime("%H:%M")
        self.env.filters["markdown"] = render_markdown
        self.env.filters["http_url"] = http_url
        self.env.filters["excerpt"] = excerpt
        self.env.filters["rfc822"] = lambda d: format_datetime(d.astimezone(timezone.utc))
        self.env.filters["reading_time"] = lambda a: max(1, round(words(a.body) / 200))
        self.env.globals.update(site=settings, url=self.url, abs_url=self.abs_url, category_name=self.category_name,
                                card_path=self.card_path, illustration=self.illustration,
                                brand=brand_parts(settings.title), mailto=self.mailto,
                                goatcounter=self.goatcounter_code())
        # Section illustrations (tools/illustrations.py), shown when an article has no photo.
        folder = settings.root / "static" / "illustrations"
        self.illustrations: dict[str, list[str]] = {}
        for svg in sorted(folder.glob("*.svg")) if folder.exists() else []:
            section = svg.stem.rsplit("-", 1)[0]
            self.illustrations.setdefault(section, []).append(f"/static/illustrations/{svg.name}")

    # -- helpers exposed to templates -------------------------------------------------
    def url(self, path: str) -> str:
        return f"{self.s.base_path}{path}"

    def abs_url(self, path: str) -> str:
        return f"{self.s.base_url}{path}"

    @staticmethod
    def card_path(article: Article) -> str:
        """Site path of the article's headline card (its preview image when shared)."""
        return f"/cards/{article.date:%Y/%m/%d}/{article.slug}.png"

    def illustration(self, article: Article) -> str | None:
        """Site path of a section illustration for an article without a photo; stable per article."""
        options = self.illustrations.get(article.category)
        if not options:
            return None
        return options[int(hashlib.sha1(article.slug.encode()).hexdigest(), 16) % len(options)]

    def mailto(self, subject: str = "", body: str = "") -> str:
        """A link that opens an email to the site's contact address, or "" when there is none."""
        email = self.s.publisher.email
        if not email:
            return ""
        query = "&".join(f"{k}={quote(v)}" for k, v in (("subject", subject), ("body", body)) if v)
        return f"mailto:{email}" + (f"?{query}" if query else "")

    def goatcounter_code(self) -> str:
        code = self.s.analytics.goatcounter.lower()
        if code and not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,62}", code):
            log.warning("analytics.goatcounter in config/site.yaml should be the site code, like "
                        "'noticias' for noticias.goatcounter.com; got %r, so analytics stay off", code)
            return ""
        return code

    def category_name(self, slug: str) -> str:
        cat = self.s.category(slug)
        return cat.name if cat else slug

    def date_es(self, d: datetime, weekday: bool = False) -> str:
        local = d.astimezone(self.tz)
        text = f"{local.day} de {MONTHS[local.month - 1]} de {local.year}"
        return f"{WEEKDAYS[local.weekday()]}, {text}" if weekday else text

    # -- output -------------------------------------------------------------------------
    def write(self, rel: str, template: str, **ctx) -> None:
        path = self.s.output_dir / rel.lstrip("/")
        if rel.endswith("/"):
            path = path / "index.html"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(self.env.get_template(template).render(**ctx), encoding="utf-8")

    def paginate(self, base: str, template: str, articles: list[Article], **ctx) -> None:
        pages = [articles[i : i + PAGE_SIZE] for i in range(0, len(articles), PAGE_SIZE)] or [[]]
        for n, chunk in enumerate(pages, start=1):
            path = base if n == 1 else f"{base}pagina/{n}/"
            prev_url = None if n == 1 else (base if n == 2 else f"{base}pagina/{n - 1}/")
            next_url = f"{base}pagina/{n + 1}/" if n < len(pages) else None
            self.write(path, template, articles=chunk, page=n, prev_url=prev_url, next_url=next_url, **ctx)

    def build(self, full: bool = False) -> int:
        """Render the site. Before launch (`launched: false`), only the holding page, unless `full`."""
        out = self.s.output_dir
        if out.exists():
            shutil.rmtree(out)
        out.mkdir(parents=True)
        if not (self.s.launched or full):
            return self.build_holding()
        shutil.copytree(self.s.root / "static", out / "static")
        if self.s.images_dir.exists():
            shutil.copytree(self.s.images_dir, out / "images")

        articles = load_all(self.s.content_dir)
        now = datetime.now(timezone.utc)
        by_cat = {c.slug: [a for a in articles if a.category == c.slug] for c in self.s.categories}

        self.write("/", "index.html", articles=articles[:INDEX_SIZE], by_cat=by_cat, now=now, active=None)
        for cat in self.s.categories:
            self.paginate(f"/seccion/{cat.slug}/", "list.html", by_cat[cat.slug],
                          heading=cat.name, active=cat.slug, now=now)
        self.paginate("/ultimas/", "list.html", articles, heading="Últimas noticias", active="ultimas", now=now)

        for article in articles:
            related = [a for a in by_cat.get(article.category, []) if a is not article][:4]
            self.write(article.url_path, "article.html", article=article, related=related, now=now,
                       active=article.category)
            render_card(article.title, self.category_name(article.category), brand_parts(self.s.title),
                        self.date_es(article.date), out / self.card_path(article).lstrip("/"))
            for alias in article.aliases:
                self.write(alias, "redirect.html", target=article.url_path)

        self.write("/acerca/", "about.html", now=now, active="acerca")
        corrections = sorted(((c, a) for a in articles for c in a.corrections), key=lambda pair: pair[0].date,
                             reverse=True)
        self.write("/aviso-legal/", "legal.html", now=now, active=None, corrections=corrections)
        if self.s.launched and not self.s.publisher.email:
            log.warning("No publisher email in config/site.yaml: the legal page can't tell readers where to send "
                        "corrections or rectifications (docs/OPERATIONS.md#corrections)")
        self.write("/404.html", "404.html", now=now, active=None)
        self.write("/feed.xml", "feed.xml", articles=articles[:50], now=now)
        self.write("/sitemap.xml", "sitemap.xml", articles=articles, now=now)
        (out / "robots.txt").write_text(f"User-agent: *\nAllow: /\nSitemap: {self.abs_url('/sitemap.xml')}\n", encoding="utf-8")
        (out / ".nojekyll").write_text("", encoding="utf-8")
        log.info("Built %d articles into %s", len(articles), out)
        return len(articles)


    def build_holding(self) -> int:
        """The site before launch: one "Próximamente" page, also served for every other address,
        which asks search engines not to index it. Returns 0 (no articles online)."""
        out = self.s.output_dir
        (out / "static").mkdir()
        shutil.copy(self.s.root / "static" / "style.css", out / "static" / "style.css")
        now = datetime.now(timezone.utc)
        self.write("/", "holding.html", now=now)
        self.write("/404.html", "holding.html", now=now)
        # Crawlers may fetch the page, so that they see its noindex; there is nothing else to find.
        (out / "robots.txt").write_text("User-agent: *\nAllow: /\n", encoding="utf-8")
        (out / ".nojekyll").write_text("", encoding="utf-8")
        log.info("Not launched (launched: false in config/site.yaml): built the holding page only")
        return 0


def build_site(settings: Settings, full: bool = False) -> int:
    return SiteBuilder(settings).build(full=full)
