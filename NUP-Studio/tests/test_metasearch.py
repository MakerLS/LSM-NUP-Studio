"""Búsqueda de metadatos sin red (respuestas simuladas)."""
from __future__ import annotations

import json

from nupstudio.core import metasearch as M

EU_DOC = {
    "title": "Mario Kart World", "publisher": "Nintendo", "nsuid_txt": ["70010000096809"],
    "dates_released_dts": ["2025-06-05T00:00:00Z"], "system_names_txt": ["Nintendo Switch 2"],
    "image_url_sq_s": "//www.nintendo.com/eu/media/images/sq.jpg",
    "image_url_h2x1_s": "https://www.nintendo.com/eu/media/images/h2x1.jpg",
}


def test_nintendo_by_title_id(monkeypatch):
    calls = []
    monkeypatch.setattr(M, "_final_url", lambda u: "https://www.nintendo.com/es-es/x/70010000096809.html")

    def fake_json(url, headers=None):
        calls.append(url)
        return {"response": {"docs": [EU_DOC]}}
    monkeypatch.setattr(M, "http_json", fake_json)
    res = M.search_all("04007C9022C3A000", "Mario Kart World")
    c = res.candidates[0]
    assert c.exact and c.source == "Nintendo" and c.title == "Mario Kart World"
    assert c.icon_url.startswith("https://") and c.banner_url.endswith("h2x1.jpg")
    assert "nsuid_txt%3A70010000096809" in calls[0]
    assert len(calls) == 1  # encontrado por ID: no hace falta buscar por nombre


def test_falls_back_to_other_sources(monkeypatch, tmp_path):
    monkeypatch.setattr(M, "_final_url", lambda u: "https://www.nintendo.com/es-es/")
    monkeypatch.setattr(M, "http_json", lambda url, headers=None: {"response": {"docs": []}})
    idx = {"0400D1D02399A000": {"name": "Juego X", "publisher": "Estudio",
                                "iconUrl": "https://img/icon.jpg", "bannerUrl": "https://img/b.jpg",
                                "releaseDate": 20260101}}
    (tmp_path / "titledb_ES.es.idx.json").write_text(json.dumps(idx), encoding="utf-8")
    res = M.search_all("0400D1D02399A000", "Juego X", cache_dir=str(tmp_path))
    assert [c.source for c in res.candidates] == ["titledb"]
    assert res.candidates[0].release == "2026-01-01"


def test_others_not_used_when_nintendo_finds(monkeypatch, tmp_path):
    monkeypatch.setattr(M, "_final_url", lambda u: "https://x/70010000000001")
    monkeypatch.setattr(M, "http_json", lambda url, headers=None: {"response": {"docs": [EU_DOC]}})
    (tmp_path / "titledb_ES.es.idx.json").write_text(json.dumps({"0400000000000000": {"name": "Z"}}))
    res = M.search_all("0400000000000000", "x", cache_dir=str(tmp_path))
    assert all(c.source == "Nintendo" for c in res.candidates)
    res = M.search_all("0400000000000000", "x", cache_dir=str(tmp_path), force_others=True)
    assert {c.source for c in res.candidates} == {"Nintendo", "titledb"}


def test_network_errors_become_notes(monkeypatch):
    def boom(*a, **k):
        raise OSError("sin conexión")
    monkeypatch.setattr(M, "_final_url", boom)
    monkeypatch.setattr(M, "http_json", boom)
    res = M.search_all("0400000000000000", "x")
    assert res.candidates == [] and any("sin conexión" in n for n in res.notes)
