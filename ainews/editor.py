"""The editor: groups candidate headlines into stories and picks what to publish."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime
from zoneinfo import ZoneInfo

from .config import Settings
from .feeds import Item
from .llm import LLM
from .textutil import truncate

log = logging.getLogger(__name__)

SYSTEM = """Eres el editor jefe de AI News España, un diario digital que cubre la actualidad de España.
Cada pocas horas recibes la lista de titulares publicados por distintos medios españoles y decides qué historias merece la pena contar.

Tu trabajo:
1. Agrupa los titulares que tratan del MISMO hecho noticioso (aunque estén redactados de forma distinta o vengan de medios diferentes).
2. Elige las historias más relevantes para un lector en España: política, economía, sociedad, sucesos de interés general, internacional con impacto en España, cultura, ciencia, tecnología y deportes. Prioriza hechos confirmados con consecuencias reales y las historias que cubren varios medios.
3. Descarta: artículos de opinión, columnas y tribunas, contenido patrocinado, ofertas y chollos, horóscopos, loterías y sorteos, recetas, guías de compras, previsiones rutinarias (precio de la luz del día, tiempo), directos sin un hecho concreto, y piezas sin interés informativo.
4. No repitas historias ya publicadas (te doy sus titulares) salvo que haya un desarrollo nuevo y significativo; en ese caso descríbelo en "angle".
5. Busca variedad de secciones cuando la relevancia sea similar.

Para cada historia elegida, devuelve los identificadores de TODOS los titulares que la cubren (preferiblemente de medios distintos), la sección y un breve enfoque.
Ordena las historias de mayor a menor importancia."""


@dataclass
class Story:
    angle: str
    category: str
    items: list[Item]
    reason: str


def _schema(categories: list[str]) -> dict:
    return {
        "type": "object",
        "properties": {
            "stories": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "angle": {"type": "string", "description": "Qué ha pasado y qué enfoque debe tener el artículo, en una o dos frases."},
                        "category": {"type": "string", "enum": categories},
                        "item_ids": {"type": "array", "items": {"type": "string"}},
                        "reason": {"type": "string", "description": "Por qué es relevante, en una frase."},
                    },
                    "required": ["angle", "category", "item_ids", "reason"],
                    "additionalProperties": False,
                },
            }
        },
        "required": ["stories"],
        "additionalProperties": False,
    }


def format_candidates(items: list[Item], tz: ZoneInfo) -> str:
    lines = []
    for item in items:
        when = item.published.astimezone(tz).strftime("%d/%m %H:%M")
        summary = truncate(item.summary, 160)
        lines.append(f"[{item.id}] {item.source} · {item.category_hint} · {when} — {item.title}" + (f" | {summary}" if summary else ""))
    return "\n".join(lines)


def select_stories(llm: LLM, settings: Settings, candidates: list[Item], recent_titles: list[str], limit: int) -> list[Story]:
    if not candidates or limit <= 0:
        return []
    tz = ZoneInfo(settings.timezone)
    now = datetime.now(tz)
    published = "\n".join(f"- {t}" for t in recent_titles) or "(ninguna)"
    user = (
        f"Fecha y hora actual en Madrid: {now:%Y-%m-%d %H:%M}.\n\n"
        f"Historias ya publicadas en los últimos días:\n{published}\n\n"
        f"Titulares candidatos ({len(candidates)}):\n{format_candidates(candidates, tz)}\n\n"
        f"Elige como máximo {limit} historias. Si no hay suficientes historias de calidad, devuelve menos."
    )
    result = llm.json_call(SYSTEM, user, _schema([c.slug for c in settings.categories]))
    if not result:
        return []

    by_id = {i.id: i for i in candidates}
    stories: list[Story] = []
    claimed: set[str] = set()
    for raw in result.get("stories", []):
        items = [by_id[i] for i in raw["item_ids"] if i in by_id and i not in claimed]
        if not items:
            log.warning("Editor returned a story with no known items: %s", raw.get("angle"))
            continue
        claimed.update(i.id for i in items)
        stories.append(Story(angle=raw["angle"], category=raw["category"], items=items, reason=raw["reason"]))
        if len(stories) >= limit:
            break
    return stories
