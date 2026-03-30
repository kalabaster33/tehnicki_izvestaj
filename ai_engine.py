"""
ai_engine.py — Gemini extraction pipeline for Tower (Radimpex) PDF reports.

Strategy:
  1. Use default v1beta endpoint (required for Files API + fileData field).
  2. Dynamically discover which models are available for THIS API key via list_models.
  3. Prefer flash models (faster/cheaper); fall back to pro if needed.
"""

import json
import os
import tempfile

_PROMPT = """You are a structural engineering document parser specializing in Macedonian/Balkan \
building reports produced by Radimpex Tower software and structural drawings. Analyze the attached \
PDF and extract data. Return ONLY a valid JSON object — no markdown fences, no explanation.

Required output (use null for any field you cannot find):
{
  "investor":            "Full investor/client name as written in the document",
  "location":            "Full location: КП (cadastral parcel) and КО (cadastral municipality)",
  "object_type":         "Building type as written (e.g. Станбена куќа, Челична хала, Производствен објект)",
  "beton":               "Structural concrete class — preserve ПБАБ notation exactly (МБ20/МБ25/МБ30/МБ35/МБ40). Do NOT convert to Eurocode.",
  "armatura":            "Reinforcement type as written (e.g. RA 400/500-2, GA 240/360, B500B)",
  "period_x":            "<float — fundamental translational period in X direction, seconds>",
  "period_y":            "<float — fundamental translational period in Y direction, seconds>",
  "max_displacement_x":  "<float — max displacement in X direction (Sx seismic case) in mm>",
  "max_displacement_y":  "<float — max displacement in Y direction (Sy seismic case) in mm>",
  "soil_pressure":       "<float — allowable soil bearing pressure σd in kN/m²>",
  "columns":             "Largest RC column cross-sections across ALL floors, comma-separated (e.g. 40/50, 50/60). Null for pure steel structures.",
  "beams":               "Largest RC beam cross-sections across ALL floors, comma-separated (e.g. 40/50, 40/70). Null for pure steel structures.",
  "steel_columns_profile": "Steel column profile designation (e.g. HEA 200, HEB 260, IPE 300). Extract from element lists or cross-section schedules.",
  "steel_main_beams":      "Main steel beam/rafter profiles (e.g. IPE 400, HEA 300, or 'Решетка 60x60x4'). Include truss chord profiles if present.",
  "steel_purlins":         "Purlin profile (e.g. C160, Z200, HOP 160, IPE 120). Look for 'рожници', 'purlins', or secondary roof members.",
  "steel_span_y":          "<float — clear span of main frames/beams in Y direction in meters>",
  "steel_modules_x":       "Module description in X direction (e.g. '5x6.00m', '4 модули по 7.50m'). Null if not found."
}

PERIODS — table 'Периоди на осцилирање':
  SKIP torsional modes (Rz > Rx AND Rz > Ry).
  period_x = T of first mode where Rx is dominant.
  period_y = T of first mode where Ry is dominant.

DISPLACEMENTS — table 'Поместувања':
  Values in mm. Scan ALL floor levels. Take absolute maximum from Sx / Sy seismic cases.
  If values appear to be in meters (<0.1), multiply by 1000.

MATERIALS: Keep ПБАБ notation (МБ30, not C25/30).
RC CROSS-SECTIONS: Scan all floors; return all unique dimensions comma-separated.
SOIL PRESSURE: σd in kN/m².
STEEL PROFILES: Look for designations HEA, HEB, HEM, IPE, UNP, UPE, RHS (правоаголна цевка),
  SHS (квадратна цевка), CHS (кружна цевка), L (агол), HOP, Z-профил, C-профил.
  These appear in element schedules, cross-section lists, or notes sections.
"""


# Fallback candidates when list_models is unavailable
_FALLBACK_MODELS = [
    "gemini-2.5-flash-preview-04-17",
    "gemini-2.5-pro-preview-03-25",
    "gemini-2.0-flash-lite-001",
    "gemini-2.0-flash-001",
    "gemini-1.5-flash-002",
    "gemini-1.5-flash-001",
    "gemini-1.5-pro-002",
    "gemini-1.5-pro-001",
]


def list_available_models(api_key: str) -> tuple[list[str], str | None]:
    """
    Return (model_names, error_message).
    model_names: all Gemini models available for this key (flash first).
    error_message: None on success, error string on failure.
    Falls back to _FALLBACK_MODELS on failure.
    """
    try:
        from google import genai
    except ImportError:
        return _FALLBACK_MODELS, "google-genai не е инсталиран."

    client = genai.Client(api_key=api_key)
    flash, pro, other = [], [], []
    try:
        for m in client.models.list():
            # Accept any attribute form for the model name
            raw_name = getattr(m, "name", "") or ""
            name = raw_name.removeprefix("models/")
            if not name or "gemini" not in name.lower():
                continue
            # Check supported methods if available; if attribute missing, include anyway
            methods = getattr(m, "supported_generation_methods", None)
            if methods is not None and "generateContent" not in methods:
                continue
            if "flash" in name.lower():
                flash.append(name)
            elif "pro" in name.lower():
                pro.append(name)
            else:
                other.append(name)
        found = flash + pro + other
        if found:
            return found, None
        # list_models succeeded but returned no Gemini models — use fallbacks
        return _FALLBACK_MODELS, "list_models не врати Gemini модели — користи fallback листа."
    except Exception as exc:
        return _FALLBACK_MODELS, f"list_models грешка: {exc}"


def _build_prompt(hint_lamella: str | None) -> str:
    """
    Build the extraction prompt, optionally scoped to a specific lamella.

    If hint_lamella is given (e.g. 'Ламела Б'), the prompt instructs Gemini
    to prefer data from the section of the document labelled with that name,
    rather than mixing values from multiple lamellas.
    """
    scope_note = ""
    if hint_lamella:
        scope_note = (
            f"\n\nSCOPE: This PDF belongs to structural unit '{hint_lamella}'. "
            f"If the document contains data for multiple lamellas/sections, "
            f"extract values ONLY from the section labelled '{hint_lamella}' "
            f"(or the closest match). Ignore data from other sections."
        )
    return _PROMPT + scope_note


def extract_from_pdf(
    pdf_bytes: bytes,
    api_key: str,
    hint_lamella: str | None = None,
) -> dict:
    """
    Send PDF bytes to Gemini and return extracted data dict.

    Args:
        pdf_bytes:      Raw PDF content.
        api_key:        Gemini API key.
        hint_lamella:   Optional lamella name (e.g. 'Ламела А') — scopes
                        extraction to that section when the PDF covers multiple units.

    Raises:
        ImportError:  if google-genai is not installed
        RuntimeError: if no suitable model is available for this API key
        ValueError:   if the model response cannot be parsed as JSON
    """
    try:
        from google import genai
    except ImportError:
        raise ImportError(
            "Пакетот 'google-genai' не е инсталиран.\n"
            "Стартувај: pip install google-genai"
        )

    client = genai.Client(api_key=api_key)  # v1beta default — required for Files API

    # Discover which models are available (falls back to hardcoded list on error)
    available, _list_err = list_available_models(api_key)
    if not available:
        raise RuntimeError(
            "Нема достапни модели за овој API клуч.\n"
            "Провери дали клучот е валиден и дали има пристап до Gemini API."
        )

    tmp_path = None
    uploaded = None
    try:
        with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
            tmp.write(pdf_bytes)
            tmp_path = tmp.name

        uploaded = client.files.upload(file=tmp_path)

        prompt = _build_prompt(hint_lamella)
        last_err = None
        response = None
        used_model = None
        for model_name in available:
            try:
                response = client.models.generate_content(
                    model=model_name,
                    contents=[uploaded, prompt],
                )
                used_model = model_name
                break
            except Exception as e:
                last_err = e
                err = str(e)
                if any(x in err for x in ("404", "NOT_FOUND", "not found",
                                           "no longer available", "INVALID_ARGUMENT")):
                    continue
                raise

        if response is None:
            raise last_err or RuntimeError("Ниту еден модел не успеа.")

        raw = response.text.strip()

    finally:
        if tmp_path and os.path.exists(tmp_path):
            os.unlink(tmp_path)
        if uploaded:
            try:
                client.files.delete(name=uploaded.name)
            except Exception:
                pass

    if raw.startswith("```"):
        lines = raw.split("\n")
        end = len(lines) - 1 if lines[-1].startswith("```") else len(lines)
        raw = "\n".join(lines[1:end])

    try:
        result = json.loads(raw)
        result["_model_used"] = used_model  # meta — shown in UI
        return result
    except json.JSONDecodeError as exc:
        raise ValueError(
            f"Gemini врати невалиден JSON.\n"
            f"Модел: {used_model}\n"
            f"Одговор (прво 500 знаци):\n{raw[:500]}"
        ) from exc
