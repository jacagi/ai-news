import importlib.util
import re

import pytest

from .conftest import ROOT

LINK = re.compile(r'(?:href|src)="([^"]+)"')


def tool():
    spec = importlib.util.spec_from_file_location("sample_site", ROOT / "tools" / "sample_site.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_sample_site_is_built_apart_and_its_links_work(tmp_path):
    real_content = sorted((ROOT / "content").rglob("*"))
    index = tool().build(tmp_path / "sample", count=9)
    site = index.parent
    assert len(list((tmp_path / "sample" / "content" / "articles").rglob("*.md"))) == 9
    assert sorted((ROOT / "content").rglob("*")) == real_content  # nothing written to the real content
    html = index.read_text()
    assert list(site.glob("images/*/*/*.webp")) and 'src="images/' in html  # placeholder photos, the lead has one
    pages = list(site.rglob("*.html"))
    assert len(pages) > 9
    for page in pages:  # every link to the site's own files is relative and points at a file
        for target in LINK.findall(page.read_text()):
            if target.startswith(("http://", "https://", "data:", "mailto:", "#")):
                continue
            assert not target.startswith("/"), (page, target)
            assert (page.parent / target.split("#")[0]).resolve().is_file(), (page, target)
    # Running again replaces the sample it made.
    tool().build(tmp_path / "sample", count=3)
    assert len(list((tmp_path / "sample" / "content" / "articles").rglob("*.md"))) == 3


def test_sample_site_never_deletes_other_folders(tmp_path):
    other = tmp_path / "other"
    other.mkdir()
    (other / "keep.txt").write_text("mine")
    with pytest.raises(SystemExit):
        tool().build(other, count=1)
    assert (other / "keep.txt").read_text() == "mine"
    with pytest.raises(SystemExit):
        tool().build(ROOT / "content" / "sample", count=1)
    assert not (ROOT / "content" / "sample").exists()
