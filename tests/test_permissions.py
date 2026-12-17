import importlib.util
import json

from ainews.config import load_settings

from .conftest import ROOT


def tool():
    spec = importlib.util.spec_from_file_location("desk_permissions", ROOT / "tools" / "desk_permissions.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_settings_match_the_approved_sources():
    expected = tool().render(load_settings(ROOT).research.domains)
    assert (ROOT / ".claude" / "settings.json").read_text(encoding="utf-8") == expected, \
        "run: python tools/desk_permissions.py"


def test_fetch_is_limited_to_approved_domains():
    allow = json.loads((ROOT / ".claude" / "settings.json").read_text())["permissions"]["allow"]
    assert "WebFetch" not in allow and "WebFetch(domain:*)" not in allow
    assert "WebFetch(domain:boe.es)" in allow and "WebFetch(domain:*.boe.es)" in allow
    assert not any("elpais" in rule for rule in allow)
