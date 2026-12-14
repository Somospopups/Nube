"""Motor de análisis de dictados.

Dos caminos:
  1. Local (por defecto): análisis extractivo con reglas en español/inglés.
     No necesita internet ni claves; funciona siempre.
  2. LLM (opcional): si hay una clave OpenAI-compatible configurada
     (campo ``llm`` de la petición o variable OPENAI_API_KEY), se pide
     al modelo un JSON estructurado. Si falla, se vuelve al local.
"""
from __future__ import annotations

import json
import os
import re
from collections import Counter
from typing import Any

import requests

# ---------------------------------------------------------------------------
# Léxico
# ---------------------------------------------------------------------------

STOPWORDS_ES = set(
    """a de al algo algunas algunos ante antes como con contra cual cuando de del
    desde donde durante e el ella ellas ellos en entre era erais eran eras eres es
    esa esas ese eso esos esta estan este esto estos fue fueron ha han hasta hay la
    las le les lo los mas más me mi mis mucho muy no nos nosotros o os otra otro
    para pero poco por porque que quien quienes quietos que sí si sin sobre son su
    sus también tan tanto te tiene tienen todo todos tu tus un una uno unos y ya
    tengo tienes puedo podemos puedes debes hago voy vas vamos hacer necesito quiero
    hola buenas buenos hey claro""".split()
)

STOPWORDS_EN = set(
    """the a an and or to of for on in with without from that this these those it its
    is are was were be been being we you they i he she me my our your their as at by
    if so then than there here about into over after before up out off again""".split()
)

GENERIC = set(
    """hoy mañana tarde noche tiempo cosa cosas vez veces parte punto lado forma hecho
    hecho hablar decir quiero necesitas necesito necesitamos podemos puedes puedo
    hacer haz hagas vamos voy siempre nunca también luego después ahora mismo
    importante hola urgente decide decide decided next decidimos acordamos quedo quedó necesita
    buenas hey claro need needs should would could will can just also like get got
    make made know think want going gonna okay well right sure thing things really
    maybe please thanks i'll we'll let's so""".split()
)

FILLER_STANDALONE = re.compile(
    r"(?<![\wáéíóúüñ])(eh|pues|o sea|ok|okay|sabes|vale)(?![\wáéíóúüñ])[,.\s]*",
    re.IGNORECASE,
)

WORD_RE = re.compile(r"[a-záéíóúüñ0-9]+(?:[-'][a-záéíóúüñ]+)*", re.IGNORECASE)

# ---------------------------------------------------------------------------
# Utilidades
# ---------------------------------------------------------------------------


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip().lower()


def _tokens(text: str) -> list[str]:
    return [t.lower() for t in WORD_RE.findall(text or "")]


def _sentences(text: str) -> list[str]:
    out: list[str] = []
    for block in re.split(r"\n+", text or ""):
        block = block.strip()
        if not block:
            continue
        for part in re.split(r"(?<=[.!?])\s+", block):
            part = part.strip()
            if part:
                out.append(part)
    return out


def _clean_lead(sentence: str) -> str:
    s = re.sub(
        r"^(bueno|buena|pues|ok|okay|hola|buenas|buenos|hey|claro|so|este|esta|o sea|a ver|entonces|así que)\b[,.\s:—-]*",
        "",
        sentence.strip(),
        flags=re.IGNORECASE,
    )
    return s.strip()


def _detect_language(text: str) -> str:
    toks = _tokens(text)
    es = sum(1 for t in toks if t in STOPWORDS_ES)
    en = sum(1 for t in toks if t in STOPWORDS_EN)
    if es + en == 0:
        return "es" if re.search(r"[áéíóúñü]", text) else "en"
    return "es" if es >= en else "en"


def _as_list(value: Any, limit: int = 12) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        parts = re.split(r"\n|;", value)
        value = [p for p in parts if p.strip()]
    if not isinstance(value, list):
        return []
    out: list[str] = []
    for item in value:
        if isinstance(item, dict):
            item = item.get("text") or item.get("tarea") or item.get("title") or ""
        s = re.sub(r"\s+", " ", str(item)).strip(" -•\t")
        if s and s.lower() not in {x.lower() for x in out}:
            out.append(s)
        if len(out) >= limit:
            break
    return out


# ---------------------------------------------------------------------------
# Análisis local (reglas)
# ---------------------------------------------------------------------------


def _keyword_counts(tokens: list[str], stopwords: set[str]) -> Counter:
    c: Counter = Counter()
    for t in tokens:
        if (
            len(t) >= 4
            and t not in stopwords
            and t not in GENERIC
            and not t.isdigit()
        ):
            c[t] += 1
    return c


def _title(sentences: list[str], keywords: list[str], text: str) -> str:
    first = _clean_lead(sentences[0]) if sentences else _clean_lead(text)
    first = re.sub(
        r"^(tengo que|tenemos que|hay que|debo|debemos|voy a|vamos a|no olvidar que|quiero|queremos|pienso|piensamos|necesito|necesitamos)\s+",
        "",
        first,
        flags=re.IGNORECASE,
    )
    first = re.sub(r"\s+", " ", first).strip(" ,;:-—")
    if first:
        first = first[0].upper() + first[1:]
    if 12 <= len(first) <= 88 and not first.lower().endswith("…"):
        return first.rstrip(" ,;:-—.")
    if len(first) > 88:
        cut = first[:72].rsplit(" ", 1)[0]
        return (cut or first[:60]).rstrip(" ,;:-—") + "…"
    if len(first) < 12 and keywords:
        return " · ".join(keywords[:3]).capitalize()
    if len(first) < 12 and len(sentences) > 1:
        joined = _clean_lead(" ".join(sentences[:2]))
        return joined[:88].rstrip(" ,;:-—")
    return first[:60].rstrip(" ,;:-—") or "Nota sin título"


def _summary(sentences: list[str], counts: Counter) -> str:
    total_words = sum(len(_tokens(s)) for s in sentences)
    if len(sentences) == 1 and len(sentences[0]) > 180:
        chunks = [c.strip() for c in re.split(r",\s+", sentences[0]) if c.strip()]
        if len(chunks) > 1:
            sentences = chunks
    if len(sentences) <= 2 and total_words <= 40:
        out = " ".join(_clean_lead(s) for s in sentences).strip()
        if out:
            out = out[0].upper() + out[1:]
        return out
    scored: list[tuple[float, int, str]] = []
    for i, s in enumerate(sentences):
        toks = [t for t in _tokens(s) if len(t) >= 4]
        if not toks:
            continue
        score = sum(counts.get(t, 0) for t in set(toks))
        score += 2.0 if i == 0 else 0.0
        score += min(len(toks), 14) * 0.12
        if len(toks) < 5:
            score -= 1.5
        scored.append((score, i, s))
    scored.sort(reverse=True)
    chosen: list[tuple[float, int, str]] = []
    seen_sents: set[str] = set()
    for item in scored:
        key = _norm(item[2])[:80]
        if key in seen_sents:
            continue
        seen_sents.add(key)
        chosen.append(item)
        if len(chosen) == 2:
            break
    picks = sorted(chosen, key=lambda x: x[1])
    cleaned_picks = [_clean_lead(s) for _, _, s in picks]
    out = " ".join(part for part in cleaned_picks if part).strip()
    if out:
        out = out[0].upper() + out[1:]
    if len(out) > 260:
        out = out[:257].rsplit(" ", 1)[0].rstrip(" ,;:-") + "…"
    return out


def _candidate_actions(sentences: list[str]) -> list[str]:
    patterns = [
        re.compile(
            r"\b(tengo que|tenemos que|tienes que|hay que|debo|debemos|me toca|me corresponde|es necesario|es imprescindible|necesito|necesitamos)\b",
            re.IGNORECASE,
        ),
        re.compile(r"\b(se encarga|se ocupa|encargarse|se responsabiliza)\b", re.IGNORECASE),
        re.compile(
            r"\b(no olvidar|no te olvides|acordate|acordarse|recordar|apuntar|ponte de)\b",
            re.IGNORECASE,
        ),
        re.compile(
            r"\b(voy a|vamos a|pienso|piensamos|quiero|queremos|tengo pensado|planeo|planeamos)\b",
            re.IGNORECASE,
        ),
        re.compile(r"\b(pendiente|por hacer|to do)\b", re.IGNORECASE),
        re.compile(r"\b(i need to|we need to|i have to|we have to|don't forget|remember to)\b", re.IGNORECASE),
        re.compile(r"\b(i'll|we'll|let's|i am going to|we are going to)\b", re.IGNORECASE),
        re.compile(
            r"\b(avisar|avisa|enviar|env[ií]a|revisar|revisa|preparar|prepara|confirmar|confirma|"
            r"adjuntar|adjunta|subir|sube|compartir|comparte|agendar|agenda|contactar|contacta|"
            r"informar|informa|comprobar|comprueba|pedir|pide|imprimir|imprime|archivar|archiva|"
            r"anotar|anota|cambiar|cambia|crear|crea|borrar|borra|eliminar|elimina|cancelar|cancela|"
            r"mandar|manda|preguntar|pregunta|decir|decir|incluir|incluye|añadir|añade|quitar|quita)\b\s+"
            r"(?:a|al|el|la|los|las|de|que)?\s*[\wáéíóúüñ]",
            re.IGNORECASE,
        ),
    ]
    out: list[str] = []
    seen: set[str] = set()
    for s in sentences:
        raw = s.strip()
        if not raw or len(raw) > 260:
            continue
        bullet = bool(re.match(r"^(?:[-*•·]|\d+[.)])\s+", raw))
        if bullet:
            raw = re.sub(r"^(?:[-*•·]|\d+[.)])\s+", "", raw)
        if not bullet and not any(p.search(raw) for p in patterns):
            continue
        raw = re.sub(r"^(hola|buenas|hey|ok|okay|pues)[,\s]+", "", raw, flags=re.IGNORECASE)
        raw = re.sub(r"^(tengo que|tenemos que|hay que|debo|debemos|voy a|vamos a|necesito|necesitamos)\s+", "", raw, flags=re.IGNORECASE)
        raw = re.sub(r"^(so|but|and|y|luego|además|después|ahora|entonces)[,:\s]+", "", raw, flags=re.IGNORECASE)
        raw = re.sub(r"\s+", " ", raw).strip()
        if raw:
            raw = raw[0].upper() + raw[1:]
        key = raw.lower().strip(" .!?")
        if len(key) < 4 or key in seen:
            continue
        seen.add(key)
        out.append(raw.rstrip(" .;,"))
        if len(out) >= 12:
            break
    return out


def _action_items(sentences: list[str]) -> list[str]:
    return _candidate_actions(sentences)


_COMMAND_VERBS = (
    "cambiar", "modificar", "actualizar", "ajustar", "subir", "bajar", "enviar", "mandar",
    "revisar", "preparar", "confirmar", "agendar", "cancelar", "crear", "borrar", "eliminar",
    "anotar", "avisar", "llamar", "pagar", "agregar", "quitar", "fijar", "poner", "responder",
    "contactar", "compartir", "adjuntar", "imprimir", "archivar", "preguntar", "decir",
    "incluir", "añadir",
    "change", "update", "send", "review", "prepare", "confirm", "schedule", "cancel",
    "create", "delete", "call", "pay", "share", "attach", "print", "note", "add",
)

_VERB_FORMS = {
    "cambia": "cambiar", "cambie": "cambiar", "envia": "enviar", "envía": "enviar",
    "manda": "mandar", "mande": "mandar", "pregunta": "preguntar", "decime": "decir",
    "incluye": "incluir", "añade": "añadir", "quita": "quitar",
    "revisa": "revisar", "prepara": "preparar", "confirma": "confirmar", "anota": "anotar",
    "avisa": "avisar", "paga": "pagar", "sube": "subir", "baja": "bajar", "fija": "fijar",
    "pone": "poner", "responde": "responder", "contacta": "contactar", "comparte": "compartir",
    "adjunta": "adjuntar", "imprime": "imprimir", "archiva": "archivar", "agenda": "agendar",
    "cancela": "cancelar", "crea": "crear", "borra": "borrar", "elimina": "eliminar",
    "apunta": "apuntar", "send": "send", "review": "review", "prepare": "prepare",
    "confirm": "confirm", "schedule": "schedule", "change": "change", "update": "update",
}


def _detect_verb_form(text: str) -> str:
    low = text.lower()
    best: tuple[int, str] | None = None
    for form in list(_VERB_FORMS) + list(_COMMAND_VERBS):
        match = re.search(rf"\b{form}\b", low)
        if match and (best is None or match.start() < best[0]):
            best = (match.start(), form)
    return best[1] if best else ""


def _detect_verb(text: str) -> str:
    form = _detect_verb_form(text)
    return _VERB_FORMS.get(form, form)


def _detect_value(text: str) -> str:
    match = re.search(
        r"(?:\$|us\$|USD)?\s?\d[\d.,]*(?:\s?(?:de\s)?(?:mil|miles|pesos))?|a las \d{1,2}(?::\d{2})?",
        text,
        re.IGNORECASE,
    )
    if not match:
        return ""
    value = match.group(0).strip().rstrip(".,;")
    return value


def _detect_recipient(text: str) -> str:
    match = re.search(
        r"\b(?:a|para|con)\s+([A-ZÁÉÍÓÚÑ][a-záéíóúñáéíóúüñ'-]{1,})",
        text,
    )
    if match and match.group(1).lower() not in {
        "el", "la", "los", "las", "un", "una", "unos", "unas", "que", "este",
        "esta", "estos", "estas", "mi", "tu", "su", "nuestro", "nuestra",
    }:
        return match.group(1)
    match = re.search(r"\b(?:whatsapp|mail|correo|email)\s+(?:a|para)\s+([^\s,.;]+)", text, re.IGNORECASE)
    if match:
        return match.group(1)
    return ""


def _detect_object(text: str, verb_form: str) -> str:
    if not verb_form:
        return ""
    match = re.search(rf"\b{re.escape(verb_form)}\b", text, re.IGNORECASE)
    if not match:
        return ""
    words = text[match.end():].strip().split()
    articles = {"el", "la", "los", "las", "un", "una", "unos", "unas", "del", "de"}
    if words and words[0].lower().strip(",.;:") in {"a", "al", "para"} and len(words) > 1:
        if words[1].lower().strip(",.;:") in articles:
            words = words[2:]
    while words and words[0].lower().strip(",.;:") in articles:
        words.pop(0)
    stop = {"a", "para", "con", "y", "que", "al", "de", "del", "sin", "sobre"}
    obj: list[str] = []
    for word in words:
        if word.lower().strip(",.;:") in stop:
            break
        obj.append(word)
        if len(obj) >= 3:
            break
    return " ".join(obj)


def _commands(sentences: list[str]) -> list[dict[str, str]]:
    commands: list[dict[str, str]] = []
    for raw in _candidate_actions(sentences):
        verb = _detect_verb(raw)
        form = _detect_verb_form(raw)
        commands.append({
            "text": raw,
            "verb": verb,
            "object": _detect_object(raw, form),
            "value": _detect_value(raw),
            "recipient": _detect_recipient(raw),
        })
    return commands


def _decisions(sentences: list[str]) -> list[str]:
    pattern = re.compile(
        r"\b(decidimos|decidí|decidieron|acordamos|acordaron|quedó|quedamos|saldremos|saliremos|elegimos|vamos con|optar|agreed|decided|settled on)\b",
        re.IGNORECASE,
    )
    out: list[str] = []
    for s in sentences:
        raw = re.sub(r"^(?:[-*•·]|\d+[.)])\s+", "", s.strip())
        if pattern.search(raw) and len(raw) <= 260:
            out.append(raw)
        if len(out) >= 8:
            break
    return out


_WEEKDAYS = r"(?:lunes|martes|miércoles|jueves|viernes|sábado|domingo)"
_MONTHS = r"(?:enero|febrero|marzo|abril|mayo|junio|julio|agosto|septiembre|octubre|noviembre|diciembre)"
_DEADLINE_RE = re.compile(
    rf"\b(?:hoy|ahora|mañana|pasado mañana|esta tarde|esta noche|pronto|esta semana|"
    rf"{_WEEKDAYS}|(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)|today|tomorrow|"
    rf"el\s+\d{{1,2}}(?:\s+de\s+{_MONTHS})?|"
    rf"para el\s+(?:{_WEEKDAYS}|\d{{1,2}}(?:\s+de\s+{_MONTHS})?)|"
    rf"a\s+(?:las\s+)?\d{{1,2}}(?:\s*[:h]\s*\d{{2}})?)\b",
    re.IGNORECASE,
)


def _deadlines(sentences: list[str]) -> list[str]:
    found: list[str] = []
    seen: set[str] = set()
    for s in sentences:
        for m in _DEADLINE_RE.finditer(s):
            phrase = m.group(0).strip().lower()
            if phrase not in seen:
                seen.add(phrase)
                found.append(phrase)
        if len(found) >= 6:
            break
    return found


def _priority(sentences: list[str]) -> str:
    high = re.compile(
        r"\b(urgente|urgentemente|ahora mismo|hoy mismo|ahorita|cr[ií]tico|vence|deadline|asap|lo antes posible|imprescindible|para hoy)\b",
        re.IGNORECASE,
    )
    low = re.compile(
        r"\b(alg[uú]n d[ií]a|alguna vez|cuando pueda|m[aá]s tarde|sin prisa|opcional|quiz[aá]s|tal vez|someday)\b",
        re.IGNORECASE,
    )
    text = " ".join(sentences)
    if high.search(text):
        return "alta"
    if low.search(text):
        return "baja"
    return "media"


def _clean_text(text: str) -> str:
    t = FILLER_STANDALONE.sub("", text)
    t = re.sub(r"\b(que)\s+\1\b", r"\1", t, flags=re.IGNORECASE)
    t = re.sub(r"\s+([,.;:!?])", r"\1", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t


def _local_analysis(text: str) -> dict[str, Any]:
    sentences = _sentences(text)
    tokens = _tokens(text)
    lang = _detect_language(text)
    stopwords = STOPWORDS_ES if lang == "es" else STOPWORDS_EN
    counts = _keyword_counts(tokens, stopwords)
    keywords = [w for w, _ in counts.most_common(8)]
    clean = _clean_text(text)
    clean_sentences = _sentences(clean)
    return {
        "title": _title(clean_sentences or sentences, keywords, clean),
        "summary": _summary(clean_sentences or sentences, counts),
        "action_items": _action_items(clean_sentences or sentences),
        "commands": _commands(clean_sentences or sentences),
        "decisions": _decisions(clean_sentences or sentences),
        "topics": keywords[:5],
        "priority": _priority(clean_sentences or sentences),
        "deadlines": _deadlines(clean_sentences or sentences),
        "cleaned_text": clean,
        "detected_language": lang,
        "stats": {
            "words": len(tokens),
            "sentences": len(sentences),
            "minutes": round(len(tokens) / 150, 1),
        },
    }


# ---------------------------------------------------------------------------
# Camino con LLM (OpenAI-compatible)
# ---------------------------------------------------------------------------

SYSTEM_PROMPT = """Eres un asistente ejecutivo que organiza dictados. Escucha el texto que te
entregan (puede ser informal, con muletillas o frases incompletas) y devuelve SOLO un
objeto JSON válido con esta forma exacta:

{
  "title": "título breve y descriptivo, máximo 90 caracteres",
  "summary": "resumen fiel en 2 a 4 frases, máximo 300 caracteres",
  "action_items": ["tareas concretas, una por línea", "..."],
  "decisions": ["acuerdos o decisiones tomadas", "..."],
  "topics": ["3 a 6 temas clave, palabras cortas"],
  "priority": "alta" | "media" | "baja",
  "deadlines": ["fechas o plazos mencionados"],
  "cleaned_text": "el mismo texto limpio de muletillas, sin cambiar el significado"
}

Reglas:
- No inventes información que no esté en el dictado.
- Si no hay tareas, decisiones o plazos, usa listas vacías.
- No repitas el resumen literalmente: sintetiza.
- Responde en el idioma del dictado; los temas en español si es posible.
- prioridad "alta" solo si hay urgencia explícita o fecha muy próxima.
- cleaned_text conserva nombres, números y fechas."""


def _extract_json(content: str) -> dict | None:
    if not content:
        return None
    text = content.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    try:
        parsed = json.loads(text)
        return parsed if isinstance(parsed, dict) else None
    except Exception:
        pass
    match = re.search(r"\{[\s\S]*\}", text)
    if match:
        try:
            parsed = json.loads(match.group(0))
            return parsed if isinstance(parsed, dict) else None
        except Exception:
            return None
    return None


def _llm_analysis(text: str, llm: dict[str, Any]) -> dict[str, Any]:
    base = (
        (llm.get("base_url") or os.environ.get("OPENAI_BASE_URL") or "https://api.openai.com/v1")
    ).rstrip("/")
    key = llm.get("api_key") or os.environ.get("OPENAI_API_KEY")
    model = llm.get("model") or os.environ.get("OPENAI_MODEL") or "gpt-4o-mini"
    if not key:
        raise RuntimeError("Falta la API key")
    url = base + "/chat/completions"
    headers = {"Content-Type": "application/json", "Authorization": f"Bearer {key}"}
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": text[:6000]},
        ],
        "temperature": 0.2,
        "max_tokens": 900,
    }
    content = None
    try:
        r = requests.post(
            url,
            headers=headers,
            json={**payload, "response_format": {"type": "json_object"}},
            timeout=30,
        )
        if r.ok:
            content = r.json()["choices"][0]["message"].get("content")
    except Exception:
        content = None
    if not content:
        r = requests.post(url, headers=headers, json=payload, timeout=30)
        r.raise_for_status()
        content = r.json()["choices"][0]["message"].get("content")
    raw = _extract_json(content)
    if not raw:
        raise RuntimeError("El modelo no devolvió JSON válido")
    return raw


def _normalize_commands(raw_commands: Any, action_items: list[str]) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    if isinstance(raw_commands, list):
        for item in raw_commands:
            if isinstance(item, dict):
                text = str(item.get("text") or item.get("tarea") or item.get("action") or "").strip()
                if text:
                    out.append({
                        "text": text,
                        "verb": str(item.get("verb") or "").strip().lower(),
                        "object": str(item.get("object") or "").strip(),
                        "value": str(item.get("value") or "").strip(),
                        "recipient": str(item.get("recipient") or "").strip(),
                    })
            elif isinstance(item, str) and item.strip():
                out.append({"text": item.strip(), "verb": "", "object": "", "value": "", "recipient": ""})
            if len(out) >= 15:
                break
    if not out:
        out = [{"text": item, "verb": "", "object": "", "value": "", "recipient": ""} for item in action_items]
    return out


def _normalize_llm(raw: dict, local: dict, model: str) -> dict[str, Any]:
    action_items = _as_list(raw.get("action_items"), 15)
    return {
        "title": str(raw.get("title") or local["title"]).strip()[:120],
        "summary": str(raw.get("summary") or local["summary"]).strip()[:600],
        "action_items": action_items,
        "commands": _normalize_commands(raw.get("commands"), action_items),
        "decisions": _as_list(raw.get("decisions"), 10),
        "topics": _as_list(raw.get("topics"), 8),
        "priority": raw.get("priority") if raw.get("priority") in ("alta", "media", "baja") else local["priority"],
        "deadlines": _as_list(raw.get("deadlines"), 8),
        "cleaned_text": str(raw.get("cleaned_text") or local["cleaned_text"]).strip()[:8000],
        "detected_language": local["detected_language"],
        "stats": local["stats"],
        "model": model,
    }


def analyze(text: str, engine: str = "auto", llm: dict[str, Any] | None = None) -> dict[str, Any]:
    """Analiza un dictado. Devuelve un dict con title/summary/action_items/..."""
    text = (text or "").strip()
    if not text:
        raise ValueError("El texto está vacío")
    if not re.search(r"[0-9A-Za-zÁÉÍÓÚÜÑáéíóúüñ]", text):
        raise ValueError("El texto no contiene contenido legible")
    local = _local_analysis(text)
    llm = llm or {}
    use_llm = engine in ("auto", "llm") and bool(
        llm.get("api_key") or os.environ.get("OPENAI_API_KEY")
    )
    if use_llm:
        try:
            model = llm.get("model") or os.environ.get("OPENAI_MODEL") or "gpt-4o-mini"
            raw = _llm_analysis(text, llm)
            result = _normalize_llm(raw, local, model)
            result["engine"] = "llm"
            result["model"] = model
            return result
        except Exception as exc:  # noqa: BLE001 - nunca debe tumbar el dictado
            local["llm_error"] = "No se pudo usar el modelo de IA; se aplicó el análisis local."
            local["engine"] = "local"
            return local
    local["engine"] = "local"
    return local
