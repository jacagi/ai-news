from datetime import datetime, timezone
from pathlib import Path

from ainews.config import Feed
from ainews.feeds import canonical_link, item_id, parse_feed
from ainews.pipeline import balance, pick_sources

from .conftest import make_item

FIXTURE = Path(__file__).parent / "fixtures" / "sample.rss"


def test_parse_feed_normalises_entries():
    feed = Feed(name="Prueba", url="https://example.es/rss", category="economia")
    items = parse_feed(feed, FIXTURE.read_bytes())
    assert len(items) == 1  # the undated entry is dropped
    item = items[0]
    assert item.title == "El Gobierno aprueba la subida de las pensiones"
    assert item.summary == "Las pensiones subirán un 3,5% en 2027."
    assert item.published == datetime(2026, 12, 15, 8, 0, tzinfo=timezone.utc)
    assert item.source == "Prueba" and item.category_hint == "economia"


def test_canonical_link_drops_tracking():
    assert canonical_link("https://Example.es/a.html?utm=1#x") == "https://example.es/a.html"
    assert item_id("https://example.es/a.html?utm=1") == item_id("https://example.es/a.html")


def test_balance_round_robins_sources():
    items = [make_item(i, "A") for i in range(5)] + [make_item(10 + i, "B") for i in range(2)]
    picked = balance(items, 4)
    assert [i.source for i in picked] == ["A", "B", "A", "B"]


def test_pick_sources_prefers_distinct_outlets():
    items = [make_item(1, "A"), make_item(2, "A"), make_item(3, "B")]
    assert [i.id for i in pick_sources(items, 2)] == ["id1", "id3"]
