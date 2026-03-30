import os
import io
import json
import math
import re as _re
import streamlit as st
import streamlit.components.v1 as _stcv1
from docxtpl import DocxTemplate
from datetime import datetime

from template_builder import create_template, TEMPLATE_PATH
import db
from html_template import render_html
import ai_engine

# ── Load-analysis app integration ────────────────────────────────────────
# Use importlib to load by path with a unique name, avoiding collision with
# this script's own "app" name in sys.modules.
import importlib.util as _ilu, sys as _sys
_LA_PATH = r"c:\Users\igor\Desktop\APPS\01_analiza_tovari\app.py"
_LA_NAME = "_statera_load_analysis"
if _LA_NAME not in _sys.modules:
    # Signal before module code runs so the entry-point guard fires
    if "sv_main_app" not in st.session_state:
        st.session_state["sv_main_app"] = True
    _la_spec = _ilu.spec_from_file_location(_LA_NAME, _LA_PATH)
    _load_analysis_mod = _ilu.module_from_spec(_la_spec)
    # Make its helper imports (translations, etc.) resolvable
    _sys.path.insert(0, r"c:\Users\igor\Desktop\APPS\01_analiza_tovari")
    _sys.modules[_LA_NAME] = _load_analysis_mod
    _la_spec.loader.exec_module(_load_analysis_mod)
else:
    _load_analysis_mod = _sys.modules[_LA_NAME]

# ── Declared component for HTML report with click-to-edit ────────────────
_CLICK_COMP_DIR = os.path.join(os.path.dirname(__file__), "_click_comp")
os.makedirs(_CLICK_COMP_DIR, exist_ok=True)
_CLICK_COMP_HTML = """<!DOCTYPE html>
<html lang="mk">
<head><meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
</head>
<body style="margin:0;padding:0;background:#fff;overflow-y:auto">
<div id="root"></div>
<script>
function _sv(v){
  window.parent.postMessage(
    {isStreamlitMessage:true,type:"streamlit:setComponentValue",value:v,dataType:"json"},
    "*"
  );
}
function _attachClicks(){
  document.querySelectorAll("[data-ek]").forEach(function(el){
    el.style.cursor="pointer";
    el.addEventListener("click",function(){_sv(this.getAttribute("data-ek"));},true);
  });
}
window.addEventListener("message",function(e){
  if(!e.data||e.data.type!=="streamlit:render")return;
  var h=(e.data.args||{}).html||"";
  if(!h)return;
  var parser=new DOMParser();
  var doc=parser.parseFromString(h,"text/html");
  doc.querySelectorAll("style").forEach(function(s){
    var ns=document.createElement("style");
    ns.textContent=s.textContent;
    document.head.appendChild(ns);
  });
  document.getElementById("root").innerHTML=doc.body.innerHTML;
  _attachClicks();
  window.parent.postMessage(
    {isStreamlitMessage:true,type:"streamlit:setFrameHeight",height:document.getElementById("root").scrollHeight+40},
    "*"
  );
});
window.parent.postMessage({isStreamlitMessage:true,type:"streamlit:componentReady",apiVersion:1},"*");
</script>
</body>
</html>"""
_click_comp_path = os.path.join(_CLICK_COMP_DIR, "index.html")
with open(_click_comp_path, "w", encoding="utf-8") as _cf:
    _cf.write(_CLICK_COMP_HTML)
_html_click = _stcv1.declare_component("sv_html_click", path=_CLICK_COMP_DIR)

st.set_page_config(
    page_title="Технички извештај — Генератор",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ── Startup init ──────────────────────────────────────────────────────
if not os.path.exists(TEMPLATE_PATH):
    create_template(TEMPLATE_PATH)

db.init_db()

# ═══════════════════════════════════════════════════════════════════════
#  CONSTANTS
# ═══════════════════════════════════════════════════════════════════════

NAPOMENA_TEXT = (
    "При ископ на темелна јама да се запазат сите мерки на безбедност и да се изврши "
    "геомеханичко испитување на теренот. Во случај на несогласување на фактичката "
    "состојба со проектните претпоставки, потребно е да се извести проектантот за "
    "дополнителни мерки и упатства."
)

NORMS = {
    "ПБАБ 87": {
        "beton":       ["МБ20", "МБ25", "МБ30", "МБ35", "МБ40"],
        "beton_pod":   ["МБ10", "МБ15", "МБ20", "МБ25"],
        "armatura":    ["RA 400/500-2", "GA 240/360", "RA 400/500-2 и GA 240/360"],
        "beton_def":   "МБ30",
        "beton_p_def": "МБ20",
        "arm_def":     "RA 400/500-2",
        "ref":         "ПБАБ 87",
        "prot_unit":   "cm",
        "prot_defs":   ("2.0", "2.5", "5.0"),
        "lean_def":    "МБ15",
    },
    "Еврокод (EN)": {
        "beton":       ["C16/20", "C20/25", "C25/30", "C30/37", "C35/45"],
        "beton_pod":   ["C12/15", "C16/20", "C20/25"],
        "armatura":    ["B500B", "B400B", "B500C"],
        "beton_def":   "C25/30",
        "beton_p_def": "C16/20",
        "arm_def":     "B500B",
        "ref":         "EN 1992-1-1 (Еврокод 2)",
        "prot_unit":   "mm",
        "prot_defs":   ("20", "25", "50"),
        "lean_def":    "C12/15",
    },
}

KS_AUTO        = {"VII степен": 0.025, "VIII степен": 0.050, "IX степен": 0.100}
SEIZMA_OPTIONS = ["VII степен", "VIII степен", "IX степен"]
INTENSITY_MAP  = {"VII степен": "VII",  "VIII степен": "VIII", "IX степен": "IX"}

# ── EC8 / MKC EN 1998-1 — Macedonian National Annex ─────────────────────────
# Design ground acceleration ag [g] by city group
EC8_ZONES_MK: dict[str, float] = {
    "Скопје / Валандово / Берово":  0.25,
    "Битола / Охрид / Дебар":       0.20,
    "Струмица / Гевгелија":         0.18,
    "Велес / Куманово / Штип":      0.15,
    "Прилеп / Кратово":             0.10,
}
# Ground type parameters — EC8 Table 3.1
EC8_GROUND: dict[str, dict] = {
    "A — Цврста карпа/бетон":      {"S": 1.00, "TB": 0.15, "TC": 0.40, "TD": 2.0},
    "B — Суви песок/чакал":        {"S": 1.20, "TB": 0.15, "TC": 0.50, "TD": 2.0},
    "C — Длабоки седименти":       {"S": 1.15, "TB": 0.20, "TC": 0.60, "TD": 2.0},
    "D — Слаба/мека глина":        {"S": 1.35, "TB": 0.20, "TC": 0.80, "TD": 2.0},
    "E — Тенок алувијален слој":   {"S": 1.40, "TB": 0.15, "TC": 0.50, "TD": 2.0},
}
# Importance class — γI factor (EC8 Table 4.3)
EC8_IMPORTANCE: dict[str, float] = {
    "I — Помалку важни (складишта)":         0.8,
    "II — Обични (станбени, деловни)":       1.0,
    "III — Важни (училишта, собири)":        1.2,
    "IV — Критични (болници, команди)":      1.4,
}

CATEGORY_OPTIONS = [
    "I категорија",
    "II категорија",
    "III категорија",
    "IV категорија",
]
KO_AUTO = {
    "I категорија":   1.4,   # мошне важни: болници, јавни објекти
    "II категорија":  1.2,   # важни: училишта, поголеми станбени
    "III категорија": 1.0,   # вообичаени: станбени и деловни
    "IV категорија":  0.8,   # помалку важни: складишта, агро
}
TEMELENJE_OPTIONS = [
    "Темелна плоча", "Самци", "Темелни греди",
    "Самци со темелни греди", "Темелна плоча со греди",
]
SOFTWARE_OPTIONS = [
    "Radimpex Tower 8", "Radimpex Tower 9", "ETABS",
    "SAP2000", "Рачна пресметка", "Друго",
]

CONSTRUCTION_MODE_OPTIONS = [
    "АБ Скелетен систем",
    "Челична хала/склад",
    "Мешовита конструкција",
]
STEEL_BEAM_TYPE_OPTIONS = ["Полноѕидни (IPE/HEA)", "Решеткасти (цевни профили)"]
FIRE_PROTECTION_OPTIONS = ["Не е потребна", "R30", "R60", "R90"]
STEEL_GRADE_HALL_OPTIONS = ["S235", "S355", "S235JR", "S355J2"]

# ── Load Position Library — embedded materials (EN 1991-1-1 Annex A) ─────────
_LIB_MAT: dict[str, dict] = {
    "reinforced_concrete":  {"name": "Армиран бетон",          "γ": 25.0, "cat": "Бетон",     "ref": "EN 1991-1-1 Tab A.1"},
    "normal_concrete":      {"name": "Обичен бетон",           "γ": 24.0, "cat": "Бетон",     "ref": "EN 1991-1-1 Tab A.1"},
    "lightweight_concrete": {"name": "Лесен бетон LC",         "γ": 18.0, "cat": "Бетон",     "ref": "EN 1991-1-1 Tab A.1"},
    "cement_screed":        {"name": "Цементен кошулец",       "γ": 22.0, "cat": "Финиш",     "ref": "EN 1991-1-1 Tab A.1"},
    "cement_mortar":        {"name": "Цементен малтер",        "γ": 21.0, "cat": "Финиш",     "ref": "EN 1991-1-1 Tab A.1"},
    "lime_mortar":          {"name": "Варо-цементен малтер",   "γ": 19.0, "cat": "Финиш",     "ref": "EN 1991-1-1 Tab A.1"},
    "gypsum_plaster":       {"name": "Гипсена малтерисаница",  "γ": 13.0, "cat": "Финиш",     "ref": "EN 1991-1-1 Tab A.1"},
    "ceramic_tiles":        {"name": "Керамички плочки",       "γ": 20.0, "cat": "Финиш",     "ref": "EN 1991-1-1 Tab A.1"},
    "parquet":              {"name": "Паркет",                  "γ":  8.0, "cat": "Финиш",     "ref": "EN 1991-1-1 Tab A.1"},
    "gypsum_board":         {"name": "Гипскартонска плоча",    "γ":  9.0, "cat": "Финиш",     "ref": "EN 1991-1-1 Tab A.1"},
    "mineral_wool":         {"name": "Минерална волна",        "γ":  1.5, "cat": "Изолација", "ref": "EN 1991-1-1 Tab A.1"},
    "eps":                  {"name": "Стиропор (EPS)",         "γ":  0.3, "cat": "Изолација", "ref": "EN 1991-1-1 Tab A.1"},
    "xps":                  {"name": "XPS екструдиран",        "γ": 0.35, "cat": "Изолација", "ref": "EN 1991-1-1 Tab A.1"},
    "clay_brick_solid":     {"name": "Глинена тула (полна)",   "γ": 20.0, "cat": "Ѕидарија",  "ref": "EN 1991-1-1 Tab A.1"},
    "clay_brick_hollow":    {"name": "Глинена тула (шуплива)", "γ": 12.0, "cat": "Ѕидарија",  "ref": "EN 1991-1-1 Tab A.1"},
    "aac_ytong":            {"name": "Ytong / AAC",            "γ":  6.0, "cat": "Ѕидарија",  "ref": "EN 1991-1-1 Tab A.1"},
    "bitumen_membrane":     {"name": "Битуменска хидроизол.",  "γ": 11.0, "cat": "Кров",      "ref": "EN 1991-1-1 Tab A.1"},
    "clay_tiles":           {"name": "Керамиди (глинени)",     "γ": 20.0, "cat": "Кров",      "ref": "EN 1991-1-1 Tab A.1"},
    "steel_sheet_roof":     {"name": "Челичен лим (кровен)",   "γ": 78.5, "cat": "Кров",      "ref": "EN 1991-1-1 Tab A.1"},
}
_LIB_MAT_KEYS   = list(_LIB_MAT.keys())

_LIB_QK: dict[str, dict] = {
    "A":  {"qk": 2.0, "psi0": 0.7, "label": "A — Станбена / Домашна"},
    "B":  {"qk": 3.0, "psi0": 0.7, "label": "B — Канцелариски простори"},
    "C1": {"qk": 3.0, "psi0": 0.7, "label": "C1 — Собири (маси)"},
    "C2": {"qk": 4.0, "psi0": 0.7, "label": "C2 — Собири (фиксни седишта)"},
    "C3": {"qk": 5.0, "psi0": 0.7, "label": "C3 — Собири (подвижни)"},
    "D1": {"qk": 4.0, "psi0": 0.7, "label": "D1 — Трговија (општо)"},
    "E":  {"qk": 7.5, "psi0": 1.0, "label": "E — Складирање"},
    "H":  {"qk": 0.4, "psi0": 0.0, "label": "H — Кровови (недостапни)"},
    "I":  {"qk": 2.0, "psi0": 0.7, "label": "I — Кровови (достапни)"},
}

_DEFAULT_POS = {
    "pos_id": "ПОЗ-101",
    "name": "Меѓукатна конструкција",
    "category": "A",
    "layers": [
        {"mat_key": "reinforced_concrete", "thickness_cm": 16.0},
        {"mat_key": "cement_screed",       "thickness_cm": 5.0},
        {"mat_key": "ceramic_tiles",       "thickness_cm": 1.5},
    ],
    "extra_beams": 0.0,   # kN/m² — beam self-weight distributed per m² plan area
    "extra_walls": 0.0,   # kN/m² — wall self-weight distributed per m² plan area
}


def _pos_calc(pos: dict) -> tuple[float, list[dict]]:
    """Return (total_gk, layer_detail_list). Pure function, no Streamlit."""
    detail = []
    gk = 0.0
    for lay in pos.get("layers", []):
        mat = _LIB_MAT.get(lay.get("mat_key", ""))
        if not mat:
            continue
        d_m  = float(lay["thickness_cm"]) / 100.0
        gk_i = round(d_m * mat["γ"], 4)
        gk  += gk_i
        detail.append({
            "name":  mat["name"],
            "gamma": mat["γ"],
            "d_cm":  lay["thickness_cm"],
            "gk":    gk_i,
            "ref":   mat["ref"],
        })
    gk += pos.get("extra_beams", 0.0) + pos.get("extra_walls", 0.0)
    return round(gk, 3), detail


def _pos_html_table(pos: dict) -> str:
    """Generate a clean HTML table for one position — export-ready."""
    gk_total, detail = _pos_calc(pos)
    cat   = _LIB_QK.get(pos.get("category", "A"), _LIB_QK["A"])
    qk    = cat["qk"]
    rows  = "".join(
        f"<tr><td>{r['name']}</td><td style='text-align:right'>{r['d_cm']:.1f}</td>"
        f"<td style='text-align:right'>{r['gamma']:.1f}</td>"
        f"<td style='text-align:right'><b>{r['gk']:.3f}</b></td>"
        f"<td style='font-size:0.75em;color:#666'>{r['ref']}</td></tr>"
        for r in detail
    )
    extra = ""
    if pos.get("extra_beams", 0.0):
        extra += (f"<tr><td>Греди (расподелено)</td><td>—</td><td>—</td>"
                  f"<td style='text-align:right'><b>{pos['extra_beams']:.3f}</b></td><td></td></tr>")
    if pos.get("extra_walls", 0.0):
        extra += (f"<tr><td>Ѕидови (расподелено)</td><td>—</td><td>—</td>"
                  f"<td style='text-align:right'><b>{pos['extra_walls']:.3f}</b></td><td></td></tr>")
    return f"""<table style='width:100%;border-collapse:collapse;font-family:Roboto Mono,Courier New,monospace;font-size:0.88em'>
  <thead><tr style='background:#e8edf5'>
    <th style='text-align:left;padding:4px 8px'>Слој / Материјал</th>
    <th style='padding:4px 8px'>d [cm]</th>
    <th style='padding:4px 8px'>γ [kN/m³]</th>
    <th style='padding:4px 8px'>g<sub>k</sub> [kN/m²]</th>
    <th style='padding:4px 8px;font-size:0.8em'>Референца</th>
  </tr></thead>
  <tbody>{rows}{extra}</tbody>
  <tfoot>
    <tr style='background:#ebf2ff'><td><b>Σ Постојан товар G<sub>k</sub></b></td>
      <td></td><td></td><td style='text-align:right'><b>{gk_total:.3f}</b></td><td></td></tr>
    <tr><td>Корисен товар Q<sub>k</sub> (кат. {pos.get('category','A')})</td>
      <td></td><td></td><td style='text-align:right'>{qk:.1f}</td><td>EN 1991-1-1 §6</td></tr>
    <tr style='background:#fefce8'><td><b>G<sub>k</sub> + Q<sub>k</sub></b></td>
      <td></td><td></td><td style='text-align:right'><b>{gk_total + qk:.3f}</b></td><td></td></tr>
  </tfoot>
</table>"""

DEFAULT_LAMELLA = {
    "name":            "Ламела 1",
    "floors":          "По+Пр+2",
    "system_type":     "АБ Скелетен систем (столбови, греди и платна)",
    "foundation_type": "Темелни греди и самци",
    "soil_capacity":   "200",
    "foundation_dims": "",
    "columns":         "40/50, 50/40",
    "walls_thickness": "20",
    "platna":          "",
    "beams":           "40/50, 40/70",
    "slabs":           "16cm и 20cm",
}


def _cm(v):
    """Format a float/int as a clean integer string if whole, else as-is."""
    return f"{v:.0f}" if float(v) == int(float(v)) else str(v)


# ═══════════════════════════════════════════════════════════════════════
#  SESSION STATE
# ═══════════════════════════════════════════════════════════════════════

if "lamellas" not in st.session_state:
    st.session_state.lamellas = [DEFAULT_LAMELLA.copy()]

if "load_positions" not in st.session_state:
    import copy as _copy
    st.session_state.load_positions = [_copy.deepcopy(_DEFAULT_POS)]


_LAM_INHERIT_FIELDS = (
    "system_type", "foundation_type", "soil_capacity",
    "columns", "beams", "slabs", "walls_thickness", "platna",
)
"""Fields automatically inherited by a new lamella from its predecessor (Smart Sync)."""


def add_lamella():
    n = len(st.session_state.lamellas) + 1
    if st.session_state.lamellas:
        # Smart Sync: copy structural defaults from the last lamella
        src = st.session_state.lamellas[-1]
        new = {**DEFAULT_LAMELLA, "name": f"Ламела {n}"}
        for field in _LAM_INHERIT_FIELDS:
            new[field] = src.get(field, DEFAULT_LAMELLA.get(field, ""))
        new["foundation_dims"] = ""   # always reset — unique per lamella
    else:
        new = {**DEFAULT_LAMELLA, "name": f"Ламела {n}"}
    st.session_state.lamellas.append(new)


def copy_lamella_settings(target_idx: int, source_idx: int):
    """Copy inherited structural fields from source lamella into target."""
    src = st.session_state.lamellas[source_idx]
    tgt = st.session_state.lamellas[target_idx]
    for field in _LAM_INHERIT_FIELDS:
        tgt[field] = src.get(field, "")
    # Sync widget-level session_state keys so the form reflects the copy immediately
    for field, key_tmpl in [
        ("system_type",     "lst"),
        ("foundation_type", "lft"),
        ("soil_capacity",   "lsc"),
        ("columns",         "lcol"),
        ("beams",           "lbm"),
        ("slabs",           "lsl"),
        ("walls_thickness", "lwt"),
        ("platna",          "lpl"),
    ]:
        st.session_state[f"{key_tmpl}_{target_idx}"] = tgt[field]


def remove_lamella(idx):
    if len(st.session_state.lamellas) > 1:
        st.session_state.lamellas.pop(idx)


def _apply_project_state(meta: dict, eng: dict, lamellas: list):
    """Apply loaded project data to session_state.
    Must be called BEFORE any widgets are instantiated (top of script).
    """
    # 1. Purge stale per-lamella widget keys from previous state
    old_count = len(st.session_state.get("lamellas", []))
    for i in range(old_count):
        for pfx in ["ln_", "lf_", "lst_", "lft_", "lsc_", "lfd_",
                    "lcol_", "lbm_", "lsl_", "lwt_", "lpl_", "del_"]:
            st.session_state.pop(f"{pfx}{i}", None)

    # 2. Norm first — controls which beton/armatura options are shown
    st.session_state["norm"] = eng["norm"]

    # 3. Meta (Tab 1)
    st.session_state["objekt"]   = meta["objekt"]
    st.session_state["lokacija"] = meta["lokacija"]
    st.session_state["investor"] = meta["investor"]
    st.session_state["teh_broj"] = meta["teh_broj"]
    st.session_state["faza"]     = meta["faza"]
    st.session_state["datum"]    = meta["datum"]
    st.session_state["d_name"]   = meta["designer_name"]
    st.session_state["d_title"]  = meta["designer_title"]
    st.session_state["d_lic"]    = meta["designer_license"]
    st.session_state["purpose"]  = meta.get("object_purpose", "станбен")

    # 4. Engineering (Tab 3)
    st.session_state["beton"]     = eng["beton"]
    st.session_state["beton_pod"] = eng["beton_podloga"]
    st.session_state["armatura"]  = eng["armatura"]
    st.session_state["sloj"]      = float(eng["sloj_podloga"])
    st.session_state["pp"]        = eng["prot_ploca"]
    st.session_state["pgs"]       = eng["prot_gr_stb"]
    st.session_state["pt"]        = eng["prot_temel"]
    st.session_state["zona"]      = eng["seizmicka_zona"]
    st.session_state["Ks"]        = float(eng["Ks"])
    st.session_state["Ko"]        = float(eng["Ko"])
    st.session_state["Kp"]        = float(eng["Kp"])
    st.session_state["sneg"]      = float(eng["sneg"])
    st.session_state["veter"]     = float(eng["veter"])
    st.session_state["sw"]        = eng["software"]
    st.session_state["pit_prot"]    = bool(eng.get("pit_protection_required", False))
    st.session_state["struct_type"] = eng.get("structure_type", "Објект со повеќе ламели")
    st.session_state["has_basement"]       = bool(eng.get("has_basement", True))
    st.session_state["has_groundwater"]    = bool(eng.get("has_groundwater", False))
    st.session_state["needs_drainage"]     = bool(eng.get("needs_drainage", True))
    st.session_state["concrete_additives"] = bool(eng.get("concrete_additives", False))
    st.session_state["additive_type"]      = eng.get("additive_type", "кристализатори")
    _ews = eng.get("extra_waterproof_systems", "[]")
    st.session_state["extra_gw_systems"]   = (
        json.loads(_ews) if isinstance(_ews, str) else _ews)
    st.session_state["hydro_mat"]          = eng.get("hydro_protection_material", "чепчеста мембрана")
    st.session_state["drain_pipe"]      = eng.get("drainage_pipe_type", "PVC DN 100")
    st.session_state["drain_slope"]     = float(eng.get("drainage_slope", 1.0))
    st.session_state["gravel_frac"]     = eng.get("gravel_fraction", "16-32")
    st.session_state["geotext_w"]       = float(eng.get("geotextile_weight", 150.0))
    st.session_state["backfill_mat"]    = eng.get("backfill_material", "песочно-чакалест материјал")
    st.session_state["layer_thick"]     = float(eng.get("layer_thickness", 30.0))
    st.session_state["ms_backfill"]     = float(eng.get("ms_backfill", 30.0))
    st.session_state["hd"]        = float(eng.get("humus_depth", 40.0))
    st.session_state["bt"]           = float(eng.get("buffer_thickness", 100.0))
    st.session_state["tampon_layers"] = int(eng.get("tampon_layers", 2))
    st.session_state["tampon_comp"]   = eng.get("tampon_compaction", "95%")
    st.session_state["ms"]           = float(eng.get("ms_value", 60.0))
    st.session_state["lcc"]       = eng.get("lean_concrete_class", "МБ15")
    st.session_state["lct"]       = float(eng.get("lean_concrete_thick", 10.0))
    st.session_state["fc"]        = eng.get("foundation_concrete", "МБ30")
    st.session_state["slab_ab"]   = float(eng.get("slab_thickness_ab", 16.0))
    st.session_state["stair_t"]   = float(eng.get("stair_slab_thickness", 15.0))
    st.session_state["cat"]       = eng.get("category_object", "III категорија")
    st.session_state["Kd"]        = float(eng.get("Kd", 1.00))
    st.session_state["seismic_pct"] = float(eng.get("total_seismic_percent", 5.0))
    st.session_state["snow_pct"]  = int(eng.get("snow_participation", 100))
    st.session_state["period_x"]       = float(eng.get("period_x", 0.30))
    st.session_state["period_y"]       = float(eng.get("period_y", 0.30))
    st.session_state["live_load"]      = float(eng.get("live_load", 2.0))
    st.session_state["total_height_h"] = float(eng.get("total_height_h", 8.0))
    st.session_state["max_disp_x"]     = float(eng.get("max_displacement_x", 5.0))
    st.session_state["max_disp_y"]     = float(eng.get("max_displacement_y", 5.0))
    st.session_state["roof_type"]      = eng.get("roof_type", "Кос дрвен кров")
    st.session_state["rafter_dims"]    = eng.get("roof_rafter_dims", "10/12")
    st.session_state["rafter_spacing"] = float(eng.get("rafter_spacing", 90.0))
    st.session_state["roof_post"]      = eng.get("roof_post_dims", "12/12")
    st.session_state["anchor_rebar"]   = eng.get("anchor_rebar", "Ø12")
    st.session_state["anchor_spacing"] = float(eng.get("anchor_spacing", 100.0))
    st.session_state["flat_roof_type"] = eng.get("flat_roof_type", "непрооден")
    st.session_state["roof_therm"]     = eng.get("roof_thermal_insulation", "XPS 10cm")
    st.session_state["roof_hydro"]     = eng.get("roof_hydro_material", "ТПО мембрана")
    st.session_state["steel_profiles"] = eng.get("steel_roof_profiles", "IPE 200")
    st.session_state["steel_purlins"]  = eng.get("steel_purlin_dims", "IPE 120")
    st.session_state["steel_grade"]    = eng.get("steel_grade", "S235")
    st.session_state["steel_conn"]     = eng.get("steel_connection_type", "заварување")
    st.session_state["anti_corr"]      = eng.get("anti_corrosion_fix", "антикорозивна боја")
    st.session_state["roof_clad"]      = eng.get("roof_cladding_material", "термопанели")

    # Steel hall fields
    st.session_state["constr_mode"]    = eng.get("construction_mode", "АБ Скелетен систем")
    st.session_state["sx_count"]       = int(eng.get("steel_modules_x_count", 5))
    st.session_state["sx_spacing"]     = float(eng.get("steel_modules_x_spacing", 6.0))
    st.session_state["sy_span"]        = float(eng.get("steel_span_y", 14.0))
    st.session_state["s_clear_h"]      = float(eng.get("steel_clear_height", 5.0))
    st.session_state["s_ridge_h"]      = float(eng.get("steel_ridge_height", 6.5))
    st.session_state["s_col_prof"]     = eng.get("steel_columns_profile", "HEA 200")
    st.session_state["s_main_beams"]   = eng.get("steel_main_beams", "IPE 360")
    st.session_state["s_beam_type"]    = eng.get("steel_main_beam_type", "Полноѕидни (IPE/HEA)")
    st.session_state["s_purlins"]      = eng.get("steel_purlins", "C160")
    st.session_state["s_brac_v"]       = eng.get("steel_bracing_vert", "CHS 76.1x4")
    st.session_state["s_brac_h"]       = eng.get("steel_bracing_horiz", "CHS 60.3x3.2")
    st.session_state["s_grade"]        = eng.get("steel_conn_grade", "S235")
    st.session_state["s_anch_n"]       = int(eng.get("steel_anchor_count", 4))
    st.session_state["s_anch_d"]       = eng.get("steel_anchor_diam", "M24")
    st.session_state["s_anch_g"]       = eng.get("steel_anchor_grade", "8.8")
    st.session_state["s_bolt_g"]       = eng.get("steel_bolt_grade", "8.8")
    st.session_state["s_base_pl"]      = eng.get("steel_base_plate", "400x400x20")
    st.session_state["s_grout"]        = float(eng.get("steel_grout_thick", 30.0))
    st.session_state["s_fl_thick"]     = float(eng.get("steel_floor_slab_thick", 15.0))
    st.session_state["s_fl_mesh"]      = eng.get("steel_floor_mesh", "Q257")
    st.session_state["s_sandbl"]       = eng.get("steel_sandblasting", "Sa 2.5")
    st.session_state["s_primer"]       = int(eng.get("steel_primer_um", 80))
    st.session_state["s_topcoat"]      = int(eng.get("steel_topcoat_um", 60))
    st.session_state["s_fire_prot"]    = eng.get("steel_fire_prot", "R30")
    st.session_state["s_fire_mat"]     = eng.get("steel_fire_material", "противпожарен интумесцентен премаз")

    # 5. auto_ks checkbox — true only if saved Ks matches the zone's auto value
    st.session_state["auto_ks"] = math.isclose(
        eng["Ks"], KS_AUTO[eng["seizmicka_zona"]], rel_tol=1e-6
    )
    # auto_ko checkbox — true only if saved Ko matches the category's auto value
    saved_cat = eng.get("category_object", "III категорија")
    st.session_state["auto_ko"] = math.isclose(
        eng["Ko"], KO_AUTO.get(saved_cat, 1.0), rel_tol=1e-6
    )

    # 6. Lamellas list (source of truth for Tab 2 loop)
    st.session_state.lamellas = lamellas

    # 7. Per-lamella widget keys
    for i, lam in enumerate(lamellas):
        st.session_state[f"ln_{i}"]   = lam["name"]
        st.session_state[f"lf_{i}"]   = lam["floors"]
        st.session_state[f"lst_{i}"]  = lam.get("system_type", "")
        st.session_state[f"lft_{i}"]  = lam["foundation_type"]
        st.session_state[f"lsc_{i}"]  = lam.get("soil_capacity", "")
        st.session_state[f"lfd_{i}"]  = lam.get("foundation_dims", "")
        st.session_state[f"lcol_{i}"] = lam.get("columns", "")
        st.session_state[f"lbm_{i}"]  = lam.get("beams", "")
        st.session_state[f"lsl_{i}"]  = lam.get("slabs", "")
        st.session_state[f"lwt_{i}"]  = lam.get("walls_thickness", "20")
        st.session_state[f"lpl_{i}"]  = lam.get("platna", "")



def load_project_into_state(project_id: int):
    """Stage a project load. The actual state is applied on the next rerun
    BEFORE any widgets are instantiated, avoiding the Streamlit restriction
    on modifying widget-key state after widget instantiation."""
    meta, eng, lamellas = db.load_project(project_id)
    if not meta:
        return
    st.session_state["_pending_project"] = (meta, eng, lamellas)
    st.rerun()


# ═══════════════════════════════════════════════════════════════════════
#  TEXT BUILDERS  (used for preview AND context)
# ═══════════════════════════════════════════════════════════════════════

def build_texts(eng, lamellas, meta=None, editable=False):
    """Return a flat dict of all section text strings."""
    meta     = meta or {}

    def _ek(val, key):
        """Wrap val in a clickable span when editable=True."""
        if not editable:
            return str(val)
        return f'<span data-ek="{key}">{val}</span>'
    norm     = eng["norm"]
    ref      = NORMS[norm]["ref"]
    beton    = eng["beton"]
    beton_p  = eng["beton_podloga"]
    arm      = eng["armatura"]
    sloj     = eng["sloj_podloga"]
    zona     = eng["seizmicka_zona"]
    Ks, Ko, Kp = eng["Ks"], eng["Ko"], eng["Kp"]
    sneg, veter = eng["sneg"], eng["veter"]
    sw       = eng["software"]

    prot_p   = eng["prot_ploca"]
    prot_gs  = eng["prot_gr_stb"]
    prot_t   = eng["prot_temel"]
    prot_u   = NORMS[norm]["prot_unit"]

    sloj_str = f"{sloj:.0f}" if sloj == int(sloj) else str(sloj)

    lam_count  = len(lamellas)
    lam_plural = "ламела" if lam_count == 1 else "ламели"
    sistemi    = " / ".join(dict.fromkeys(l["foundation_type"] for l in lamellas))

    # From meta
    investor_name = meta.get("investor", "") or "Инвеститорот"
    obj_name      = meta.get("objekt", "")
    loc_name      = meta.get("lokacija", "")
    obj_purpose   = meta.get("object_purpose", "станбен")
    floor_struct  = " / ".join(dict.fromkeys(
        l["floors"] for l in lamellas if l.get("floors"))) or "—"

    humus    = eng.get("humus_depth", 40.0)
    buf_t    = eng.get("buffer_thickness", 100.0)
    tampon_layers_val = int(eng.get("tampon_layers", 2))
    tampon_comp_val   = eng.get("tampon_compaction", "95%")
    ms_val   = eng.get("ms_value", 60.0)
    lean_cls = eng.get("lean_concrete_class", NORMS[norm]["lean_def"])
    lean_t   = eng.get("lean_concrete_thick", 10.0)
    fnd_conc    = eng.get("foundation_concrete", NORMS[norm]["beton_def"])
    slab_t      = eng.get("slab_thickness_ab", 16.0)
    cat_obj     = eng.get("category_object", "III категорија")
    intensity   = INTENSITY_MAP[zona]
    Kd          = eng.get("Kd", 1.00)
    seismic_pct = eng.get("total_seismic_percent", 5.0)
    snow_pct    = eng.get("snow_participation", 100)
    pit_prot         = eng.get("pit_protection_required", False)
    is_multi_lamella = eng.get("structure_type", "Објект со повеќе ламели") == "Објект со повеќе ламели"
    has_basement       = eng.get("has_basement", True)
    hydro_mat          = eng.get("hydro_protection_material", "чепчеста мембрана")
    drain_pipe         = eng.get("drainage_pipe_type", "PVC DN 100")
    drain_slope        = eng.get("drainage_slope", 1.0)
    gravel_frac        = eng.get("gravel_fraction", "16-32")
    geotext_w          = eng.get("geotextile_weight", 150.0)
    backfill_mat       = eng.get("backfill_material", "песочно-чакалест материјал")
    layer_thick        = eng.get("layer_thickness", 30.0)
    ms_backfill_val    = eng.get("ms_backfill", 30.0)
    has_groundwater    = eng.get("has_groundwater", False)
    needs_drainage     = eng.get("needs_drainage", True)
    concrete_additives = eng.get("concrete_additives", False)
    additive_type      = eng.get("additive_type", "кристализатори")
    _ews_raw           = eng.get("extra_waterproof_systems", "[]")
    extra_waterproof_systems = (
        json.loads(_ews_raw) if isinstance(_ews_raw, str) else _ews_raw
    )

    # Aggregate per-lamella structural dimensions (unique values, preserve order)
    def _uniq(vals): return " / ".join(dict.fromkeys(v for v in vals if v))
    col_dims_all  = _uniq(l.get("columns", "")         for l in lamellas)
    beam_dims_all = _uniq(l.get("beams", "")            for l in lamellas)
    wall_t_all    = _uniq(l.get("walls_thickness", "")  for l in lamellas)
    platna_all    = _uniq(l.get("platna", "")           for l in lamellas)
    soil_cap_all  = _uniq(l.get("soil_capacity", "")    for l in lamellas)
    sys_type_all  = _uniq(l.get("system_type", "")      for l in lamellas)
    stair_slab_t       = eng.get("stair_slab_thickness", 15.0)
    period_x           = eng.get("period_x", 0.30)
    period_y           = eng.get("period_y", 0.30)
    live_load          = eng.get("live_load", 2.0)
    total_height_h     = eng.get("total_height_h", 8.0)
    max_displacement_x = eng.get("max_displacement_x", 5.0)
    max_displacement_y = eng.get("max_displacement_y", 5.0)

    # Roof fields
    roof_type               = eng.get("roof_type", "Кос дрвен кров")
    roof_rafter_dims        = eng.get("roof_rafter_dims", "10/12")
    rafter_spacing          = eng.get("rafter_spacing", 90.0)
    roof_post_dims          = eng.get("roof_post_dims", "12/12")
    anchor_rebar            = eng.get("anchor_rebar", "Ø12")
    anchor_spacing          = eng.get("anchor_spacing", 100.0)
    flat_roof_type          = eng.get("flat_roof_type", "непрооден")
    roof_thermal_insulation = eng.get("roof_thermal_insulation", "XPS 10cm")
    roof_hydro_material     = eng.get("roof_hydro_material", "ТПО мембрана")
    steel_roof_profiles     = eng.get("steel_roof_profiles", "IPE 200")
    steel_purlin_dims       = eng.get("steel_purlin_dims", "IPE 120")
    steel_grade             = eng.get("steel_grade", "S235")
    steel_connection_type   = eng.get("steel_connection_type", "заварување")
    anti_corrosion_fix      = eng.get("anti_corrosion_fix", "антикорозивна боја")
    roof_cladding_material  = eng.get("roof_cladding_material", "термопанели")

    # ── section 7.1 — groundwater protection or basic drainage ──────
    if has_groundwater:
        _s7_1_parts = [
            "Поради констатирано присуство на подземни води над котата на темелење, "
            "преземени се следните технички мерки:"
        ]
        if needs_drainage:
            _s7_1_parts.append(
                f"  \u2022 Дренажа: Се изведува дренажен систем со цевки "
                f"({drain_pipe}) со пад {drain_slope:.1f}% кон собирен шахт. "
                f"Околу цевката се изведува филтерски слој од чист чакал со "
                f"фракција {gravel_frac} mm, задолжително обвиткан со геотекстил "
                f"со грамажа {_cm(geotext_w)} g/m² за да се спречи суфозија."
            )
        if concrete_additives:
            _s7_1_parts.append(
                f"  \u2022 Водонепропусен бетон (бела када): Во бетонот за "
                f"темелната конструкција и подрумските ѕидови се додаваат адитиви "
                f"за водонепропусност од типот {additive_type}, со цел добивање на "
                "водонепропусна бетонска када (WU бетон). "
                "Изведувачот е должен да изработи пробни коцки за водонепропусност "
                "(VDP тест) пред масовното бетонирање и резултатите да ги достави "
                "до проектантот за одобрување пред продолжување со работите."
            )
        if extra_waterproof_systems:
            _s7_1_parts.append(
                "  \u2022 Дополнителна заштита: За прекин на капиларната влага и "
                "заштита на работните споеви се применуваат: "
                + ", ".join(extra_waterproof_systems) + "."
            )
        _s7_1 = "\n".join(_s7_1_parts)
    elif has_basement:
        _s7_1 = (
            f"Пред почетокот на засипувањето, на ниво на темелната конструкција се "
            f"поставува дренажна цевка ({drain_pipe}) со соодветен пад од "
            f"{drain_slope:.1f}% кон собирен шахт. Околу дренажната цевка се изведува "
            f"филтерски слој од крупен чист чакал со фракција {gravel_frac} mm, кој "
            f"задолжително се обвиткува со геотекстил со грамажа од "
            f"{_cm(geotext_w)} g/m² за да се спречи суфозија и зачепување на системот."
        )
    else:
        _s7_1 = "Дренажниот систем не е предвиден бидејќи објектот нема подземни нивоа."

    # ── section 3.1 — conditionally append pit protection paragraph ──
    _s3_1 = (
        f"По завршување на ископот до проектираната кота на темелење, се пристапува "
        f"кон подготовка на подлогата. Дното на јамата се нивелира и набива до "
        f"потребна цврстина. Потребниот модул на стисливост на темелното тло изнесува "
        f"Ms \u2265 {_cm(ms_val)} MPa. Системот на темелење е: {sistemi}."
    )
    if pit_prot:
        _s3_1 += (
            " Поради карактеристиките на теренот, задолжително е изработка на "
            "Проект за заштита на градежна јама. Ископот не смее да се врши пред "
            "да биде одобрен тој проект. Изведувачот е должен да ги следи сите "
            "препораки и мерки пропишани со Проектот за заштита на градежна јама."
        )

    # ── section 9.1 — seismic params + displacement check ────────────
    d_doz_mm = total_height_h * 1000.0 / 600.0
    dx_ok    = max_displacement_x <= d_doz_mm
    dy_ok    = max_displacement_y <= d_doz_mm
    _s9_1 = (
        f"Сеизмичката анализа е спроведена за објект од {_ek(cat_obj, 'cat')} "
        f"(Ko = {_ek(f'{Ko:.2f}', 'Ko')}), лоциран во зона со интензитет {intensity} степен по МЦС. "
        "Усвоени пресметковни параметри: "
        f"Ks = {_ek(f'{Ks:.3f}', 'Ks')}; Kd = {_ek(f'{Kd:.2f}', 'Kd')}; Kp = {_ek(f'{Kp:.2f}', 'Kp')}. "
        f"Вкупната сеизмичка сила изнесува {_ek(f'{seismic_pct:.0f}', 'seismic_pct')}% од тежината на "
        "објектот и е дистрибуирана по висина согласно модалните форми на осцилирање. "
        "При димензионирањето се земени предвид следните товари: "
        "постојани (g) — сопствена тежина и неконструктивни елементи; "
        f"корисни (p) = {_ek(f'{live_load:.1f}', 'live_load')} kN/m²; снег {_ek(f'{sneg:.2f}', 'sneg')} kN/m²; "
        f"ветер {_ek(f'{veter:.2f}', 'veter')} kN/m² согласно {ref}.\n\n"
        "Деформациска контрола: Дозволено поместување согласно прописите:\n"
        f"  d_doz = H / 600 = {_ek(f'{total_height_h:.1f}', 'total_height_h')} m \u00d7 1000 / 600 = {d_doz_mm:.1f} mm\n"
        f"  \u2022 Поместување во X правец (Sx):  dx = {_ek(f'{max_displacement_x:.2f}', 'max_disp_x')} mm"
        + ("  \u2713" if dx_ok else f"  \u26a0 НАДМИНАТО (дозв. {d_doz_mm:.1f} mm)")
        + "\n"
        f"  \u2022 Поместување во Y правец (Sy):  dy = {_ek(f'{max_displacement_y:.2f}', 'max_disp_y')} mm"
        + ("  \u2713" if dy_ok else f"  \u26a0 НАДМИНАТО (дозв. {d_doz_mm:.1f} mm)")
        + "\n"
        + (
            f"Добиените максимални поместувања се во рамките на дозволените граници "
            f"пропишани со {ref}, со што е обезбедена потребната крутост на "
            "конструктивниот систем и заштита на неконструктивните елементи."
            if dx_ok and dy_ok else
            f"ВНИМАНИЕ: Поместувањата ги надминуваат дозволените граници согласно {ref}. "
            "Потребна е ревизија на конструктивниот систем со цел зголемување на крутоста."
        )
    )

    _layer_cm = buf_t / tampon_layers_val if tampon_layers_val > 0 else buf_t

    return {
        # ── section 1 ──────────────────────────────────────────────
        "s1_intro": (
            f"Врз основа на проектната задача од страна на Инвеститорот {investor_name}, "
            f"се пристапи кон изработка на техничка документација на ниво на Основен "
            f"Проект за објект {obj_name} лоциран во {loc_name}. "
            + (
                f"Објектот по својата намена е {obj_purpose} и се состои од "
                f"{lam_count} конструктивни {lam_plural} – Ламели, со катност {floor_struct}. "
                if is_multi_lamella else
                f"Објектот по својата намена е {obj_purpose} и претставува една "
                f"самостојна конструктивна единица со катност {floor_struct}. "
            )
            + "Предмет на овој проект е димензионирање на носечката конструкција "
            "(Фаза Градежни Конструкции) со цел обезбедување на стабилност, носивост "
            "и експлоатабилност на објектот согласно важечките закони и регулативи "
            "во Р.С. Македонија."
        ),
        "s1_1_text": (
            "За бетонските работи потребно е да се изработат елаборати за изработка "
            "на бетони со сите негови компоненти, како и контрола на припремениот "
            "односно вградениот бетон.\n\n"
            "За армирачки работи потребно е да се обезбедат атести за арматурата, "
            "предвидена во овој главен проект."
        ),
        "s1_2_text": (
            "Организацијата на градилиштето треба да обезбеди несметано одвивање на "
            "работите, безбедност на работниците и заштита на околниот простор. "
            "Изведувачот е должен да обезбеди соодветна механизација, алати и кадар."
        ),
        # ── section 2 ──────────────────────────────────────────────
        "s2_intro": (
            "Обележувањето на објектот на терен го врши овластен геодет согласно со "
            "геодетскиот елаборат и архитектонскиот проект. Основните геодетски точки "
            "и нивото на ±0,00 се фиксираат пред почеток на земјените работи."
        ),
        # ── section 3 ──────────────────────────────────────────────
        "s3_intro": (
            f"Пред почетокот на ископот, потребно е да се изврши машинско чистење на "
            f"теренот и дехумусирање под габаритот на објектот во дебелина од "
            f"{_cm(humus)} cm."
        ),
        "s3_1_text": _s3_1,
        "s3_2_text": (
            f"Тампонски слој: Се изведува тампон од добро збиен дробен камен со вкупна дебелина "
            f"од {_cm(buf_t)} cm, поставен во {tampon_layers_val} слоеви со дебелина на секој слој "
            f"од {_layer_cm:.1f} cm. Секој слој посебно се набива до минимален степен на збиеност "
            f"од {tampon_comp_val}. "
            f"По изведбата, задолжителна е контрола на збиеноста со кружна плоча, при што мора "
            f"да се постигне модул на стисливост Ms \u2265 {_cm(ms_val)} MPa. "
            f"Подложен бетон: Врз збиениот тампон се бетонира слој од мршав бетон "
            f"{lean_cls} со дебелина од {_cm(lean_t)} cm, кој служи како чиста подлога "
            "за поставување на арматурата."
        ),
        # ── section 4 ──────────────────────────────────────────────
        "s4_intro_main": (
            f"Сите бетонски и армирано-бетонски работи се изведуваат согласно со {ref}. "
            f"За носечката конструкција се употребува бетон {_ek(beton, 'beton')} и арматура {_ek(arm, 'armatura')}. "
            f"Целосната статичка и динамичка анализа на просторниот модел е изработена "
            f"со примена на методот на конечни елементи (МКЕ) преку специјализираниот "
            f"софтвер {_ek(sw, 'sw')}. Димензионирањето на сите АБ елементи е извршено според "
            f"гранични состојби на носивост и употребливост согласно {ref}."
        ),
        "s4_intro_seismic": (
            f"Проектирањето е извршено за сеизмичка зона {_ek(zona, 'zona')} — "
            f"Ks = {_ek(f'{Ks:.3f}', 'Ks')}, Ko = {_ek(f'{Ko:.2f}', 'Ko')}, Kp = {_ek(f'{Kp:.2f}', 'Kp')}. "
            f"Товар од снег: {_ek(f'{sneg:.2f}', 'sneg')} kN/m²; товар од ветер: {_ek(f'{veter:.2f}', 'veter')} kN/m²."
        ),
        "s4_1_text": (
            f"Бетонот {_ek(beton, 'beton')} треба да ги задоволи пропишаните карактеристики согласно "
            f"со {ref}. Заштитниот слој на бетонот изнесува: "
            f"за плочи — {_ek(prot_p, 'pp')} {prot_u}, "
            f"за греди и столбови — {_ek(prot_gs, 'pgs')} {prot_u}, "
            f"за темелни елементи — {_ek(prot_t, 'pt')} {prot_u}."
        ),
        "s4_2_text": (
            "Кофражот треба да биде изработен од соодветни материјали кои обезбедуваат "
            "стабилност, непропусност и точна геометрија на бетонскиот елемент. "
            "Пред бетонирањето површини на кофражот се премачкуваат со одвојувачко средство."
        ),
        "s4_3_text": (
            f"Бетонирањето на конструктивните елементи се врши со бетон {_ek(beton, 'beton')}. "
            "Бетонот може да се произведува на градилиштето или да се доставува готов "
            "(транспортен бетон) од овластена бетонара. Пред бетонирање задолжително "
            "се врши контрола на поставената арматура и кофражот."
        ),
        "s4_3_1_text": (
            "Пред употреба, сите составни материјали на бетонот (цемент, агрегат, "
            "вода, адитиви) мора да бидат испитани и да ги задоволат прописите "
            "на важечките стандарди."
        ),
        "s4_3_2_text": (
            "Производството на бетонот се врши во согласност со усвоената рецептура. "
            "Бетонот мора да се вгради во конструкцијата најдоцна 45 минути по "
            "производството. Вградувањето се врши со механичко вибрирање — вибратори "
            "со игла, со интервал помеѓу убодите не поголем од 45 cm."
        ),
        "s4_3_3_text": (
            "По вградувањето бетонот се нега минимум 7 дена — наводнување со вода или "
            "покривање со јута/фолија. Заштита од директна сончева светлина, ветер и "
            "ниски температури е задолжителна."
        ),
        "s4_3_4_text": (
            "Пред бетонирање на носечките елементи, работната фуга се исчистува од "
            "прашина, маснотии и лабави делови и се премачкува со цементно малтер или "
            "контакт-средство за подобро поврзување."
        ),
        "s4_3_5_text": (
            f"Армирањето се врши со арматура {_ek(arm, 'armatura')} согласно со армирачките планови. "
            "Пред бетонирање се врши контрола на поставената арматура (вид, пречник, "
            "растојание, спојување, заштитен слој)."
        ),
        "s4_4_text": (
            "Скелата и оплатата треба да можат да ги примат сите оптоварувања за "
            "време на изградбата. Скидањето: не порано од 3 дена за страничната "
            "оплата и 21 ден за плочите и гредите."
        ),
        "s4_5_dim":  sloj_str,
        "s4_5_text": (
            f"Подложниот слој бетон {_ek(beton_p, 'beton_pod')} со дебелина д = {_ek(sloj_str, 'sloj')} см. "
            "се изведува на урамнет и набиен терен. Горната површина треба да биде "
            "рамна, со дозволено отстапување ±5 mm. Подложниот бетон не влегува "
            "во статичката шема."
        ),
        "s4_6_text": (
            "Монтажата на оплатата се врши по поставувањето на арматурата. "
            "Демонтажата се врши откако бетонот ќе достигне соодветна јачина, "
            "но не порано од 24 часа за страничната оплата (при над 15°C)."
        ),
        "s4_7_text": (
            f"Во склоп на темелната плоча се предвидени зајакнувања во вид на подни "
            f"греди (ребра) кои ги поврзуваат вертикалните столбови и платна. "
            f"Се бетонираат со бетон {_ek(beton, 'beton')} и арматура {_ek(arm, 'armatura')} согласно со "
            "конструктивниот проект. Бетонирањето се врши континуирано без прекини."
            if "плоча" in sistemi.lower() else
            f"Темелните греди се бетонираат со бетон {_ek(beton, 'beton')} и арматура {_ek(arm, 'armatura')} "
            "согласно со конструктивниот проект. Бетонирањето се врши континуирано "
            "за секоја темелна греда."
        ),
        # ── section 5 ──────────────────────────────────────────────
        "s5_intro": (
            "Кровната конструкција е предвидена како коса конструкција со дрвена граѓа."
            if roof_type == "Кос дрвен кров" else
            "Завршната кровна конструкција е изведена како рамен кров."
            if roof_type == "Рамен кров" else
            "Кровната конструкција е предвидена како челична решеткаста структура."
        ),
        "s5_1_text": (
            f"Кровната конструкција е предвидена како коса конструкција со дрвена граѓа "
            f"од четинари II класа. Роговите се со димензии {roof_rafter_dims} cm поставени "
            f"на оскино растојание од {_cm(rafter_spacing)} cm. Стабилноста е обезбедена "
            f"преку систем на попречни и подолжни врски, столбови со димензии "
            f"{roof_post_dims} cm и клешти. Сите дрвени елементи кои налегнуваат врз АБ "
            f"конструкцијата се фиксираат со челични анкери (бркови) од {anchor_rebar} "
            f"на растојание од {_cm(anchor_spacing)} cm."
            if roof_type == "Кос дрвен кров" else
            f"Завршната кровна конструкција е изведена како рамен {flat_roof_type} кров "
            f"врз последната армиранобетонска плоча. Врз плочата се изведуваат слоеви за "
            f"падот со лесен бетон, термоизолација од {roof_thermal_insulation} и "
            f"повеќеслојна хидроизолација базирана на {roof_hydro_material}. Сите детали "
            "за одводнување и обработка на атиките се дадени во графичките прилози на "
            "фаза Архитектура."
            if roof_type == "Рамен кров" else
            f"Кровната конструкција е предвидена како челична решеткаста структура "
            f"изработена од {steel_roof_profiles}. Челичните елементи се од квалитет "
            f"{steel_grade} и се меѓусебно поврзани со {steel_connection_type}. "
            f"Типот на заварување и контролата на квалитет на заварените споеви мора "
            "да се дефинираат во изведбената документација согласно EN 1090. "
            f"Целата конструкција е заштитена од корозија со {anti_corrosion_fix} "
            "во два слоја. "
            f"Покривањето е предвидено со {roof_cladding_material}, фиксирани врз "
            f"челичните рожници со димензии {steel_purlin_dims}. "
            f"Челичната кровна конструкција ({steel_roof_profiles}) и рожниците "
            f"({steel_purlin_dims}) мора да бидат заштитени со противпожарен премаз "
            "со цел постигнување на проектната отпорност на пожар (R30/R60)."
        ),
        # ── section 6 ──────────────────────────────────────────────
        "s6_intro": (
            "Сите АБ елементи во допир со земјата мора да бидат заштитени од влага "
            "и агресивно делување на тлото согласно со проектот."
        ),
        "s6_1_text": (
            "По завршување на темелната конструкција, надворешните вертикални површини "
            "во контакт со земјата се изведуваат со двослојна битуменска хидроизолација "
            "или со соодветна мембрана согласно со проектот за хидроизолација."
        ),
        # ── section 7 ── Уредување на теренот ─────────────────────
        "s7_intro": (
            "По завршување на подземната носечка конструкција, изведбата на "
            f"хидроизолацијата и нејзината механичка заштита со {hydro_mat}, "
            "се пристапува кон заштита од подземни води, дренажен систем и "
            "засипување на теренот."
            if has_groundwater and has_basement else
            "По завршување на подземната носечка конструкција, изведбата на "
            f"хидроизолацијата и нејзината механичка заштита со {hydro_mat}, "
            "се пристапува кон изведба на дренажен систем и засипување на теренот."
            if has_basement else
            "По завршување на носечката конструкција и хидроизолацијата, "
            "се пристапува кон уредување на теренот околу објектот."
        ),
        "s7_1_text": _s7_1,
        "s7_2_text": (
            f"Засипувањето околу објектот се врши со чист некохерентен материјал "
            f"({backfill_mat}). Насипувањето се изведува во слоеви со максимална "
            f"дебелина до {_cm(layer_thick)} cm, при што секој слој посебно се набива "
            f"со вибро-плоча до постигнување на модул на збиеност од "
            f"Ms = {_cm(ms_backfill_val)} MPa.\n"
            "При изведбата на засипот:\n"
            "  \u2022 Не е дозволено користење на хумус, органски материјали или "
            "глинеста почва која задржува влага.\n"
            "  \u2022 Строго се забранува засипување со материјал кој содржи мраз, "
            "снег или отпаден градежен материјал.\n"
            "  \u2022 Мора да се обезбеди максимално внимание за да не дојде до "
            "механичко оштетување на вертикалната хидроизолација и дренажните цевки "
            "за време на набивањето."
        ),
        # ── section 9 ── Сеизмичка анализа ────────────────────────
        "s9_intro": (
            f"Статичката и сеизмичката анализа на конструкцијата се изработени со "
            f"примена на методот на конечни елементи (МКЕ) преку специјализираниот "
            f"софтвер {_ek(sw, 'sw')}.\n\n"
            "Математичкиот модел е дефиниран како просторна структура составена од "
            "линиски и површински елементи, при што сопствената тежина е генерирана автоматски.\n\n"
            f"Динамичкиот одговор на објектот е пресметан преку модална анализа, "
            f"земајќи го предвид влијанието на постојаните товари и снегот со "
            f"{snow_pct:.0f}% учество во сеизмичките маси. "
            f"Добиените периоди на осцилација изнесуваат:\n"
            f"  \u2022 Tx = {_ek(f'{period_x:.2f}', 'period_x')} s\n"
            f"  \u2022 Ty = {_ek(f'{period_y:.2f}', 'period_y')} s\n\n"
            f"Сеизмичката анализа е спроведена за проектен земјотрес со интензитет "
            f"од {intensity} степен согласно ПИОВС'81. "
            f"Димензионирањето на пресеците е извршено според гранични состојби на "
            f"носивост со материјали {_ek(beton, 'beton')} и {_ek(arm, 'armatura')}."
        ),
        "s9_1_text": _s9_1,
        # ── section 8 ── АБ конструкција ───────────────────────────
        "s8_intro": (
            f"Носечката армиранобетонска конструкција е проектирана согласно {ref}. "
            f"Објектот е предвиден како {sys_type_all or 'армиранобетонски систем'}. "
            "Стабилноста во двата ортогонални правци е обезбедена преку синергија на "
            "вертикалните елементи и хоризонталните крути дијафрагми (меѓукатни плочи). "
            f"Статичката анализа е изработена со софтверот {_ek(sw, 'sw')}, за сеизмичка зона "
            f"{intensity} степен (Ks = {_ek(f'{Ks:.3f}', 'Ks')})."
        ),
        "s8_1_text": (
            f"Темелењето на објектот е предвидено на {sistemi}. "
            f"Димензиите на темелните елементи се одредени врз основа на реакциите од "
            f"статичката пресметка и дозволеното напрегање на почвата од "
            f"σd = {soil_cap_all or '—'} kN/m². "
            + (
                "За обезбедување на потребната крутост на темелната конструкција и "
                "рамномерно пренесување на товарите, во склоп на плочата се предвидени "
                "зајакнувања во вид на подни греди (ребра) кои ги поврзуваат "
                "вертикалните столбови и платна. "
                if "плоча" in sistemi.lower() else
                "За обезбедување рамномерно слегнување и сеизмичка отпорност, "
                "предвидени се соодветни врзни греди. "
            )
            + f"Материјали: бетон {_ek(fnd_conc, 'fc')} и арматура {_ek(arm, 'armatura')}. "
            f"Заштитниот слој на арматурата кај темелите изнесува {_ek(prot_t, 'pt')} {prot_u}."
        ),
        "s8_2_text": (
            # ── Vertical elements ─────────────────────────────────────
            f"Главните вертикални носечки елементи се АБ столбови со пресеци "
            f"{col_dims_all or '—'}."
            + (
                f" АБ ѕидови-платна (сеизмички ѕидови) со дебелина {platna_all} cm "
                "стратешки се распоредени за преземање на хоризонталните сеизмички сили."
                if platna_all else ""
            )
            + (
                f" Масивните носечки ѕидови со дебелина {wall_t_all} cm примарно "
                "служат за пренос на вертикалните товари и локална стабилност."
                if wall_t_all else ""
            )
            # ── Horizontal elements ───────────────────────────────────
            + f" Меѓукатната конструкција е монолитна АБ плоча со дебелина од "
            f"{_ek(_cm(slab_t), 'slab_ab')} cm, која се потпира врз систем од АБ греди со димензии "
            f"{beam_dims_all or '—'}."
            # ── Stairs ────────────────────────────────────────────────
            + f" Вертикалната комуникација се одвива преку двокраки АБ скали со "
            f"дебелина на косата плоча од {_ek(_cm(stair_slab_t), 'stair_t')} cm."
            # ── Working joints ────────────────────────────────────────
            + " Работните прекини при бетонирање мора да се изведат во зоните на "
            "минимални трансверзални сили (во третините на распоните)."
        ),
        "s8_3_text": (
            f"За изведба на сите конструктивни елементи се користи бетон класа "
            f"{_ek(beton, 'beton')} и арматура {_ek(arm, 'armatura')}. "
            f"Сите АБ работи мора да се изведат согласно {ref}. "
            f"Заштитниот слој на арматурата изнесува:\n"
            f"  \u2022 За греди и столбови: {_ek(prot_gs, 'pgs')} {prot_u}\n"
            f"  \u2022 За плочи: {_ek(prot_p, 'pp')} {prot_u}\n"
            f"  \u2022 За темелни елементи: {_ek(prot_t, 'pt')} {prot_u}\n\n"
            "Трајност: Класата на изложеност на бетонот (согласно МКС EN 206) треба "
            "да одговара на средината во која се наоѓа елементот — XC1 за внатрешни "
            "конструктивни елементи, XC2 за елементи во контакт со земја и вода."
        ),
    }


# ═══════════════════════════════════════════════════════════════════════
#  STEEL HALL TEXT BUILDER
# ═══════════════════════════════════════════════════════════════════════

def build_steel_texts(eng: dict, meta: dict | None = None) -> dict:
    """Return section texts specific to a steel hall / industrial building."""
    meta = meta or {}
    loc     = meta.get("lokacija", "")

    nx      = int(eng.get("steel_modules_x_count",   5))
    sx      = float(eng.get("steel_modules_x_spacing", 6.0))
    sy      = float(eng.get("steel_span_y",           14.0))
    hc      = float(eng.get("steel_clear_height",      5.0))
    hr      = float(eng.get("steel_ridge_height",      6.5))
    dim_x   = nx * sx
    col_p   = eng.get("steel_columns_profile",   "HEA 200")
    mb      = eng.get("steel_main_beams",        "IPE 360")
    mb_type = eng.get("steel_main_beam_type",    "Полноѕидни (IPE/HEA)")
    purl    = eng.get("steel_purlins",           "C160")
    bv      = eng.get("steel_bracing_vert",      "CHS 76.1x4")
    bh      = eng.get("steel_bracing_horiz",     "CHS 60.3x3.2")
    grade   = eng.get("steel_conn_grade",        "S235")
    bolt_g  = eng.get("steel_bolt_grade",        "8.8")
    an_n    = int(eng.get("steel_anchor_count",   4))
    an_d    = eng.get("steel_anchor_diam",       "M24")
    an_g    = eng.get("steel_anchor_grade",      "8.8")
    b_pl    = eng.get("steel_base_plate",        "400x400x20")
    grout   = float(eng.get("steel_grout_thick",  30.0))
    fl_t    = float(eng.get("steel_floor_slab_thick", 15.0))
    fl_m    = eng.get("steel_floor_mesh",        "Q257")
    sandbl  = eng.get("steel_sandblasting",      "Sa 2.5")
    p_um    = int(eng.get("steel_primer_um",      80))
    t_um    = int(eng.get("steel_topcoat_um",     60))
    fire    = eng.get("steel_fire_prot",         "R30")
    fire_m  = eng.get("steel_fire_material",     "противпожарен интумесцентен премаз")

    zona    = eng.get("seizmicka_zona", "VIII степен")
    Ks      = eng.get("Ks", 0.050)
    Ko      = eng.get("Ko", 1.0)
    Kp      = eng.get("Kp", 1.0)
    sneg    = eng.get("sneg", 0.75)
    veter   = eng.get("veter", 0.40)
    sw      = eng.get("software", "Radimpex Tower 8")
    total_h = float(eng.get("total_height_h", hr))
    adm_disp = total_h * 1000.0 / 600.0

    _is_truss = "Решеткасти" in mb_type
    _loc_part = f" на локација {loc}," if loc else ","

    return {
        # ── A. General overview ───────────────────────────────────────
        "s_steel_intro": (
            f"Објектот е челична индустриска хала{_loc_part} "
            f"со габаритни димензии {dim_x:.1f} m × {sy:.1f} m, "
            f"организирана во {nx} конструктивни модули со меѓусебно растојание {sx:.2f} m. "
            f"Светлата висина изнесува {hc:.2f} m, а висината до слеме {hr:.2f} m. "
            f"Статичката и динамичката анализа е изработена со {sw}, "
            f"за сеизмичка зона {zona} (Ks = {Ks:.3f}, Ko = {Ko:.2f}, Kp = {Kp:.2f}). "
            f"Товари: снег {sneg:.2f} kN/m², ветер {veter:.2f} kN/m²."
        ),
        # ── A.1 Geometry ──────────────────────────────────────────────
        "s_steel_geometry": (
            f"Халата е проектирана во {nx} еднакви конструктивни модули во X-правец, "
            f"со растојание {sx:.2f} m меѓу рамите (вкупна должина {dim_x:.1f} m). "
            f"Распонот на главните рами во Y-правец изнесува {sy:.1f} m. "
            f"Светлата висина во внатрешноста на халата е {hc:.2f} m, "
            f"а вкупната висина до врвот на слемето {hr:.2f} m. "
            f"Покривот е двоводен со симетрично обликување."
        ),
        # ── A.2 Structural elements ───────────────────────────────────
        "s_steel_elements": (
            f"Носечкиот систем се состои од челични столбови **{col_p}** и главни носачи "
            + (
                f"**{mb}** (полноѕидни)."
                if not _is_truss else
                f"**{mb}** (решеткасти фармери)."
            )
            + f" Стабилноста е осигурана со систем на рожници **{purl}** и "
            f"вертикални (**{bv}**) и хоризонтални (**{bh}**) спрегови.\n\n"
            f"Квалитет на челик: **{grade}** согласно EN 10025-2."
        ),
        # ── A.3 Connections, foundation & anchors ─────────────────────
        "s_steel_connections": (
            f"Врската со АБ темелите е преку лежишни плочи **{b_pl} mm** и анкерни завртки "
            f"**{an_n}{an_d}** квалитет **{an_g}**. "
            f"Задолжително е подлевање под лежишните плочи со експанзивен малтер (Grout) "
            f"во дебелина d = **{grout:.0f} mm**, по претходно исчистување и навлажнување на подлогата.\n\n"
            f"Монтажните споеви на терен се изведуваат со високовредни завртки кл. **{bolt_g}** "
            f"согласно EN 14399, затегнати до проектниот момент со калибриран момент-клуч."
        ),
        # ── A.4 Anti-corrosion ────────────────────────────────────────
        "s_steel_protection": (
            f"Челик **{grade}**, заштитен со пескарење **{sandbl}** (ISO 8501-1) и "
            f"антикорозивен премаз со вкупна дебелина **{p_um + t_um} μm** "
            f"(грунд {p_um} μm + финиш {t_um} μm), согласно ISO 12944 категорија C3. "
            f"Монтажни споеви со високовредни завртки кл. **{bolt_g}**. "
            f"Контрола на дебелина на премазот со DFT-мерач, документирана во протокол."
        ),
        # ── A.5 Fire protection ───────────────────────────────────────
        "s_steel_fire": (
            (
                f"Согласно противпожарниот елаборат, носечката челична конструкција "
                f"треба да обезбеди отпорност на пожар **{fire}**. "
                f"Сите примарни носечки елементи (столбови и главни носачи) "
                f"се заштитуваат со **{fire_m}**, нанесен во потребна дебелина согласно "
                f"проектната документација и атестот на производот (EN 13381)."
            )
            if fire != "Не е потребна" else
            "Согласно противпожарниот елаборат, за оваа конструкција не е предвидена "
            "посебна противпожарна заштита на носечките челични елементи."
        ),
        # ── A.6 Industrial floor ──────────────────────────────────────
        "s_steel_floor": (
            f"Армирана бетонска подна плоча со дебелина **{fl_t:.0f} cm** со мрежа **{fl_m}**, "
            f"поставена врз збиен тампонски слој. "
            f"Бетон класа МБ25/C20/25 со додаток за зголемена отпорност на абење на горната површина. "
            f"Вградувањето на подот се изведува по завршување на монтажата на носечката конструкција. "
            f"Дилатациони фуги на секои 6×6 m согласно претпоставените собирања на бетонот."
        ),
        # ── Задолжителни технички услови (монтажа) ───────────────────
        "s_steel_conditions": (
            f"**Заварување:** Сите работилнички завари се изведуваат во заштитен гас (MAG/MIG). "
            f"Контролата се врши визуелно (VT) 100% и со пенетранти (PT) на 10% од заварите "
            f"согласно EN 1090-2.\n\n"
            f"**Монтажа:** Изведувачот е должен да обезбеди стабилност на конструкцијата во "
            f"сите фази на монтажа со привремени врски. Затегнувањето на монтажните завртки "
            f"се врши со калибриран момент-клуч.\n\n"
            f"**Толеранции:** Дозволените отстапувања при монтажа мора да бидат во рамките на "
            f"класата на изведба **EXC2** согласно EN 1090-2.\n\n"
            f"**Деформации:** Дозволеното хоризонтално поместување за овој објект изнесува "
            f"H/600 = **{adm_disp:.1f} mm**."
        ),
    }


# ═══════════════════════════════════════════════════════════════════════
#  CONTEXT BUILDER  (flat dict → docxtpl)
# ═══════════════════════════════════════════════════════════════════════

def build_context(meta, eng, lamellas, editable=False):
    texts = build_texts(eng, lamellas, meta, editable=editable)  # noqa — module-level call after eng/meta built
    norm  = eng["norm"]
    prot_u = NORMS[norm]["prot_unit"]
    _is_multi = eng.get("structure_type", "Објект со повеќе ламели") == "Објект со повеќе ламели"

    # ── helper: split comma-separated string → clean list ────────────
    def _split(s): return [v.strip() for v in s.split(",") if v.strip()]

    ctx = {
        "is_multi_lamella": _is_multi,
        # ── flat meta (used by auto-generated template.docx) ─────────
        "norm":     norm,
        "objekt":   meta["objekt"],
        "lokacija": meta["lokacija"],
        "investor": meta["investor"],
        "teh_broj": meta["teh_broj"],
        "faza":     meta["faza"],
        "datum":    meta["datum"],
        "designer_name":  meta["designer_name"],
        "designer_title": meta["designer_title"],
        "designer_lic":   (f"Лиценца бр. {meta['designer_license']}"
                           if meta.get("designer_license") else ""),
        "napomena": NAPOMENA_TEXT,

        # ── structural_units (tr-repeat — enriched with ALL lamella fields) ──
        "structural_units": [
            {
                # Original 5 — keep for backward compat with template.docx
                "name":            l["name"] if _is_multi else meta.get("objekt", l["name"]),
                "floors":          l["floors"],
                "system_type":     l.get("system_type", ""),
                "foundation_type": l.get("foundation_type", ""),
                "soil_capacity":   l.get("soil_capacity", "—"),
                # Additional flat fields
                "foundation_dims": l.get("foundation_dims", ""),
                "columns":         l.get("columns", ""),
                "beams":           l.get("beams", ""),
                "slabs":           l.get("slabs", ""),
                "walls_thickness": l.get("walls_thickness", "20"),
                "platna":          l.get("platna", ""),
                # List fields for Jinja2 |join filter
                "columns_list":    _split(l.get("columns", "")),
                "beams_list":      _split(l.get("beams", "")),
                # Nested sub-dicts for custom-template users
                "foundation": {
                    "type":       l.get("foundation_type", ""),
                    "dimensions": l.get("foundation_dims", ""),
                    "capacity":   l.get("soil_capacity", "—"),
                },
                "elements": {
                    "columns":      l.get("columns", ""),
                    "beams":        l.get("beams", ""),
                    "slabs":        l.get("slabs", ""),
                    "walls_t":      l.get("walls_thickness", "20"),
                    "platna":       l.get("platna", ""),
                    "columns_list": _split(l.get("columns", "")),
                    "beams_list":   _split(l.get("beams", "")),
                },
            }
            for l in lamellas
        ],

        # ── nested aliases for custom-template users ─────────────────
        "project_metadata": {
            "title":            meta["objekt"],
            "location":         meta["lokacija"],
            "investor":         meta["investor"],
            "technical_number": meta["teh_broj"],
            "phase":            meta["faza"],
            "date":             meta["datum"],
        },
        "designer": {
            "name":    meta["designer_name"],
            "title":   meta["designer_title"],
            "license": meta.get("designer_license", ""),
        },
        "materials": {
            "concrete_class":      eng["beton"],
            "lean_concrete":       eng.get("lean_concrete_class", ""),
            "reinforcement_type":  eng["armatura"],
            "foundation_concrete": eng.get("foundation_concrete", ""),
            "lean_thickness":      f'{eng.get("lean_concrete_thick", 10.0):.0f}',
            "slab_podloga_dim":    f'{eng["sloj_podloga"]:.0f}',
        },
        "protection": {
            "slabs":         eng["prot_ploca"],
            "beams_columns": eng["prot_gr_stb"],
            "foundations":   eng["prot_temel"],
            "unit":          prot_u,
        },
        "seismic_data": {
            "zone":                  eng["seizmicka_zona"],
            "intensity_mcs":         INTENSITY_MAP[eng["seizmicka_zona"]],
            "category":              eng.get("category_object", "III категорија"),
            "ks":                    f'{eng["Ks"]:.3f}',
            "ko":                    f'{eng["Ko"]:.2f}',
            "kd":                    f'{eng.get("Kd", 1.0):.2f}',
            "kp":                    f'{eng["Kp"]:.2f}',
            "total_seismic_percent": f'{eng.get("total_seismic_percent", 5.0):.1f}',
            "snow_participation":    eng.get("snow_participation", 100),
        },
        "loads": {
            "snow":  f'{eng["sneg"]:.2f}',
            "wind":  f'{eng["veter"]:.2f}',
        },
        "ground_works": {
            "humus_depth":      f'{eng.get("humus_depth", 40.0):.0f}',
            "buffer_thickness": f'{eng.get("buffer_thickness", 100.0):.0f}',
            "ms_value":         f'{eng.get("ms_value", 60.0):.0f}',
            "lean_class":       eng.get("lean_concrete_class", ""),
            "lean_thickness":   f'{eng.get("lean_concrete_thick", 10.0):.0f}',
        },
    }

    # ── multi-lamella flag + single_unit alias ─────────────────────────
    _is_multi = eng.get("structure_type", "Објект со повеќе ламели") == "Објект со повеќе ламели"
    ctx["is_multi_lamella"] = _is_multi
    ctx["single_unit"]      = ctx["structural_units"][0] if ctx["structural_units"] else {}

    # ── groundwater flags for docxtpl {% if %} logic ────────────────────
    _ews_raw = eng.get("extra_waterproof_systems", "[]")
    ctx["has_groundwater"]       = bool(eng.get("has_groundwater", False))
    ctx["needs_drainage"]        = bool(eng.get("needs_drainage", True))
    ctx["concrete_additives"]    = bool(eng.get("concrete_additives", False))
    ctx["additive_type"]         = eng.get("additive_type", "кристализатори")
    ctx["extra_systems"]         = (
        json.loads(_ews_raw) if isinstance(_ews_raw, str) else _ews_raw)

    # ── Standardized snake_case keys (Word template tags) ───────────────
    # These names must match EXACTLY the {{ }} placeholders in template.docx
    ctx["investor_name"]    = meta.get("investor", "")
    ctx["object_location"]  = meta.get("lokacija", "")
    ctx["project_number"]   = meta.get("teh_broj", "")
    ctx["object_type_label"] = eng.get("construction_mode", "АБ Скелетен систем")

    # Steel hall keys
    _sx_n   = int(eng.get("steel_modules_x_count",   5))
    _sx_s   = float(eng.get("steel_modules_x_spacing", 6.0))
    _sy     = float(eng.get("steel_span_y",           14.0))
    _p_um   = int(eng.get("steel_primer_um",  80))
    _t_um   = int(eng.get("steel_topcoat_um", 60))
    _an_n   = int(eng.get("steel_anchor_count", 4))
    ctx["steel_dim_x"]          = f"{_sx_n * _sx_s:.1f}"
    ctx["steel_dim_y"]          = f"{_sy:.1f}"
    ctx["steel_modules_x"]      = f"{_sx_n} модули × {_sx_s:.2f} m"
    ctx["steel_height_ground"]  = f"{eng.get('steel_clear_height', 5.0):.2f}"
    ctx["steel_height_ridge"]   = f"{eng.get('steel_ridge_height', 6.5):.2f}"
    ctx["steel_columns"]        = eng.get("steel_columns_profile", "HEA 200")
    ctx["steel_main_beam"]      = eng.get("steel_main_beams",      "IPE 360")
    ctx["steel_purlins"]        = eng.get("steel_purlins",         "C160")
    ctx["steel_bracing"]        = (
        f"вертикални {eng.get('steel_bracing_vert', 'CHS 76.1x4')}, "
        f"хоризонтални {eng.get('steel_bracing_horiz', 'CHS 60.3x3.2')}"
    )
    ctx["steel_grade"]          = eng.get("steel_conn_grade", "S235")
    ctx["paint_thickness"]      = str(_p_um + _t_um)

    # Anchor / base plate / floor keys
    ctx["anchor_type"]          = f"{_an_n}{eng.get('steel_anchor_diam', 'M24')}"
    ctx["anchor_grade"]         = eng.get("steel_anchor_grade",    "8.8")
    ctx["base_plate_dim"]       = eng.get("steel_base_plate",      "400x400x20")
    ctx["grout_thickness"]      = f"{eng.get('steel_grout_thick', 30.0):.0f}"
    ctx["floor_slab_thickness"] = f"{eng.get('steel_floor_slab_thick', 15.0):.0f}"
    ctx["floor_mesh"]           = eng.get("steel_floor_mesh",      "Q257")

    # AB geometry aliases (same source values, template-friendly names)
    ctx["ab_dim_x"]      = ctx["steel_dim_x"]
    ctx["ab_dim_y"]      = ctx["steel_dim_y"]
    ctx["ab_modules_x"]  = ctx["steel_modules_x"]
    ctx["ab_clear_h"]    = ctx["steel_height_ground"]
    ctx["ab_total_h"]    = ctx["steel_height_ridge"]

    # Seismic / displacement keys
    _h = float(eng.get("total_height_h", 8.0))
    ctx["period_x"]     = f"{eng.get('period_x', 0.30):.2f}"
    ctx["period_y"]     = f"{eng.get('period_y', 0.30):.2f}"
    ctx["max_disp_x"]   = f"{eng.get('max_displacement_x', 5.0):.2f}"
    ctx["max_disp_y"]   = f"{eng.get('max_displacement_y', 5.0):.2f}"
    ctx["allowed_disp"] = f"{_h * 1000.0 / 600.0:.1f}"
    ctx["soil_pressure"] = (lamellas[0].get("soil_capacity", "—")
                            if lamellas else "—")

    # Construction mode flags for {% if %} in template
    ctx["is_steel_hall"]  = eng.get("construction_mode", "АБ Скелетен систем") in (
        "Челична хала/склад", "Мешовита конструкција")
    ctx["is_ab_system"]   = eng.get("construction_mode", "АБ Скелетен систем") in (
        "АБ Скелетен систем", "Мешовита конструкција")

    # Steel section texts (always present — empty str when mode is AB)
    _steel_t = build_steel_texts(eng, meta) if ctx["is_steel_hall"] else {}
    for _k in ("s_steel_intro", "s_steel_geometry", "s_steel_elements",
               "s_steel_connections", "s_steel_protection", "s_steel_fire",
               "s_steel_floor", "s_steel_conditions"):
        ctx[_k] = _steel_t.get(_k, "")
    ctx["bolt_grade"] = eng.get("steel_bolt_grade", "8.8")

    # Merge all generated AB section texts (s1_intro, s4_3_text, etc.)
    ctx.update(texts)
    return ctx


# ═══════════════════════════════════════════════════════════════════════
#  RENDER  (docxtpl)
# ═══════════════════════════════════════════════════════════════════════

def render_docx(meta, eng, lamellas):
    tpl = DocxTemplate(TEMPLATE_PATH)
    ctx = build_context(meta, eng, lamellas)
    tpl.render(ctx)
    buf = io.BytesIO()
    tpl.save(buf)
    buf.seek(0)
    return buf


# ═══════════════════════════════════════════════════════════════════════
#  AI ENGINE HELPERS
# ═══════════════════════════════════════════════════════════════════════

# AI field name → session_state key mapping
_AI_TO_SS: dict[str, str] = {
    "investor":              "investor",
    "location":              "lokacija",
    "object_type":           "objekt",
    "beton":                 "beton",
    "armatura":              "armatura",
    "period_x":              "period_x",
    "period_y":              "period_y",
    "max_displacement_x":    "max_disp_x",
    "max_displacement_y":    "max_disp_y",
    "soil_pressure":         "lsc_0",         # first lamella
    "columns":               "lcol_0",        # first lamella
    "beams":                 "lbm_0",         # first lamella
    # Steel hall fields
    "steel_columns_profile": "s_col_prof",
    "steel_main_beams":      "s_main_beams",
    "steel_purlins":         "s_purlins",
    "steel_span_y":          "sy_span",
}


def _match_option(val: str, options: list) -> str | None:
    """Return the best matching option from a list, or None."""
    val_c = val.strip().upper().replace(" ", "")
    if val in options:
        return val
    for opt in options:
        if opt.strip().upper().replace(" ", "") == val_c:
            return opt
    for opt in options:
        opt_c = opt.strip().upper().replace(" ", "")
        if val_c in opt_c or opt_c in val_c:
            return opt
    return None


def _apply_single_ai_field(ai_key: str, val, norm_cfg: dict) -> bool:
    """Apply one AI-extracted field to session_state. Returns True if applied."""
    if val is None:
        return False
    ss_key = _AI_TO_SS.get(ai_key)
    if not ss_key:
        return False

    applied: set = st.session_state.setdefault("_ai_applied", set())

    # ── Text fields ───────────────────────────────────────────────────
    if ai_key in ("investor", "location", "object_type"):
        st.session_state[ss_key] = str(val).strip()
        applied.add(ss_key)
        return True

    # ── Selectbox fields — validate against current norm options ──────
    if ai_key == "beton":
        matched = _match_option(str(val), norm_cfg["beton"])
        if matched:
            st.session_state["beton"] = matched
            applied.add("beton")
            return True
        return False

    if ai_key == "armatura":
        matched = _match_option(str(val), norm_cfg["armatura"])
        if matched:
            st.session_state["armatura"] = matched
            applied.add("armatura")
            return True
        return False

    # ── Numeric fields ────────────────────────────────────────────────
    if ai_key in ("period_x", "period_y", "max_displacement_x", "max_displacement_y",
                  "steel_span_y"):
        try:
            st.session_state[ss_key] = float(val)
            applied.add(ss_key)
            return True
        except (ValueError, TypeError):
            return False

    # ── Steel text fields ─────────────────────────────────────────────
    if ai_key in ("steel_columns_profile", "steel_main_beams", "steel_purlins"):
        val_str = str(val).strip()
        st.session_state[ss_key] = val_str
        applied.add(ss_key)
        return True

    # ── Soil pressure → first lamella ─────────────────────────────────
    if ai_key == "soil_pressure":
        try:
            soil_str = str(int(round(float(val))))
            st.session_state["lsc_0"] = soil_str
            if st.session_state.lamellas:
                st.session_state.lamellas[0]["soil_capacity"] = soil_str
            applied.add("lsc_0")
            return True
        except (ValueError, TypeError):
            return False

    # ── Cross-sections → first lamella ───────────────────────────────
    if ai_key in ("columns", "beams"):
        val_str = str(val).strip()
        lam_field = "columns" if ai_key == "columns" else "beams"
        st.session_state[ss_key] = val_str
        if st.session_state.lamellas:
            st.session_state.lamellas[0][lam_field] = val_str
        applied.add(ss_key)
        return True

    return False


def _apply_all_ai_fields(ai_data: dict, norm_cfg: dict):
    """Apply all non-null AI-extracted fields to session_state."""
    for ai_key, val in ai_data.items():
        _apply_single_ai_field(ai_key, val, norm_cfg)


def _ai_badge(ss_key: str):
    """Render a 🤖 caption + Verify button below a widget if it was AI-filled."""
    applied  = st.session_state.get("_ai_applied",  set())
    verified = st.session_state.get("_ai_verified", set())
    if ss_key in applied and ss_key not in verified:
        bc, bv = st.columns([5, 2])
        with bc:
            st.caption("🤖 Пополнето од AI — провери и потврди")
        with bv:
            if st.button("✅ Потврди", key=f"_verify_{ss_key}",
                         use_container_width=True):
                st.session_state.setdefault("_ai_verified", set()).add(ss_key)
                st.rerun()


# ── Apply any pending project load BEFORE widgets are instantiated ──────
if "_pending_project" in st.session_state:
    _pending = st.session_state.pop("_pending_project")
    _apply_project_state(*_pending)

# ── Apply pending AI field(s) BEFORE widgets are instantiated ───────────
if "_pending_ai_apply" in st.session_state:
    _pai_data, _pai_norm = st.session_state.pop("_pending_ai_apply")
    _apply_all_ai_fields(_pai_data, NORMS[_pai_norm])

if "_pending_ai_apply_single" in st.session_state:
    _pais_key, _pais_val, _pais_norm = st.session_state.pop("_pending_ai_apply_single")
    _apply_single_ai_field(_pais_key, _pais_val, NORMS[_pais_norm])

# ── Click-to-edit: field key → Tab 3 accordion section ──────────────
_KEY_TO_SECTION: dict[str, str | None] = {
    # Tab 3 — Материјали
    "beton": "Материјали", "beton_pod": "Материјали",
    "armatura": "Материјали", "sloj": "Материјали",
    # Tab 3 — Заштитен слој
    "pp": "Заштитен слој", "pgs": "Заштитен слој", "pt": "Заштитен слој",
    # Tab 3 — Сеизмички параметри
    "zona": "Сеизмички параметри", "cat": "Сеизмички параметри",
    "Ks": "Сеизмички параметри", "Ko": "Сеизмички параметри",
    "Kd": "Сеизмички параметри", "Kp": "Сеизмички параметри",
    "period_x": "Сеизмички параметри", "period_y": "Сеизмички параметри",
    "max_disp_x": "Сеизмички параметри", "max_disp_y": "Сеизмички параметри",
    "total_height_h": "Сеизмички параметри", "seismic_pct": "Сеизмички параметри",
    # Tab 3 — Надворешни товари
    "sneg": "Надворешни товари", "veter": "Надворешни товари",
    "live_load": "Надворешни товари",
    # Tab 3 — Земјени работи
    "hd": "Земјени работи", "bt": "Земјени работи", "ms": "Земјени работи",
    "lcc": "Земјени работи", "lct": "Земјени работи",
    "pit_prot": "Земјени работи",
    # Tab 3 — Уредување на терен
    "has_basement": "Уредување на терен", "hydro_mat": "Уредување на терен",
    "has_groundwater": "Уредување на терен", "backfill_mat": "Уредување на терен",
    # Tab 3 — АБ Конструкција
    "fc": "АБ Конструкција", "slab_ab": "АБ Конструкција", "stair_t": "АБ Конструкција",
    # Tab 3 — Кровна конструкција
    "roof_type": "Кровна конструкција",
    # Tab 3 — Софтвер за статика
    "sw": "Софтвер за статика",
    # Tab 6 — Steel (no accordion section — just open Tab 6)
    "sx_count": None, "sx_spacing": None, "sy_span": None,
    "s_col_prof": None, "s_main_beams": None, "s_purlins": None,
    "s_grade": None, "s_anch_n": None, "s_anch_d": None,
}

# ── Handle ?edit=key query param (set by JS click in HTML preview) ───
_qp_edit = st.query_params.get("edit", None)
if _qp_edit and _qp_edit in _KEY_TO_SECTION:
    _target_sec = _KEY_TO_SECTION[_qp_edit]
    if _target_sec:
        st.session_state["active_section"] = _target_sec
    st.session_state["_edit_notif"] = (_qp_edit, _target_sec)
    st.query_params.clear()
    st.rerun()

# ═══════════════════════════════════════════════════════════════════════
#  SIDEBAR
# ═══════════════════════════════════════════════════════════════════════

with st.sidebar:
    st.title("Внеси податоци")

    # ── Construction mode toggle ─────────────────────────────────────
    construction_mode = st.radio(
        "Тип на конструкција",
        CONSTRUCTION_MODE_OPTIONS,
        horizontal=False,
        key="constr_mode",
        help=(
            "АБ — армирано-бетонски систем  |  "
            "Челична хала — индустриски/складишни објекти  |  "
            "Мешовита — АБ приземје + челичен кат/кров"
        ),
    )
    _is_steel  = construction_mode in ("Челична хала/склад", "Мешовита конструкција")
    _is_ab     = construction_mode in ("АБ Скелетен систем",  "Мешовита конструкција")

    # Norm switch (global — affects options in Tab 3)
    norm = st.radio(
        "Применет норматив",
        list(NORMS.keys()),
        horizontal=True,
        key="norm",
        help="Ги менува термините за бетон/арматура низ целиот документ.",
    )
    norm_cfg = NORMS[norm]

    # ── Norm badge ───────────────────────────────────────────────────────
    _nb_color = "#1a2e4a" if norm == "ПБАБ 87" else "#15803d"
    _nb_label = "🔵 ПБАБ 87" if norm == "ПБАБ 87" else "🟢 EN / Еврокод"
    st.markdown(
        f'<div style="background:{_nb_color};color:#fff;border-radius:4px;'
        f'padding:4px 10px;font-size:0.78rem;font-weight:700;text-align:center;'
        f'margin-bottom:4px">{_nb_label}</div>',
        unsafe_allow_html=True,
    )

    # ── Norm-change warning ───────────────────────────────────────────────
    _prev_norm = st.session_state.get("_prev_norm", norm)
    if _prev_norm != norm:
        _has_data = bool(
            st.session_state.get("beton") or st.session_state.get("armatura")
        )
        if _has_data:
            st.warning(
                f"⚠️ Го смени нормативот **{_prev_norm} → {norm}**. "
                "Класите на бетон и арматура во Чекор 1 автоматски се ажурираа. "
                "Провери ги вредностите во чекорот **Материјали**.",
                icon="⚠️",
            )
    st.session_state["_prev_norm"] = norm

    st.divider()
    tab1, tab2, tab3, tab4, tab5, tab6 = st.tabs(["📋 Основни", "🏗️ Ламели", "⚙️ Инженеринг", "📁 База", "🤖 AI", "🔩 Челик"])

    # ── Tab 1: Основни податоци ──────────────────────────────────────
    with tab1:
        st.subheader("Основни податоци")
        objekt   = st.text_input("Назив на објект",   "Станбена куќа",           key="objekt")
        _ai_badge("objekt")
        lokacija = st.text_input("Локација (КО, ГП)", "КП 000/0 КО ___",         key="lokacija")
        _ai_badge("lokacija")
        investor = st.text_input("Инвеститор",         "",                        key="investor")
        _ai_badge("investor")
        teh_broj = st.text_input("Технички број",      "",                        key="teh_broj")
        object_purpose = st.text_input(
            "Намена на објект",
            "станбен",
            key="purpose",
            help='Пр: „станбен", „станбено-деловен", „деловен", „индустриски"',
        )

        st.divider()
        st.subheader("Документ")
        faza  = st.text_input("Фаза",  "Основен проект",                           key="faza")
        datum = st.text_input("Датум", datetime.today().strftime("%d.%m.%Y"),      key="datum")

        st.divider()
        st.subheader("Проектант")
        designer_name    = st.text_input("Ime и презиме",   "д.г.и. Игор Папестиев", key="d_name")
        designer_title   = st.text_input("Звање",           "дипл. град. инженер",   key="d_title")
        designer_license = st.text_input("Број на лиценца", "2.2248",               key="d_lic")

        st.divider()
        if st.button("💾 Зачувај промени", key="save_meta",
                     use_container_width=True, type="primary"):
            st.toast("Основните податоци се зачувани.", icon="✅")

    # ── Tab 2: Ламели ────────────────────────────────────────────────
    with tab2:
        st.subheader("Ламели / Единици")

        structure_type = st.radio(
            "Тип на конструктивна структура",
            ["Самостоен објект", "Објект со повеќе ламели"],
            horizontal=True,
            key="struct_type",
        )
        is_multi_lamella = (structure_type == "Објект со повеќе ламели")

        if _is_ab and not _is_steel:
            st.markdown("**Геометрија на објект**")
            ag1, ag2 = st.columns(2)
            with ag1:
                ab_modules_x_count = st.number_input(
                    "Број на модули (X-правец)",
                    min_value=1, max_value=30, value=5, step=1,
                    key="sx_count",
                    help="Пр: 5 осовини во надолжен правец.",
                )
                ab_span_y = st.number_input(
                    "Распон Y (m)",
                    min_value=1.0, max_value=60.0, value=14.0, step=0.5, format="%.1f",
                    key="sy_span",
                    help="Оскино растојание меѓу надворешните столбови во Y-правец.",
                )
                ab_clear_h = st.number_input(
                    "Светла висина (m)",
                    min_value=2.0, max_value=20.0, value=3.0, step=0.1, format="%.2f",
                    key="s_clear_h",
                    help="Светла висина на типичен кат.",
                )
            with ag2:
                ab_modules_x_spacing = st.number_input(
                    "Растојание на модул (m)",
                    min_value=1.0, max_value=20.0, value=6.0, step=0.5, format="%.2f",
                    key="sx_spacing",
                    help="Оскино растојание меѓу рамите во X-правец.",
                )
                ab_total_h = st.number_input(
                    "Вкупна висина (m)",
                    min_value=2.0, max_value=60.0, value=10.0, step=0.25, format="%.2f",
                    key="s_ridge_h",
                    help="Вкупна висина на објектот до венец/атика.",
                )
                _ab_dim_x = ab_modules_x_count * ab_modules_x_spacing
                st.metric("Вкупна должина X (m)", f"{_ab_dim_x:.1f}")
            st.caption(
                f"Габарит: **{_ab_dim_x:.1f} m × {ab_span_y:.1f} m**  |  "
                f"Св. висина: **{ab_clear_h:.2f} m**  |  "
                f"Вкупна висина: **{ab_total_h:.2f} m**"
            )

        st.divider()

        for i, lam in enumerate(st.session_state.lamellas):
            with st.expander(f"{lam['name']}  ·  {lam['floors']}", expanded=(i == 0)):
                c_n, c_x = st.columns([4, 1])
                with c_n:
                    if is_multi_lamella:
                        st.session_state.lamellas[i]["name"] = st.text_input(
                            "Назив", lam["name"], key=f"ln_{i}")
                    else:
                        st.session_state.lamellas[i]["name"] = "Објектот"
                        st.caption("Самостоен објект — називот е автоматски.")
                with c_x:
                    st.write(""); st.write("")
                    if st.button("✕", key=f"del_{i}",
                                 disabled=(not is_multi_lamella) or
                                          len(st.session_state.lamellas) == 1):
                        remove_lamella(i); st.rerun()

                st.session_state.lamellas[i]["floors"] = st.text_input(
                    "Катност", lam["floors"], key=f"lf_{i}")
                st.session_state.lamellas[i]["system_type"] = st.text_input(
                    "Конструктивен систем",
                    lam.get("system_type", "АБ Скелетен систем"),
                    key=f"lst_{i}")

                st.markdown("**Темелење**")
                ca, cb = st.columns(2)
                with ca:
                    idx = (TEMELENJE_OPTIONS.index(lam["foundation_type"])
                           if lam["foundation_type"] in TEMELENJE_OPTIONS else 0)
                    st.session_state.lamellas[i]["foundation_type"] = st.selectbox(
                        "Тип", TEMELENJE_OPTIONS, index=idx, key=f"lft_{i}")
                with cb:
                    st.session_state.lamellas[i]["soil_capacity"] = st.text_input(
                        "Носивост тло (kN/m²)", lam.get("soil_capacity", "200"),
                        key=f"lsc_{i}")
                    if i == 0:
                        _ai_badge("lsc_0")
                try:
                    if float(lam.get("soil_capacity", "200")) < 120:
                        st.warning(
                            f"Носивост {lam.get('soil_capacity')} kN/m² < 120 kN/m² — "
                            "размислете за темелна плоча наместо самци/греди.", icon="⚠️")
                except (ValueError, TypeError):
                    pass

                st.session_state.lamellas[i]["foundation_dims"] = st.text_input(
                    "Димензии на темели", lam.get("foundation_dims", ""),
                    key=f"lfd_{i}")

                st.markdown("**Конструктивни елементи**")
                cc, cd = st.columns(2)
                with cc:
                    st.session_state.lamellas[i]["columns"] = st.text_input(
                        "Столбови", lam.get("columns", ""), key=f"lcol_{i}")
                    if i == 0:
                        _ai_badge("lcol_0")
                    st.session_state.lamellas[i]["beams"] = st.text_input(
                        "Греди", lam.get("beams", ""), key=f"lbm_{i}")
                    if i == 0:
                        _ai_badge("lbm_0")
                with cd:
                    st.session_state.lamellas[i]["slabs"] = st.text_input(
                        "Плочи (дебелина)", lam.get("slabs", ""), key=f"lsl_{i}")
                    st.session_state.lamellas[i]["walls_thickness"] = st.text_input(
                        "Масивни ѕидови (дебелина cm)",
                        lam.get("walls_thickness", "20"),
                        key=f"lwt_{i}",
                        help="Тухлени/камени масивни ѕидови — не АБ.",
                    )
                    st.session_state.lamellas[i]["platna"] = st.text_input(
                        "АБ платна / ѕидови (дебелина cm)",
                        lam.get("platna", ""),
                        key=f"lpl_{i}",
                        help="Армирано-бетонски ѕидови-платна (shear walls).",
                    )

                st.divider()

                # ── Copy from another lamella ─────────────────────────
                if is_multi_lamella and len(st.session_state.lamellas) > 1:
                    _other_idxs  = [j for j in range(len(st.session_state.lamellas)) if j != i]
                    _other_names = [st.session_state.lamellas[j]["name"] for j in _other_idxs]
                    _cc1, _cc2 = st.columns([3, 1])
                    with _cc1:
                        _copy_src_name = st.selectbox(
                            "Копирај поставки од:", _other_names,
                            key=f"copy_src_{i}",
                            help="Ги копира: конструктивен систем, темелење, носивост тло, пресеци.",
                        )
                    with _cc2:
                        st.write("")   # vertical alignment spacer
                        if st.button("↩ Копирај", key=f"copy_btn_{i}", use_container_width=True):
                            _src_idx = _other_idxs[_other_names.index(_copy_src_name)]
                            copy_lamella_settings(i, _src_idx)
                            st.toast(f"Поставките копирани од '{_copy_src_name}'.", icon="✅")
                            st.rerun()

                if st.button("💾 Зачувај промени", key=f"save_lam_{i}",
                             use_container_width=True, type="primary"):
                    name = st.session_state.lamellas[i]['name']
                    st.toast(f"Ламелата '{name}' е зачувана.", icon="✅")

        if is_multi_lamella:
            if st.button("＋ Додај ламела", use_container_width=True):
                add_lamella(); st.rerun()

    # ── Tab 3: Инженеринг ────────────────────────────────────────────
    with tab3:
        # ── Active lamella selector ──────────────────────────────────
        _lam_names = [l["name"] for l in st.session_state.lamellas]
        if len(st.session_state.lamellas) > 1:
            _active_lam_idx = st.selectbox(
                "Инженеринг за ламела:",
                range(len(_lam_names)),
                format_func=lambda x: _lam_names[x],
                key="active_lam_idx",
            )
        else:
            _active_lam_idx = 0
            if "active_lam_idx" not in st.session_state:
                st.session_state["active_lam_idx"] = 0
        _active_lam_name = _lam_names[_active_lam_idx]
        st.caption(f"Активна ламела: **{_active_lam_name}**  ·  Чекори важат за оваа ламела.")
        st.divider()

        # ── Accordion state ──────────────────────────────────────────
        _ENG_SECS = [
            "Материјали", "Заштитен слој", "Сеизмички параметри",
            "Надворешни товари", "Земјени работи", "Уредување на терен",
            "АБ Конструкција", "Кровна конструкција", "Софтвер за статика",
            "Преглед",
        ]
        _ENG_SHORT = ["Мат", "Заш", "Сеиз", "Тов", "Зем", "Тер", "АБ", "Кров", "Софт", "✓"]
        if "active_section" not in st.session_state:
            st.session_state["active_section"] = _ENG_SECS[0]
        _cur = st.session_state.get("active_section", _ENG_SECS[0])
        if _cur not in _ENG_SECS:
            _cur = _ENG_SECS[0]
        _cur_idx = _ENG_SECS.index(_cur)

        st.progress(
            (_cur_idx + 1) / len(_ENG_SECS),
            text=f"Чекор {_cur_idx + 1}/{len(_ENG_SECS)}: **{_cur}**",
        )

        # ── Step navigator pills ─────────────────────────────────────────
        _nav_cols = st.columns(len(_ENG_SECS))
        for _ni, (_ns, _nl) in enumerate(zip(_ENG_SECS, _ENG_SHORT)):
            with _nav_cols[_ni]:
                if st.button(
                    _nl,
                    key=f"nav_{_ni}",
                    help=_ns,
                    use_container_width=True,
                    type="primary" if _ns == _cur else "secondary",
                ):
                    st.session_state["active_section"] = _ns
                    st.rerun()

        # ── CSS: hide collapsed expanders so only the active step shows ──
        st.markdown(
            """<style>
            /* Wizard mode: hide all collapsed expanders in the Engineering tab */
            section[data-testid="stSidebar"] details:not([open]) { display: none !important; }
            </style>""",
            unsafe_allow_html=True,
        )

        def _adv(sec_name):
            i = _ENG_SECS.index(sec_name)
            nxt = _ENG_SECS[i + 1] if i + 1 < len(_ENG_SECS) else sec_name
            st.session_state["active_section"] = nxt
            if nxt != sec_name:
                st.toast(f"✅ {sec_name} зачуван. Следно: {nxt}", icon="➡️")
            else:
                st.toast("✅ Сите секции се завршени!", icon="🎉")
            st.rerun()

        def _exp(name, n):
            return st.expander(f"{n}. {name}", expanded=(_cur == name))

        def _save_btn(key, sec_name):
            _is_last = sec_name == _ENG_SECS[-1]
            _label = "💾 Зачувај" if _is_last else "Зачувај и продолжи →"
            _idx_local = _ENG_SECS.index(sec_name)
            _bc1, _bc2 = st.columns([1, 3])
            with _bc1:
                if _idx_local > 0:
                    if st.button("← Назад", key=f"back_{key}"):
                        st.session_state["active_section"] = _ENG_SECS[_idx_local - 1]
                        st.rerun()
            with _bc2:
                if st.button(_label, key=f"adv_{key}", type="primary",
                             use_container_width=True):
                    _adv(sec_name)

        # ── 1. Материјали ────────────────────────────────────────
        with _exp("Материјали", 1):
            beton = st.selectbox(
                "Класа на бетон (носечка конструкција)",
                norm_cfg["beton"],
                index=norm_cfg["beton"].index(norm_cfg["beton_def"]),
                key="beton",
            )
            _ai_badge("beton")
            beton_podloga = st.selectbox(
                "Класа на бетон (подложен слој)",
                norm_cfg["beton_pod"],
                index=norm_cfg["beton_pod"].index(norm_cfg["beton_p_def"]),
                key="beton_pod",
            )
            armatura = st.selectbox(
                "Вид на арматура",
                norm_cfg["armatura"],
                index=norm_cfg["armatura"].index(norm_cfg["arm_def"]),
                key="armatura",
            )
            _ai_badge("armatura")
            sloj_podloga = st.number_input(
                "Дебелина на подложен слој (см)",
                min_value=5.0, max_value=30.0, value=10.0, step=0.5, format="%.1f",
                key="sloj",
            )
            _save_btn("mat", "Материјали")

        # ── 2. Заштитен слој ─────────────────────────────────────
        with _exp("Заштитен слој", 2):
            prot_defs = norm_cfg["prot_defs"]
            _pu = norm_cfg["prot_unit"]
            cp1, cp2, cp3 = st.columns(3)
            with cp1:
                prot_ploca  = st.text_input(f"Плочи ({_pu})",            prot_defs[0], key="pp")
            with cp2:
                prot_gr_stb = st.text_input(f"Греди / столбови ({_pu})", prot_defs[1], key="pgs")
            with cp3:
                prot_temel  = st.text_input(f"Темели ({_pu})",            prot_defs[2], key="pt")
            _save_btn("prot", "Заштитен слој")

        # ── 3. Сеизмички параметри ───────────────────────────────
        with _exp("Сеизмички параметри", 3):

            if norm == "ПБАБ 87":
                # ── ПБАБ 87 / ПИОВС'81 path ──────────────────────────
                seizmicka_zona = st.selectbox(
                    "Сеизмичка зона (МЦС скала)", SEIZMA_OPTIONS,
                    index=SEIZMA_OPTIONS.index("VIII степен"), key="zona",
                )
                category_object = st.selectbox(
                    "Категорија на објект", CATEGORY_OPTIONS,
                    index=CATEGORY_OPTIONS.index("III категорија"), key="cat",
                    help="I=мошне важни (Ko=1.4), II=важни (Ko=1.2), III=вообичаени (Ko=1.0), IV=помалку важни (Ko=0.8)",
                )
                auto_ks_val = KS_AUTO[seizmicka_zona]
                use_auto_ks = st.checkbox(
                    f"Автоматски Ks = {auto_ks_val:.3f}", value=True, key="auto_ks",
                    help="Пресметано според сеизмичката зона (МЦС скала / ПИОВС'81)",
                )
                auto_ko_val = KO_AUTO[category_object]
                use_auto_ko = st.checkbox(
                    f"Автоматски Ko = {auto_ko_val:.2f}", value=True, key="auto_ko",
                    help="Изведено од категоријата на објектот (ПИОВС'81)",
                )
                cs1, cs2, cs3, cs4 = st.columns(4)
                with cs1:
                    Ks = st.number_input("Ks", min_value=0.0, max_value=1.0,
                                         value=auto_ks_val, step=0.005, format="%.3f",
                                         key="Ks", disabled=use_auto_ks)
                    if use_auto_ks:
                        Ks = auto_ks_val
                with cs2:
                    Ko = st.number_input("Ko", min_value=0.1, max_value=5.0,
                                         value=auto_ko_val, step=0.05, format="%.2f",
                                         key="Ko", disabled=use_auto_ko)
                    if use_auto_ko:
                        Ko = auto_ko_val
                with cs3:
                    Kd = st.number_input("Kd", min_value=0.5, max_value=3.0,
                                         value=1.00, step=0.05, format="%.2f", key="Kd",
                                         help="Коефициент на динамичност (ПИОВС'81)")
                with cs4:
                    Kp = st.number_input("Kp", min_value=0.1, max_value=3.0,
                                         value=1.00, step=0.05, format="%.2f", key="Kp",
                                         help="Коефициент на пригушување")
                # EC8 fallback values (not shown, but keep data assembly consistent)
                ec8_zone_key     = list(EC8_ZONES_MK)[0]
                ec8_ag           = EC8_ZONES_MK[ec8_zone_key]
                ec8_ground_key   = list(EC8_GROUND)[0]
                ec8_imp_key      = "II — Обични (станбени, деловни)"
                ec8_gamma_I      = 1.0
                ec8_q            = 3.0
                ec8_agd          = ec8_gamma_I * ec8_ag

            else:
                # ── EC8 / MKC EN 1998-1 path ─────────────────────────
                st.caption("MKC EN 1998-1 — Македонски национален анекс")

                ec8_zone_opts = list(EC8_ZONES_MK.keys())
                ec8_zone_key = st.selectbox(
                    "Сеизмичка зона — град/регион",
                    ec8_zone_opts, key="ec8_zone",
                )
                ec8_ag = EC8_ZONES_MK[ec8_zone_key]

                ec8_ground_opts = list(EC8_GROUND.keys())
                ec8_ground_key = st.selectbox(
                    "Тип на тло (Ground Type)",
                    ec8_ground_opts, key="ec8_ground",
                    help="EC8 Табела 3.1 — определува S, TB, TC, TD",
                )
                _gc = EC8_GROUND[ec8_ground_key]

                ec8_imp_opts = list(EC8_IMPORTANCE.keys())
                ec8_imp_key = st.selectbox(
                    "Класа на важност (Importance Class)",
                    ec8_imp_opts,
                    index=1,   # default: Class II
                    key="ec8_imp",
                    help="EC8 Табела 4.3 — γI фактор на важност",
                )
                ec8_gamma_I = EC8_IMPORTANCE[ec8_imp_key]

                ec8_q = st.number_input(
                    "Фактор на однесување q",
                    min_value=1.0, max_value=8.0, value=3.0, step=0.25, format="%.2f",
                    key="ec8_q",
                    help="DCM: q ≈ 3.0–3.9  |  DCH: q ≈ 4.0–5.85  |  Нееластичен: q = 1.5",
                )

                # Live display: agd = γI × ag
                ec8_agd = ec8_gamma_I * ec8_ag
                _agd_cols = st.columns(4)
                _agd_cols[0].metric("ag [g]",    f"{ec8_ag:.2f}")
                _agd_cols[1].metric("γI",         f"{ec8_gamma_I:.1f}")
                _agd_cols[2].metric("agd = γI·ag", f"{ec8_agd:.3f} g")
                _agd_cols[3].metric("S (тло)",    f"{_gc['S']:.2f}")
                st.caption(
                    f"Спектрални периоди: TB={_gc['TB']} s · TC={_gc['TC']} s · TD={_gc['TD']} s"
                )
                st.info(
                    f"Проектно забрзување: **agd = {ec8_gamma_I:.1f} × {ec8_ag:.2f}g = {ec8_agd:.3f}g**  "
                    f"({ec8_zone_key})",
                    icon="⚡",
                )

                # ПБАБ fallback values for data assembly consistency
                seizmicka_zona  = "VIII степен"
                category_object = "III категорија"
                Ks = ec8_agd;  Ko = ec8_gamma_I;  Kd = 1.0;  Kp = 1.0

            # ── Position library integration ───────────────────────────
            _lib_pos = st.session_state.get("load_positions", [])
            if _lib_pos:
                _pos_opts  = ["— рачно —"] + [
                    f"{p['pos_id']} — {p['name']}" for p in _lib_pos
                ]
                _pos_sel = st.selectbox(
                    "Импортирај G+ψ₀Q од позиција (Библиотека на товари):",
                    _pos_opts, key="seism_pos_src",
                    help="Избери позиција за да ја видиш сеизмичката маса (G + ψ₀·Q) изразена per m².",
                )
                if _pos_sel != "— рачно —":
                    _sel_idx  = _pos_opts.index(_pos_sel) - 1
                    _sel_pos  = _lib_pos[_sel_idx]
                    _g_s, _   = _pos_calc(_sel_pos)
                    _g_s     += _sel_pos.get("extra_custom", 0.0)
                    _ψ_s      = _LIB_QK.get(_sel_pos["category"], _LIB_QK["A"])["psi0"]
                    _q_s      = _LIB_QK.get(_sel_pos["category"], _LIB_QK["A"])["qk"]
                    _w_seism  = round(_g_s + _ψ_s * _q_s, 3)
                    st.info(
                        f"**{_pos_sel}** → "
                        f"Gk = {_g_s:.3f} kN/m²  |  "
                        f"Qk = {_q_s:.1f} kN/m²  |  "
                        f"G + ψ₀·Q = **{_w_seism:.3f} kN/m²**  (ψ₀ = {_ψ_s})",
                        icon="📐",
                    )

            # ── Common to both norms: periods, displacements ──────────
            csp1, csp2 = st.columns(2)
            with csp1:
                total_seismic_percent = st.number_input(
                    "Сеизмичка сила (% од тежина)",
                    min_value=0.5, max_value=30.0, value=5.0, step=0.5, format="%.1f",
                    key="seismic_pct",
                    help="Вкупна базна сеизмичка сила изразена во % од тежината на конструкцијата.",
                )
            with csp2:
                _snow_pct_def = 100 if norm == "ПБАБ 87" else 30
                snow_participation = st.number_input(
                    "Учество на снег во маса (%)",
                    min_value=0, max_value=100, value=_snow_pct_def, step=5,
                    key="snow_pct",
                    help="ПИОВС'81: 100%  |  EC8 Macedonian NA: 20–50%.",
                )
            st.markdown("**Сопствени периоди на осцилирање**")
            cp1, cp2 = st.columns(2)
            with cp1:
                period_x = st.number_input(
                    "Tx (s) — Х правец",
                    min_value=0.05, max_value=5.0, value=0.30, step=0.01, format="%.2f",
                    key="period_x",
                    help="Прв сопствен период на осцилирање во базниот правец X.",
                )
            with cp2:
                period_y = st.number_input(
                    "Ty (s) — Y правец",
                    min_value=0.05, max_value=5.0, value=0.30, step=0.01, format="%.2f",
                    key="period_y",
                    help="Прв сопствен период на осцилирање во базниот правец Y.",
                )
            _ai_badge("period_x"); _ai_badge("period_y")
            import re as _re
            _all_floors = [l.get("floors", "") for l in st.session_state.lamellas]
            _max_nums   = max(
                (sum(int(n) for n in _re.findall(r'\d+', f)) for f in _all_floors if f),
                default=0
            )
            if (period_x > 0.8 or period_y > 0.8) and _max_nums <= 3:
                st.warning(
                    f"Период {'Tx' if period_x > 0.8 else 'Ty'} > 0.8 s за објект со катност "
                    f"≤ П+2 — конструкцијата е можеби премногу флексибилна за таа висина. "
                    "Проверете ја крутоста на системот.", icon="⚠️"
                )
            st.markdown("**Деформациска контрола (H/600)**")
            st.info(
                "Внесете ги поместувањата во **mm**. "
                "Ако Tower прикажува cm → множете ×10; ако прикажува m → множете ×1000.",
                icon="ℹ️",
            )
            cd_h, cd_x, cd_y = st.columns(3)
            with cd_h:
                total_height_h = st.number_input(
                    "Вкупна висина H (m)",
                    min_value=2.0, max_value=150.0, value=8.0, step=0.5, format="%.1f",
                    key="total_height_h",
                    help="Вкупна висина на објектот (m). Се користи за пресметка на d_doz = H/600.",
                )
            with cd_x:
                max_displacement_x = st.number_input(
                    "dx,max (mm) — Sx",
                    min_value=0.01, max_value=999.0, value=5.0, step=0.1, format="%.2f",
                    key="max_disp_x",
                    help="Максимално поместување во X правец од сеизмичкото дејство Sx. ЕДИНИЦА: mm!",
                )
            with cd_y:
                max_displacement_y = st.number_input(
                    "dy,max (mm) — Sy",
                    min_value=0.01, max_value=999.0, value=5.0, step=0.1, format="%.2f",
                    key="max_disp_y",
                    help="Максимално поместување во Y правец од сеизмичкото дејство Sy. ЕДИНИЦА: mm!",
                )
            _ai_badge("max_disp_x"); _ai_badge("max_disp_y")
            _d_doz = total_height_h * 1000.0 / 600.0
            st.caption(
                f"Дозволено поместување: d_doz = H / 600 = "
                f"{total_height_h:.1f} m × 1000 / 600 = **{_d_doz:.1f} mm**"
            )
            _disp_exceeded = []
            if max_displacement_x > _d_doz:
                _disp_exceeded.append(f"dx = {max_displacement_x:.2f} mm > {_d_doz:.1f} mm")
            if max_displacement_y > _d_doz:
                _disp_exceeded.append(f"dy = {max_displacement_y:.2f} mm > {_d_doz:.1f} mm")
            if _disp_exceeded:
                st.warning(
                    "Поместувањата го надминуваат дозволеното H/600 = "
                    f"{_d_doz:.1f} mm: {', '.join(_disp_exceeded)}. "
                    "Разгледајте зголемување на крутоста на системот!", icon="⚠️",
                )
            else:
                st.success(f"Поместувањата се во рамките на d_doz = {_d_doz:.1f} mm ✓", icon="✅")
            _save_btn("seiz", "Сеизмички параметри")

        # ── 4. Надворешни товари ─────────────────────────────────
        with _exp("Надворешни товари", 4):
            ct1, ct2, ct3 = st.columns(3)
            with ct1:
                sneg  = st.number_input("Снег (kN/m²)",  min_value=0.0, max_value=5.0,
                                        value=0.75, step=0.05, format="%.2f", key="sneg")
            with ct2:
                veter = st.number_input("Ветер (kN/m²)", min_value=0.0, max_value=5.0,
                                        value=0.40, step=0.05, format="%.2f", key="veter")
            with ct3:
                live_load = st.number_input(
                    "Корисен товар p (kN/m²)",
                    min_value=0.5, max_value=20.0, value=2.0, step=0.5, format="%.1f",
                    key="live_load",
                    help="Интензитет на корисниот товар согласно намената на просторот.",
                )
            _save_btn("loads", "Надворешни товари")

        # ── 5. Земјени работи ────────────────────────────────────
        with _exp("Земјени работи", 5):
            humus_depth = st.number_input(
                "Дехумусирање — дебелина (cm)",
                min_value=10.0, max_value=100.0, value=40.0, step=5.0, format="%.0f",
                key="hd",
            )
            buffer_thickness = st.number_input(
                "Тампонски слој дробен камен (cm)",
                min_value=20.0, max_value=300.0, value=100.0, step=5.0, format="%.0f",
                key="bt",
            )
            _tl_col, _tc_col = st.columns(2)
            with _tl_col:
                tampon_layers = st.number_input(
                    "Број на слоеви тампон",
                    min_value=1, max_value=10, value=2, step=1,
                    key="tampon_layers",
                    help="Во колку слоеви се поставува и набива тампонот.",
                )
            with _tc_col:
                tampon_compaction = st.text_input(
                    "Мин. степен на збиеност", value="95%", key="tampon_comp",
                    help='Минимален Proctorов степен на збиеност. Пр: "95%", "97%"',
                )
            if tampon_layers > 0:
                _layer_t = buffer_thickness / tampon_layers
                st.caption(
                    f"Дебелина на 1 слој: {buffer_thickness:.0f} cm ÷ {int(tampon_layers)} = **{_layer_t:.1f} cm**"
                )
            ms_value = st.number_input(
                "Модул на стисливост Ms (MPa)",
                min_value=10.0, max_value=200.0, value=60.0, step=5.0, format="%.0f",
                key="ms",
            )
            pit_protection_required = st.checkbox(
                "Потребен Проект за заштита на градежна јама",
                value=False, key="pit_prot",
                help="Ако е штиклирано, во секција 3.1 автоматски се додава обврска за Проект за заштита.",
            )
            _lean_opts = norm_cfg["beton_pod"]
            _lean_def  = norm_cfg["lean_def"]
            _lean_idx  = (_lean_opts.index(_lean_def) if _lean_def in _lean_opts else 0)
            lean_concrete_class = st.selectbox(
                "Мршав бетон — класа", _lean_opts, index=_lean_idx, key="lcc",
            )
            lean_concrete_thick = st.number_input(
                "Подложен бетон — дебелина (cm)",
                min_value=5.0, max_value=30.0, value=10.0, step=1.0, format="%.0f",
                key="lct",
            )
            _save_btn("soil", "Земјени работи")

        # ── 6. Уредување на терен ────────────────────────────────
        with _exp("Уредување на терен", 6):
            has_basement = st.checkbox(
                "Објектот има подрум / подземни нивоа", value=True, key="has_basement",
                help="Ако е штиклирано, во секцијата 7 се генерира текст за дренажен систем.",
            )
            hydro_protection_material = st.selectbox(
                "Материјал за механичка заштита на хидроизолација",
                ["чепчеста мембрана", "термоизолација (XPS)", "заштитна штица (HC)"],
                key="hydro_mat",
            )
            has_groundwater = st.checkbox(
                "Присуство на подземни води над нивото на темелење",
                value=False, key="has_groundwater",
                help="Ако е штиклирано, се активираат технички мерки за заштита од подземни води.",
            )
            if has_groundwater:
                needs_drainage = st.checkbox(
                    "Дали се изведува дренажа?", value=True, key="needs_drainage")
                if needs_drainage:
                    cd1, cd2 = st.columns(2)
                    with cd1:
                        drainage_pipe_type = st.text_input(
                            "Тип на дренажна цевка", value="PVC DN 100", key="drain_pipe")
                        gravel_fraction = st.text_input(
                            "Фракција на чакал (mm)", value="16-32", key="gravel_frac")
                    with cd2:
                        drainage_slope = st.number_input(
                            "Пад на дренажата (%)",
                            min_value=0.5, max_value=10.0, value=1.0, step=0.5, format="%.1f",
                            key="drain_slope")
                        geotextile_weight = st.number_input(
                            "Геотекстил (g/m²)",
                            min_value=100.0, max_value=500.0, value=150.0, step=25.0, format="%.0f",
                            key="geotext_w",
                            help="Препорачана вредност: мин. 150–200 g/m².")
                else:
                    drainage_pipe_type = "PVC DN 100"; drainage_slope = 1.0
                    gravel_fraction = "16-32"; geotextile_weight = 150.0
                concrete_additives = st.checkbox(
                    "Додавање адитиви за водонепропусност (бела када)?",
                    value=False, key="concrete_additives",
                    help="Кристализатори, пластификатори или слични адитиви за WU бетон.",
                )
                if concrete_additives:
                    additive_type = st.text_input(
                        "Тип на адитив", value="кристализатори", key="additive_type",
                        help='Пр: „кристализатори", „пластификатори за VDP", „Xypex Admix"',
                    )
                else:
                    additive_type = "кристализатори"
                extra_waterproof_systems = st.multiselect(
                    "Дополнителни системи за водоизолација",
                    options=[
                        "Бентонитни ленти на работни споеви", "PVC вотер-стоп ленти",
                        "Битуменска самолеплива изолација", "Епоксидни премази",
                    ],
                    key="extra_gw_systems",
                )
                if not needs_drainage and not concrete_additives:
                    st.error(
                        "ВНИМАНИЕ: Мора да дефинирате систем за заштита од вода! "
                        "Изберете дренажа, адитиви за бетон, или комбинација.", icon="🚨",
                    )
            else:
                needs_drainage = True; drainage_pipe_type = "PVC DN 100"
                drainage_slope = 1.0; gravel_fraction = "16-32"; geotextile_weight = 150.0
                concrete_additives = False; additive_type = "кристализатори"
                extra_waterproof_systems = []
            st.markdown("**Засип и набивање**")
            backfill_material = st.text_input(
                "Материјал за засип", value="песочно-чакалест материјал", key="backfill_mat",
            )
            cb1, cb2 = st.columns(2)
            with cb1:
                layer_thickness = st.number_input(
                    "Дебелина на слој (cm)",
                    min_value=10.0, max_value=60.0, value=30.0, step=5.0, format="%.0f",
                    key="layer_thick",
                )
            with cb2:
                ms_backfill = st.number_input(
                    "Ms засип (MPa)",
                    min_value=10.0, max_value=100.0, value=30.0, step=5.0, format="%.0f",
                    key="ms_backfill",
                    help="Потребен модул на збиеност на засипниот материјал.",
                )
            _save_btn("terr", "Уредување на терен")

        # ── 7. АБ Конструкција ───────────────────────────────────
        with _exp("АБ Конструкција", 7):
            _fc_opts = norm_cfg["beton"]
            _fc_def  = norm_cfg["beton_def"]
            foundation_concrete = st.selectbox(
                "Бетон за темели", _fc_opts, index=_fc_opts.index(_fc_def), key="fc",
                help="Класа на бетон за темелните елементи.",
            )
            slab_thickness_ab = st.number_input(
                "Дебелина на меѓукатна плоча (cm)",
                min_value=8.0, max_value=40.0, value=16.0, step=1.0, format="%.0f",
                key="slab_ab",
                help="Типична дебелина на меѓукатната плоча за текстуалниот опис.",
            )
            stair_slab_thickness = st.number_input(
                "Дебелина на скална плоча (cm)",
                min_value=8.0, max_value=30.0, value=15.0, step=1.0, format="%.0f",
                key="stair_t",
                help="Дебелина на косата плоча на АБ скалите.",
            )
            _save_btn("ab", "АБ Конструкција")

        # ── 8. Кровна конструкција ───────────────────────────────
        with _exp("Кровна конструкција", 8):
            roof_type = st.selectbox(
                "Тип на кров",
                ["Кос дрвен кров", "Рамен кров", "Челична конструкција"],
                key="roof_type",
            )
            if roof_type == "Кос дрвен кров":
                rw1, rw2 = st.columns(2)
                with rw1:
                    roof_rafter_dims = st.text_input(
                        "Димензии на рогови (cm)", "10/12", key="rafter_dims")
                    roof_post_dims = st.text_input(
                        "Димензии на столбови (cm)", "12/12", key="roof_post")
                    anchor_rebar = st.text_input(
                        "Анкери — дијаметар", "Ø12", key="anchor_rebar")
                with rw2:
                    rafter_spacing = st.number_input(
                        "Растојание меѓу рогови (cm)",
                        min_value=40.0, max_value=100.0, value=90.0, step=5.0, format="%.0f",
                        key="rafter_spacing")
                    anchor_spacing = st.number_input(
                        "Растојание на анкери (cm)",
                        min_value=30.0, max_value=200.0, value=100.0, step=10.0, format="%.0f",
                        key="anchor_spacing")
                flat_roof_type = "непрооден"; roof_thermal_insulation = "XPS 10cm"
                roof_hydro_material = "ТПО мембрана"; steel_roof_profiles = "IPE 200"
                steel_purlin_dims = "IPE 120"; steel_grade = "S235"
                steel_connection_type = "заварување"; anti_corrosion_fix = "антикорозивна боја"
                roof_cladding_material = "термопанели"
            elif roof_type == "Рамен кров":
                flat_roof_type = st.selectbox(
                    "Тип на рамен кров", ["непрооден", "прооден"], key="flat_roof_type")
                rf1, rf2 = st.columns(2)
                with rf1:
                    roof_thermal_insulation = st.text_input(
                        "Термоизолација", "XPS 10cm", key="roof_therm")
                with rf2:
                    roof_hydro_material = st.text_input(
                        "Хидроизолација", "ТПО мембрана", key="roof_hydro")
                roof_rafter_dims = "10/12"; rafter_spacing = 90.0; roof_post_dims = "12/12"
                anchor_rebar = "Ø12"; anchor_spacing = 100.0
                steel_roof_profiles = "IPE 200"; steel_purlin_dims = "IPE 120"
                steel_grade = "S235"; steel_connection_type = "заварување"
                anti_corrosion_fix = "антикорозивна боја"; roof_cladding_material = "термопанели"
            else:  # Челична конструкција
                rs1, rs2 = st.columns(2)
                with rs1:
                    steel_roof_profiles = st.text_input(
                        "Главни носачи (профили)", "IPE 200", key="steel_profiles",
                        help="Тип и димензија на главните носечки профили.")
                    steel_purlin_dims = st.text_input(
                        "Рожници (профили)", "IPE 120", key="steel_purlins",
                        help="Посебно поле за рожниците.")
                    steel_grade = st.selectbox(
                        "Квалитет на челик", ["S235", "S355"], key="steel_grade")
                with rs2:
                    steel_connection_type = st.selectbox(
                        "Спој", ["заварување", "завртки", "комбинирано"], key="steel_conn")
                    anti_corrosion_fix = st.text_input(
                        "Антикорозивна заштита", "антикорозивна боја", key="anti_corr")
                    roof_cladding_material = st.text_input(
                        "Кровно покривање", "термопанели", key="roof_clad")
                roof_rafter_dims = "10/12"; rafter_spacing = 90.0; roof_post_dims = "12/12"
                anchor_rebar = "Ø12"; anchor_spacing = 100.0
                flat_roof_type = "непрооден"; roof_thermal_insulation = "XPS 10cm"
                roof_hydro_material = "ТПО мембрана"
            _save_btn("roof", "Кровна конструкција")

        # ── 9. Софтвер за статика ────────────────────────────────
        with _exp("Софтвер за статика", 9):
            software = st.selectbox("Програм", SOFTWARE_OPTIONS, index=0, key="sw")
            _save_btn("sw", "Софтвер за статика")

        # ── 10. Преглед (Review & Summary) ──────────────────────
        with _exp("Преглед", 10):
            st.caption("Прегледај ги сите параметри пред да генерираш извештај.")

            _rv1, _rv2 = st.columns(2)

            with _rv1:
                st.markdown("**📋 Проект & Материјали**")
                st.markdown(f"- **Норматив:** {norm}")
                st.markdown(f"- **Конструкција:** {construction_mode}")
                st.markdown(f"- **Бетон (носечки):** `{beton}`")
                st.markdown(f"- **Бетон (подложен):** `{beton_podloga}`")
                st.markdown(f"- **Арматура:** `{armatura}`")
                st.markdown(f"- **Заштитен слој — плочи:** {prot_ploca} {norm_cfg['prot_unit']}")
                if st.button("✏️ Уреди материјали", key="rev_mat"):
                    st.session_state["active_section"] = "Материјали"
                    st.rerun()

                st.divider()
                st.markdown("**🌨️ Надворешни товари**")
                st.markdown(f"- **Снег:** {sneg:.2f} kN/m²")
                st.markdown(f"- **Ветер:** {veter:.2f} kN/m²")
                st.markdown(f"- **Корисен:** {live_load:.1f} kN/m²")
                if st.button("✏️ Уреди товари", key="rev_loads"):
                    st.session_state["active_section"] = "Надворешни товари"
                    st.rerun()

            with _rv2:
                st.markdown("**⚡ Сеизмички параметри**")
                st.markdown(f"- **Зона:** {seizmicka_zona}")
                st.markdown(f"- **Категорија:** {category_object}")
                st.markdown(f"- **Ks:** {Ks:.3f}  |  **Ko:** {Ko:.2f}  |  **Kd:** {Kd:.2f}")
                st.markdown(f"- **Период Tx / Ty:** {period_x:.2f} s / {period_y:.2f} s")
                _d_doz_rv = total_height_h * 1000.0 / 600.0
                _disp_ok = (max_displacement_x <= _d_doz_rv and max_displacement_y <= _d_doz_rv)
                _disp_icon = "✅" if _disp_ok else "⚠️"
                st.markdown(
                    f"- **Поместување dx/dy:** {max_displacement_x:.1f} / "
                    f"{max_displacement_y:.1f} mm {_disp_icon} (d_doz={_d_doz_rv:.1f} mm)"
                )
                if st.button("✏️ Уреди сеизмика", key="rev_seiz"):
                    st.session_state["active_section"] = "Сеизмички параметри"
                    st.rerun()

                st.divider()
                st.markdown("**🏗️ Конструкција & Кров**")
                st.markdown(f"- **Кров:** {roof_type}")
                st.markdown(f"- **Меѓукатна плоча:** {slab_thickness_ab:.0f} cm")
                st.markdown(f"- **Скална плоча:** {stair_slab_thickness:.0f} cm")
                st.markdown(f"- **Програм:** {software}")
                if st.button("✏️ Уреди конструкција", key="rev_ab"):
                    st.session_state["active_section"] = "АБ Конструкција"
                    st.rerun()

            st.divider()

            # ── Validation ───────────────────────────────────────────────
            _missing_rv = []
            if not beton:
                _missing_rv.append("Класа на бетон")
            if not armatura:
                _missing_rv.append("Вид на арматура")
            if seizmicka_zona not in KS_AUTO:
                _missing_rv.append("Сеизмичка зона")
            if not _disp_ok:
                _missing_rv.append(f"Поместување > d_doz ({_d_doz_rv:.1f} mm)")

            if _missing_rv:
                st.error(
                    f"⚠️ Проблеми пред генерирање: {', '.join(_missing_rv)}",
                    icon="🚨",
                )
            else:
                st.success("✅ Сите параметри се валидни. Готово за генерирање.", icon="✅")

            # ── AI Technical Description (rule-based) ────────────────
            st.divider()
            st.markdown("**📝 Технички опис — нацрт (автоматски генериран)**")

            def _gen_tech_desc() -> str:
                """Generate a Macedonian engineering description from wizard selections."""
                _n   = norm
                _cm  = construction_mode
                _bt  = beton
                _ar  = armatura
                _rf  = roof_type

                # ── Seismic paragraph ─────────────────────────────────
                if _n == "Еврокод (EN)":
                    _sz_txt = (
                        f"Проектирањето е извршено согласно MKC EN 1998-1 — Македонски национален анекс. "
                        f"Усвоено проектно забрзување на тлото agd = {ec8_agd:.3f}g "
                        f"({ec8_zone_key}, класа на важност {ec8_imp_key.split('—')[0].strip()}). "
                        f"Тип на тло: {ec8_ground_key.split('—')[0].strip()}, "
                        f"фактор S = {EC8_GROUND[ec8_ground_key]['S']:.2f}. "
                        f"Фактор на однесување q = {ec8_q:.2f}."
                    )
                    _lc_txt = (
                        "Комбинациите на дејства се формирани согласно EN 1990 "
                        "(основна комбинација: 1.35·Gk + 1.50·Qk)."
                    )
                    _norm_ref = "MKC EN 1992-1-1 (Еврокод 2), EN 1998-1"
                else:
                    _sz_txt = (
                        f"Сеизмичката анализа е изведена согласно ПИОВС'81. "
                        f"Сеизмичка зона: {seizmicka_zona}. "
                        f"Усвоен коефициент на сеизмичност Ks = {Ks:.3f}, "
                        f"Ko = {Ko:.2f} ({category_object}), "
                        f"Kd = {Kd:.2f}, Kp = {Kp:.2f}. "
                        f"Вкупната базна сеизмичка сила изнесува {total_seismic_percent:.1f}% "
                        "од тежината на конструкцијата."
                    )
                    _lc_txt = (
                        "Комбинациите на дејства се формирани согласно ПБАБ 87 "
                        "(основна комбинација: 1.4·G + 1.6·Q)."
                    )
                    _norm_ref = "ПБАБ 87, ПИОВС'81"

                # ── Structural system paragraph ───────────────────────
                if "АБ Скелетен" in _cm or "Мешовита" in _cm:
                    _struct_txt = (
                        f"Конструктивниот систем е монолитна армирано-бетонска скелетна конструкција "
                        f"со столбови, греди и меѓукатна плоча, изведена од бетон класа {_bt} "
                        f"и арматура {_ar}. "
                        f"Темелите се изведени со {foundation_type}. "
                        f"Дебелина на меѓукатната плоча: {slab_thickness_ab:.0f} cm. "
                        f"Дебелина на скалната плоча: {stair_slab_thickness:.0f} cm. "
                        f"Кровната конструкција е: {_rf}."
                    )
                elif "Челична" in _cm:
                    _struct_txt = (
                        f"Конструктивниот систем е челична портална рамка. "
                        f"Квалитет на челик: {steel_grade}. "
                        f"Главни носачи: {steel_roof_profiles}, рожници: {steel_purlin_dims}. "
                        f"Спојување: {steel_connection_type}. "
                        f"Антикорозивна заштита: {anti_corrosion_fix}."
                    )
                else:
                    _struct_txt = f"Конструктивен систем: {_cm}."

                # ── Loads paragraph ───────────────────────────────────
                _lib_pos = st.session_state.get("load_positions", [])
                if _lib_pos:
                    _pos_list = ", ".join(
                        f"{p['pos_id']} ({p['name']}, Gk={_pos_calc(p)[0]:.2f} kN/m²)"
                        for p in _lib_pos
                    )
                    _loads_txt = (
                        f"За пресметка на постојаните товари дефинирани се следните позиции: "
                        f"{_pos_list}. "
                        f"Корисниот товар е усвоен согласно EN 1991-1-1 Табела 6.1."
                    )
                else:
                    _loads_txt = (
                        f"За пресметка на постојаните товари земени се тежините на сите "
                        f"слоеви на конструкциите. Снег: {sneg:.2f} kN/m², "
                        f"ветер: {veter:.2f} kN/m², "
                        f"корисен товар: {live_load:.1f} kN/m²."
                    )

                # ── Assemble ──────────────────────────────────────────
                _obj = st.session_state.get("objekt", "Објектот")
                _loc = st.session_state.get("lokacija", "")
                _inv = st.session_state.get("investor", "")
                _lam_desc = (
                    f"Објектот е организиран во {len(st.session_state.lamellas)} "
                    f"{'ламела' if len(st.session_state.lamellas)==1 else 'ламели'}."
                    if len(st.session_state.lamellas) > 1 else ""
                )

                return (
                    f"ТЕХНИЧКИ ОПИС — {_obj}\n"
                    f"{'='*60}\n\n"
                    f"1. ОПШТИ ПОДАТОЦИ\n\n"
                    f"Проектот опфаќа {_obj.lower()}, лоциран на {_loc}. "
                    f"Инвеститор: {_inv}. "
                    f"{_lam_desc}\n"
                    f"Проектирањето е извршено согласно {_norm_ref}.\n\n"
                    f"2. КОНСТРУКТИВЕН СИСТЕМ\n\n"
                    f"{_struct_txt}\n\n"
                    f"3. ОПТОВАРУВАЊА\n\n"
                    f"{_loads_txt}\n"
                    f"{_lc_txt}\n\n"
                    f"4. СЕИЗМИЧКА АНАЛИЗА\n\n"
                    f"{_sz_txt}\n"
                    f"Пресметковни периоди: Tx = {period_x:.2f} s, Ty = {period_y:.2f} s. "
                    f"Максимални поместувања: dx = {max_displacement_x:.1f} mm, "
                    f"dy = {max_displacement_y:.1f} mm "
                    f"(дозволено d_doz = H/600 = {total_height_h*1000/600:.1f} mm).\n\n"
                    f"5. ПРОГРАМ ЗА СТАТИКА\n\n"
                    f"Статичката анализа е изведена со програмот {software}.\n"
                )

            if st.button("🤖 Генерирај технички опис", key="btn_gen_desc"):
                st.session_state["_tech_desc"] = _gen_tech_desc()

            _desc_draft = st.session_state.get(
                "_tech_desc",
                'Кликни "Генерирај технички опис" за да добиеш нацрт.',
            )
            _edited_desc = st.text_area(
                "Нацрт на техничкиот опис (уреди пред извоз):",
                value=_desc_draft,
                height=320,
                key="tech_desc_edit",
            )
            st.session_state["_tech_desc_final"] = _edited_desc

            st.download_button(
                "⬇ Зачувај опис (.txt)",
                data=_edited_desc.encode("utf-8"),
                file_name="tehnicki_opis.txt",
                mime="text/plain",
                key="dl_desc",
            )

            # ── Generate button ──────────────────────────────────────────
            st.divider()
            _gen_disabled = bool(_missing_rv)
            if st.button(
                "🚀 Пресметај и генерирај извештај",
                type="primary",
                use_container_width=True,
                key="btn_gen_review",
                disabled=_gen_disabled,
            ):
                st.session_state["_trigger_generate"] = True
                st.rerun()
            if _gen_disabled:
                st.caption("Поправи ги грешките за да го активираш копчето.")

    # ── Tab 4: Проекти (save / load / delete) ────────────────────────
    with tab4:
        st.subheader("Зачувај проект")
        save_name = st.text_input(
            "Назив за зачувување",
            value=st.session_state.get("objekt", ""),
            key="save_name",
            help="Ако постои проект со ист назив, ќе биде презапишан.",
        )
        if st.button("💾 Зачувај", use_container_width=True, key="btn_save"):
            if not save_name.strip():
                st.warning("Внеси назив за зачувување.")
            else:
                # Read current widget values directly from session_state
                _meta = {
                    "objekt":           st.session_state.get("objekt", ""),
                    "lokacija":         st.session_state.get("lokacija", ""),
                    "investor":         st.session_state.get("investor", ""),
                    "teh_broj":         st.session_state.get("teh_broj", ""),
                    "faza":             st.session_state.get("faza", ""),
                    "datum":            st.session_state.get("datum", ""),
                    "designer_name":    st.session_state.get("d_name", ""),
                    "designer_title":   st.session_state.get("d_title", ""),
                    "designer_license": st.session_state.get("d_lic", ""),
                    "object_purpose":   st.session_state.get("purpose", "станбен"),
                }
                _eng = {
                    "norm":           st.session_state.get("norm", "ПБАБ 87"),
                    "beton":          st.session_state.get("beton", ""),
                    "beton_podloga":  st.session_state.get("beton_pod", ""),
                    "armatura":       st.session_state.get("armatura", ""),
                    "sloj_podloga":   st.session_state.get("sloj", 10.0),
                    "prot_ploca":     st.session_state.get("pp", ""),
                    "prot_gr_stb":    st.session_state.get("pgs", ""),
                    "prot_temel":     st.session_state.get("pt", ""),
                    "seizmicka_zona": st.session_state.get("zona", "VIII степен"),
                    "Ks":             st.session_state.get("Ks", 0.05),
                    "Ko":             st.session_state.get("Ko", 1.0),
                    "Kd":             st.session_state.get("Kd", 1.0),
                    "Kp":             st.session_state.get("Kp", 1.0),
                    "sneg":           st.session_state.get("sneg", 0.75),
                    "veter":          st.session_state.get("veter", 0.40),
                    "software":       st.session_state.get("sw", ""),
                    "category_object":       st.session_state.get("cat", "III категорија"),
                    "total_seismic_percent": st.session_state.get("seismic_pct", 5.0),
                    "snow_participation":    st.session_state.get("snow_pct", 100),
                    "period_x":              st.session_state.get("period_x", 0.30),
                    "period_y":              st.session_state.get("period_y", 0.30),
                    "live_load":             st.session_state.get("live_load", 2.0),
                    "total_height_h":        st.session_state.get("total_height_h", 8.0),
                    "max_displacement_x":    st.session_state.get("max_disp_x", 5.0),
                    "max_displacement_y":    st.session_state.get("max_disp_y", 5.0),
                    "pit_protection_required": st.session_state.get("pit_prot", False),
                    "structure_type":          st.session_state.get("struct_type", "Објект со повеќе ламели"),
                    "has_basement":             st.session_state.get("has_basement", True),
                    "has_groundwater":          st.session_state.get("has_groundwater", False),
                    "needs_drainage":           st.session_state.get("needs_drainage", True),
                    "concrete_additives":       st.session_state.get("concrete_additives", False),
                    "additive_type":            st.session_state.get("additive_type", "кристализатори"),
                    "extra_waterproof_systems": json.dumps(
                        st.session_state.get("extra_gw_systems", []), ensure_ascii=False),
                    "hydro_protection_material": st.session_state.get("hydro_mat", "чепчеста мембрана"),
                    "drainage_pipe_type":       st.session_state.get("drain_pipe", "PVC DN 100"),
                    "drainage_slope":           st.session_state.get("drain_slope", 1.0),
                    "gravel_fraction":          st.session_state.get("gravel_frac", "16-32"),
                    "geotextile_weight":        st.session_state.get("geotext_w", 150.0),
                    "backfill_material":        st.session_state.get("backfill_mat", "песочно-чакалест материјал"),
                    "layer_thickness":          st.session_state.get("layer_thick", 30.0),
                    "ms_backfill":              st.session_state.get("ms_backfill", 30.0),
                    "humus_depth":         st.session_state.get("hd", 40.0),
                    "buffer_thickness":    st.session_state.get("bt", 100.0),
                    "tampon_layers":       st.session_state.get("tampon_layers", 2),
                    "tampon_compaction":   st.session_state.get("tampon_comp", "95%"),
                    "ms_value":            st.session_state.get("ms", 60.0),
                    "lean_concrete_class": st.session_state.get("lcc", "МБ15"),
                    "lean_concrete_thick": st.session_state.get("lct", 10.0),
                    "foundation_concrete":   st.session_state.get("fc", "МБ30"),
                    "slab_thickness_ab":     st.session_state.get("slab_ab", 16.0),
                    "stair_slab_thickness":  st.session_state.get("stair_t", 15.0),
                    "roof_type":               st.session_state.get("roof_type", "Кос дрвен кров"),
                    "roof_rafter_dims":        st.session_state.get("rafter_dims", "10/12"),
                    "rafter_spacing":          st.session_state.get("rafter_spacing", 90.0),
                    "roof_post_dims":          st.session_state.get("roof_post", "12/12"),
                    "anchor_rebar":            st.session_state.get("anchor_rebar", "Ø12"),
                    "anchor_spacing":          st.session_state.get("anchor_spacing", 100.0),
                    "flat_roof_type":          st.session_state.get("flat_roof_type", "непрооден"),
                    "roof_thermal_insulation": st.session_state.get("roof_therm", "XPS 10cm"),
                    "roof_hydro_material":     st.session_state.get("roof_hydro", "ТПО мембрана"),
                    "steel_roof_profiles":     st.session_state.get("steel_profiles", "IPE 200"),
                    "steel_purlin_dims":       st.session_state.get("steel_purlins", "IPE 120"),
                    "steel_grade":             st.session_state.get("steel_grade", "S235"),
                    "steel_connection_type":   st.session_state.get("steel_conn", "заварување"),
                    "anti_corrosion_fix":      st.session_state.get("anti_corr", "антикорозивна боја"),
                    "roof_cladding_material":  st.session_state.get("roof_clad", "термопанели"),
                    # Steel hall
                    "construction_mode":        st.session_state.get("constr_mode", "АБ Скелетен систем"),
                    "steel_modules_x_count":    st.session_state.get("sx_count", 5),
                    "steel_modules_x_spacing":  st.session_state.get("sx_spacing", 6.0),
                    "steel_span_y":             st.session_state.get("sy_span", 14.0),
                    "steel_clear_height":       st.session_state.get("s_clear_h", 5.0),
                    "steel_ridge_height":       st.session_state.get("s_ridge_h", 6.5),
                    "steel_columns_profile":    st.session_state.get("s_col_prof", "HEA 200"),
                    "steel_main_beams":         st.session_state.get("s_main_beams", "IPE 360"),
                    "steel_main_beam_type":     st.session_state.get("s_beam_type", "Полноѕидни (IPE/HEA)"),
                    "steel_purlins":            st.session_state.get("s_purlins", "C160"),
                    "steel_bracing_vert":       st.session_state.get("s_brac_v", "CHS 76.1x4"),
                    "steel_bracing_horiz":      st.session_state.get("s_brac_h", "CHS 60.3x3.2"),
                    "steel_conn_grade":         st.session_state.get("s_grade", "S235"),
                    "steel_anchor_count":       st.session_state.get("s_anch_n", 4),
                    "steel_anchor_diam":        st.session_state.get("s_anch_d", "M24"),
                    "steel_anchor_grade":       st.session_state.get("s_anch_g", "8.8"),
                    "steel_bolt_grade":         st.session_state.get("s_bolt_g", "8.8"),
                    "steel_base_plate":         st.session_state.get("s_base_pl", "400x400x20"),
                    "steel_grout_thick":        st.session_state.get("s_grout", 30.0),
                    "steel_floor_slab_thick":   st.session_state.get("s_fl_thick", 15.0),
                    "steel_floor_mesh":         st.session_state.get("s_fl_mesh", "Q257"),
                    "steel_sandblasting":       st.session_state.get("s_sandbl", "Sa 2.5"),
                    "steel_primer_um":          st.session_state.get("s_primer", 80),
                    "steel_topcoat_um":         st.session_state.get("s_topcoat", 60),
                    "steel_fire_prot":          st.session_state.get("s_fire_prot", "R30"),
                    "steel_fire_material":      st.session_state.get("s_fire_mat", "противпожарен интумесцентен премаз"),
                }
                db.save_project(save_name.strip(), _meta, _eng,
                                st.session_state.lamellas)
                st.success(f"Зачувано: **{save_name.strip()}**")

        st.divider()
        st.subheader("Вчитај / Избриши проект")

        projects = db.list_projects()
        if not projects:
            st.info("Нема зачувани проекти.")
        else:
            proj_labels = {
                p["id"]: f"{p['name']}  ·  {p['saved_at']}"
                for p in projects
            }
            selected_id = st.selectbox(
                "Избери проект",
                options=list(proj_labels.keys()),
                format_func=lambda pid: proj_labels[pid],
                key="sel_project",
            )

            c_load, c_del = st.columns(2)
            with c_load:
                if st.button("📂 Вчитај", use_container_width=True, key="btn_load"):
                    load_project_into_state(selected_id)

            with c_del:
                if st.button("🗑️ Избриши", use_container_width=True,
                             key="btn_del", type="secondary"):
                    db.delete_project(selected_id)
                    st.rerun()

    # ── Tab 5: AI Екстракција ─────────────────────────────────────────
    with tab5:
        st.subheader("AI Екстракција од Tower PDF")
        st.caption(
            "Gemini 1.5 Pro го скенира PDF извештајот и автоматски ги "
            "пополнува полињата: инвеститор, локација, материјали, "
            "сеизмички периоди, поместувања и носивост на тло."
        )

        # ── API Key (secrets.toml → env var → manual fallback) ──────
        _gemini_key = (
            st.secrets.get("GEMINI_API_KEY", "")     # 1. .streamlit/secrets.toml
            or os.environ.get("GEMINI_API_KEY", "")  # 2. environment variable
        )
        if _gemini_key:
            st.success("API клуч вчитан автоматски.", icon="🔑")
        else:
            _gemini_key = st.text_input(              # 3. manual fallback
                "Gemini API Клуч",
                type="password",
                key="gemini_api_key",
                placeholder="AIza...",
                help="Или додај го во .streamlit/secrets.toml",
            )

        # ── PDF Upload — multi-file with per-file lamella mapping ────
        st.markdown("**Прикачи Tower извештаи (PDF)**")
        st.caption("Еден PDF по ламела. Апликацијата ќе ги поврзе вредностите со избраната ламела.")

        _uploaded_pdfs = st.file_uploader(
            "Избери PDF фајлови",
            type=["pdf"],
            key="tower_pdf",
            accept_multiple_files=True,
            help="Radimpex Tower 8/9 — PDF со периоди, поместувања, материјали.",
        )

        # Per-file lamella assignment
        _lam_names_ai  = [l["name"] for l in st.session_state.lamellas]
        _pdf_lam_map: dict[str, int] = {}   # filename → lamella index
        if _uploaded_pdfs:
            st.markdown("**Поврзи секој PDF со ламела:**")
            for _upf in _uploaded_pdfs:
                _used_idxs = list(_pdf_lam_map.values())
                _default   = next(
                    (j for j in range(len(_lam_names_ai)) if j not in _used_idxs),
                    0,
                )
                _col_fn, _col_sel = st.columns([2, 2])
                _col_fn.markdown(f"📄 `{_upf.name}`")
                with _col_sel:
                    _lam_choice = st.selectbox(
                        "Ламела:",
                        range(len(_lam_names_ai)),
                        index=_default,
                        format_func=lambda x: _lam_names_ai[x],
                        key=f"pdf_lam_{_upf.name}",
                        label_visibility="collapsed",
                    )
                _pdf_lam_map[_upf.name] = _lam_choice

        if _gemini_key:
            with st.expander("🔎 Достапни модели за овој клуч", expanded=False):
                _avail, _avail_err = ai_engine.list_available_models(_gemini_key)
                if _avail_err:
                    st.caption(f"ℹ️ {_avail_err}")
                for _mn in _avail:
                    st.caption(f"• {_mn}")

        if st.button(
            "🔍 Екстрахирај со Gemini",
            disabled=not (_uploaded_pdfs and _gemini_key),
            key="btn_extract",
            type="primary",
            use_container_width=True,
        ):
            # Process each uploaded PDF and store results keyed by lamella index
            _all_ai_results: dict[int, dict] = {}
            with st.spinner(f"Gemini анализира {len(_uploaded_pdfs)} фајл(ови)…"):
                for _upf in _uploaded_pdfs:
                    _lam_idx = _pdf_lam_map.get(_upf.name, 0)
                    try:
                        _pdf_bytes = _upf.read()
                        _ai_data   = ai_engine.extract_from_pdf(
                            _pdf_bytes, _gemini_key,
                            hint_lamella=_lam_names_ai[_lam_idx],
                        )
                        _used = _ai_data.pop("_model_used", "—")
                        _all_ai_results[_lam_idx] = _ai_data
                        st.success(
                            f"**{_upf.name}** → {_lam_names_ai[_lam_idx]}  (модел: {_used})",
                            icon="✅",
                        )
                    except ImportError as exc:
                        st.error(str(exc), icon="📦")
                    except (ValueError, RuntimeError) as exc:
                        st.error(f"{_upf.name}: {exc}", icon="⚠️")
                    except Exception as exc:
                        st.error(f"{_upf.name}: {exc}", icon="❌")

            if _all_ai_results:
                # Display results for whichever lamella the user picks
                st.session_state["_ai_all_results"] = _all_ai_results
                # Default: show first processed lamella
                _first_lam = next(iter(_all_ai_results))
                st.session_state["_ai_data"]        = _all_ai_results[_first_lam]
                st.session_state["_ai_active_lam"]  = _first_lam
                st.session_state["_ai_applied"]     = set()
                st.session_state["_ai_verified"]    = set()

        # ── Lamella switcher for multi-result review ─────────────────
        if "_ai_all_results" in st.session_state and len(st.session_state["_ai_all_results"]) > 1:
            _ai_lam_opts = list(st.session_state["_ai_all_results"].keys())
            _ai_lam_sel  = st.selectbox(
                "Прегледај резултати за ламела:",
                _ai_lam_opts,
                format_func=lambda x: _lam_names_ai[x] if x < len(_lam_names_ai) else f"Ламела {x+1}",
                key="ai_lam_sel",
            )
            if _ai_lam_sel != st.session_state.get("_ai_active_lam"):
                st.session_state["_ai_data"]       = st.session_state["_ai_all_results"][_ai_lam_sel]
                st.session_state["_ai_active_lam"] = _ai_lam_sel
                st.session_state["_ai_applied"]    = set()
                st.session_state["_ai_verified"]   = set()
                st.rerun()

        # ── Results panel ────────────────────────────────────────────
        if "_ai_data" in st.session_state:
            _ai_data     = st.session_state["_ai_data"]
            _ai_applied  = st.session_state.get("_ai_applied",  set())
            _ai_verified = st.session_state.get("_ai_verified", set())

            st.divider()
            st.markdown("**Екстрахирани вредности — прегледај и примени:**")

            # (ai_key, label, ss_key)
            _FIELD_ROWS = [
                ("investor",           "Инвеститор",                  "investor"),
                ("location",           "Локација",                    "lokacija"),
                ("object_type",        "Назив на објект",             "objekt"),
                ("beton",              "Класа на бетон",              "beton"),
                ("armatura",           "Арматура",                    "armatura"),
                ("period_x",           "Период Tx (s)",               "period_x"),
                ("period_y",           "Период Ty (s)",               "period_y"),
                ("max_displacement_x", "dx,max (mm)",                 "max_disp_x"),
                ("max_displacement_y", "dy,max (mm)",                 "max_disp_y"),
                ("soil_pressure",      "Носивост тло (kN/m²)",        "lsc_0"),
                ("columns",            "АБ Столбови (пресек)",        "lcol_0"),
                ("beams",              "АБ Греди (пресек)",           "lbm_0"),
                # Steel fields
                ("steel_columns_profile", "🔩 Столбови (профил)",    "s_col_prof"),
                ("steel_main_beams",      "🔩 Главни носачи",         "s_main_beams"),
                ("steel_purlins",         "🔩 Рожници",               "s_purlins"),
                ("steel_span_y",          "🔩 Распон Y (m)",          "sy_span"),
                ("steel_modules_x",       "🔩 Модули X",              None),
            ]

            hdr = st.columns([3, 3, 1, 2])
            hdr[0].markdown("**Поле**")
            hdr[1].markdown("**AI вредност**")
            hdr[2].markdown("**Статус**")
            st.divider()

            for _ai_key, _label, _ss_key in _FIELD_ROWS:
                _val = _ai_data.get(_ai_key)
                if _val is None:
                    continue
                _disp = f"{_val:.3f}" if isinstance(_val, float) else str(_val)
                # Display-only rows (no ss_key to apply to)
                if _ss_key is None:
                    r0, r1, r2, r3 = st.columns([3, 3, 1, 2])
                    r0.write(_label)
                    r1.code(_disp, language=None)
                    r2.write("ℹ️")
                    r3.caption("Само приказ")
                    continue
                _is_applied  = _ss_key in _ai_applied
                _is_verified = _ss_key in _ai_verified

                r0, r1, r2, r3 = st.columns([3, 3, 1, 2])
                r0.write(_label)
                r1.code(_disp, language=None)
                r2.write("✅" if _is_verified else ("🤖" if _is_applied else "⬜"))
                with r3:
                    if _is_verified:
                        st.caption("Потврдено")
                    else:
                        _btn_label = "Повторно примени" if _is_applied else "Примени"
                        if st.button(_btn_label, key=f"_apply1_{_ai_key}",
                                     use_container_width=True):
                            st.session_state["_pending_ai_apply_single"] = (
                                _ai_key, _val,
                                st.session_state.get("norm", "ПБАБ 87"),
                            )
                            st.rerun()

            st.divider()
            c_all, c_clr = st.columns(2)
            with c_all:
                if st.button("✅ Примени сè", key="btn_apply_all",
                             type="primary", use_container_width=True):
                    st.session_state["_pending_ai_apply"] = (
                        _ai_data.copy(),
                        st.session_state.get("norm", "ПБАБ 87"),
                    )
                    st.rerun()
            with c_clr:
                if st.button("🗑️ Исчисти резултати", key="btn_clear_ai",
                             use_container_width=True):
                    for _k in ("_ai_data", "_ai_applied", "_ai_verified"):
                        st.session_state.pop(_k, None)
                    st.rerun()

    # ── Tab 6: Челична конструкција ───────────────────────────────────
    with tab6:
        if not _is_steel:
            st.info(
                "Овој таб е активен кога е избрана **Челична хала/склад** "
                "или **Мешовита конструкција** во главниот прекинувач.",
                icon="ℹ️",
            )
            # Provide default values so DATA ASSEMBLY doesn't fail
            steel_modules_x_count   = 5
            steel_modules_x_spacing = 6.0
            steel_span_y            = 14.0
            steel_clear_height      = 5.0
            steel_ridge_height      = 6.5
            steel_columns_profile   = "HEA 200"
            steel_main_beams        = "IPE 360"
            steel_main_beam_type    = "Полноѕидни (IPE/HEA)"
            steel_purlins           = "C160"
            steel_bracing_vert      = "CHS 76.1x4"
            steel_bracing_horiz     = "CHS 60.3x3.2"
            steel_conn_grade        = "S235"
            steel_anchor_count      = 4
            steel_anchor_diam       = "M24"
            steel_anchor_grade      = "8.8"
            steel_bolt_grade        = "8.8"
            steel_base_plate        = "400x400x20"
            steel_grout_thick       = 30.0
            steel_floor_slab_thick  = 15.0
            steel_floor_mesh        = "Q257"
            steel_sandblasting      = "Sa 2.5"
            steel_primer_um         = 80
            steel_topcoat_um        = 60
            steel_fire_prot         = "R30"
            steel_fire_material     = "противпожарен интумесцентен премаз"
        else:
            st.subheader("Геометрија на хала")
            sg1, sg2 = st.columns(2)
            with sg1:
                steel_modules_x_count = st.number_input(
                    "Број на модули (X-правец)",
                    min_value=1, max_value=30, value=5, step=1,
                    key="sx_count",
                    help="Пр: 5 модули во надолжен правец.",
                )
                steel_span_y = st.number_input(
                    "Распон Y (m) — главни рами",
                    min_value=3.0, max_value=60.0, value=14.0, step=0.5, format="%.1f",
                    key="sy_span",
                    help="Јасен распон меѓу столбовите во попречен правец.",
                )
                steel_clear_height = st.number_input(
                    "Светла висина (m)",
                    min_value=2.0, max_value=20.0, value=5.0, step=0.25, format="%.2f",
                    key="s_clear_h",
                    help="Висина до долниот раб на носачот/гредата.",
                )
            with sg2:
                steel_modules_x_spacing = st.number_input(
                    "Растојание на модул (m)",
                    min_value=3.0, max_value=20.0, value=6.0, step=0.5, format="%.2f",
                    key="sx_spacing",
                    help="Оскино растојание меѓу рамите во X-правец.",
                )
                steel_ridge_height = st.number_input(
                    "Висина до слеме (m)",
                    min_value=3.0, max_value=25.0, value=6.5, step=0.25, format="%.2f",
                    key="s_ridge_h",
                    help="Вкупна висина на хридот до врвот на покривот.",
                )
                # Live dimension summary
                _dim_x = steel_modules_x_count * steel_modules_x_spacing
                st.metric("Вкупна должина X (m)", f"{_dim_x:.1f}")

            st.caption(
                f"Габарит: **{_dim_x:.1f} m × {steel_span_y:.1f} m**  |  "
                f"Св. висина: **{steel_clear_height:.2f} m**  |  "
                f"Слеме: **{steel_ridge_height:.2f} m**"
            )

            st.divider()
            st.subheader("Профили на носечки елементи")
            sp1, sp2 = st.columns(2)
            with sp1:
                steel_columns_profile = st.text_input(
                    "Столбови",
                    value=st.session_state.get("s_col_prof", "HEA 200"),
                    key="s_col_prof",
                    help="Пр: HEA 200, HEB 260, IPE 300",
                )
                steel_main_beam_type = st.selectbox(
                    "Тип на главни носачи",
                    STEEL_BEAM_TYPE_OPTIONS,
                    index=STEEL_BEAM_TYPE_OPTIONS.index(
                        st.session_state.get("s_beam_type", "Полноѕидни (IPE/HEA)")
                    ) if st.session_state.get("s_beam_type", "Полноѕидни (IPE/HEA)") in STEEL_BEAM_TYPE_OPTIONS else 0,
                    key="s_beam_type",
                )
                steel_main_beams = st.text_input(
                    "Главни носачи (профил)",
                    value=st.session_state.get("s_main_beams", "IPE 360"),
                    key="s_main_beams",
                    help="Пр: IPE 400, HEA 300 — или 'Решетка 60x60x4' за фармери.",
                )
            with sp2:
                steel_purlins = st.text_input(
                    "Рожници (Purlins)",
                    value=st.session_state.get("s_purlins", "C160"),
                    key="s_purlins",
                    help="Пр: C160, Z200, HOP 160, IPE 120",
                )
                steel_bracing_vert = st.text_input(
                    "Вертикални спрегови",
                    value=st.session_state.get("s_brac_v", "CHS 76.1x4"),
                    key="s_brac_v",
                    help="Профили на вертикалните крстести спрегови.",
                )
                steel_bracing_horiz = st.text_input(
                    "Хоризонтални спрегови",
                    value=st.session_state.get("s_brac_h", "CHS 60.3x3.2"),
                    key="s_brac_h",
                    help="Профили на хоризонталните покривни спрегови.",
                )

            st.divider()
            st.subheader("Материјал и споеви")
            sm1, sm2 = st.columns(2)
            with sm1:
                steel_conn_grade = st.selectbox(
                    "Квалитет на челик",
                    STEEL_GRADE_HALL_OPTIONS,
                    index=STEEL_GRADE_HALL_OPTIONS.index(
                        st.session_state.get("s_grade", "S235")
                    ) if st.session_state.get("s_grade", "S235") in STEEL_GRADE_HALL_OPTIONS else 0,
                    key="s_grade",
                )
            with sm2:
                st.caption(
                    "Споеви: заварување во работилница (EN 1090) + "
                    "завртки M20 кл. 8.8 на терен."
                )
                st.caption("Контрола на заварените споеви: VT 100% + PT/UT на критични споеви.")

            st.divider()
            st.subheader("Анкерни завртки и лежишни плочи")
            sa1, sa2, sa3 = st.columns(3)
            with sa1:
                steel_anchor_count = st.number_input(
                    "Број анкери / столб",
                    min_value=2, max_value=12, value=4, step=1,
                    key="s_anch_n",
                )
                steel_anchor_diam = st.text_input(
                    "Дијаметар анкер",
                    value=st.session_state.get("s_anch_d", "M24"),
                    key="s_anch_d",
                    help="Пр: M20, M24, M27, M30",
                )
            with sa2:
                steel_anchor_grade = st.text_input(
                    "Квалитет анкер",
                    value=st.session_state.get("s_anch_g", "8.8"),
                    key="s_anch_g",
                    help="Пр: 4.6, 5.6, 8.8",
                )
                steel_bolt_grade = st.text_input(
                    "Квалитет монтажни завртки",
                    value=st.session_state.get("s_bolt_g", "8.8"),
                    key="s_bolt_g",
                    help="Високовредни завртки за монтажни споеви. Пр: 8.8, 10.9",
                )
                steel_base_plate = st.text_input(
                    "Лежишна плоча (mm)",
                    value=st.session_state.get("s_base_pl", "400x400x20"),
                    key="s_base_pl",
                    help="Пр: 400x400x20, 500x500x25",
                )
            with sa3:
                steel_grout_thick = st.number_input(
                    "Подлевање — Grout (mm)",
                    min_value=10.0, max_value=100.0, value=30.0, step=5.0, format="%.0f",
                    key="s_grout",
                    help="Дебелина на слојот на подлевање под лежишната плоча.",
                )

            st.divider()
            st.subheader("Индустриски под")
            sf1, sf2 = st.columns(2)
            with sf1:
                steel_floor_slab_thick = st.number_input(
                    "Дебелина на АБ подна плоча (cm)",
                    min_value=10.0, max_value=30.0, value=15.0, step=1.0, format="%.0f",
                    key="s_fl_thick",
                    help="Типична дебелина: 15–20 cm за индустриски под.",
                )
            with sf2:
                steel_floor_mesh = st.text_input(
                    "Армирачка мрежа",
                    value=st.session_state.get("s_fl_mesh", "Q257"),
                    key="s_fl_mesh",
                    help="Пр: Q257 (257 mm²/m), Q335, Q385",
                )

            st.divider()
            st.subheader("Антикорозивна заштита")
            sc1, sc2, sc3 = st.columns(3)
            with sc1:
                steel_sandblasting = st.text_input(
                    "Пескарење (степен)",
                    value=st.session_state.get("s_sandbl", "Sa 2.5"),
                    key="s_sandbl",
                    help="Степен на чистење согласно ISO 8501: Sa 2, Sa 2.5, Sa 3",
                )
            with sc2:
                steel_primer_um = st.number_input(
                    "Грунд (μm)",
                    min_value=20, max_value=300, value=80, step=10,
                    key="s_primer",
                    help="Дебелина на грунд-слојот (антикорозивен приман премаз).",
                )
                steel_topcoat_um = st.number_input(
                    "Завршен слој (μm)",
                    min_value=20, max_value=300, value=60, step=10,
                    key="s_topcoat",
                    help="Дебелина на финиш-слојот.",
                )
            with sc3:
                st.metric("Вкупна дебелина (μm)", steel_primer_um + steel_topcoat_um)
                st.caption(
                    "Системот за заштита е согласно ISO 12944 "
                    "(C3 — урбана/индустриска средина)."
                )

            st.divider()
            st.subheader("Противпожарна заштита")
            spf1, spf2 = st.columns(2)
            with spf1:
                steel_fire_prot = st.selectbox(
                    "Класа на отпорност",
                    FIRE_PROTECTION_OPTIONS,
                    index=FIRE_PROTECTION_OPTIONS.index(
                        st.session_state.get("s_fire_prot", "R30")
                    ) if st.session_state.get("s_fire_prot", "R30") in FIRE_PROTECTION_OPTIONS else 1,
                    key="s_fire_prot",
                    help="R30 = 30 мин. отпорност; R60 = 60 мин. Согласно EN 1363.",
                )
            with spf2:
                steel_fire_material = st.text_input(
                    "Материјал за ПП заштита",
                    value=st.session_state.get("s_fire_mat", "противпожарен интумесцентен премаз"),
                    key="s_fire_mat",
                    help="Пр: интумесцентен премаз, калциум-силикатни плочи, вермикулит",
                )
            if steel_fire_prot == "Не е потребна":
                st.info(
                    "Без ПП заштита на носечката конструкција. "
                    "Проверете со пожарен инженер дали е потребна согласно Правилникот за пожар.",
                    icon="⚠️",
                )

            st.divider()
            if st.button("💾 Зачувај промени", key="save_steel",
                         use_container_width=True, type="primary"):
                st.toast("Параметрите за челична конструкција се зачувани.", icon="✅")


# ═══════════════════════════════════════════════════════════════════════
#  DATA ASSEMBLY
# ═══════════════════════════════════════════════════════════════════════

meta = {
    "objekt": objekt, "lokacija": lokacija, "investor": investor,
    "teh_broj": teh_broj, "faza": faza, "datum": datum,
    "designer_name": designer_name, "designer_title": designer_title,
    "designer_license": designer_license,
    "object_purpose": object_purpose,
}

# Re-read construction mode so it's available for eng dict and main area
construction_mode = st.session_state.get("constr_mode", "АБ Скелетен систем")
_is_steel = construction_mode in ("Челична хала/склад", "Мешовита конструкција")
_is_ab    = construction_mode in ("АБ Скелетен систем",  "Мешовита конструкција")

eng = {
    "norm":           norm,
    "beton":          beton,
    "beton_podloga":  beton_podloga,
    "armatura":       armatura,
    "sloj_podloga":   sloj_podloga,
    "prot_ploca":     prot_ploca,
    "prot_gr_stb":    prot_gr_stb,
    "prot_temel":     prot_temel,
    "seizmicka_zona": seizmicka_zona,
    "Ks": Ks, "Ko": Ko, "Kd": Kd, "Kp": Kp,
    # EC8 fields (populated only when norm == "Еврокод (EN)", else fallback values)
    "ec8_zone":    ec8_zone_key,
    "ec8_ag":      ec8_ag,
    "ec8_ground":  ec8_ground_key,
    "ec8_gamma_I": ec8_gamma_I,
    "ec8_q":       ec8_q,
    "ec8_agd":     ec8_agd,
    "sneg": sneg, "veter": veter,
    "live_load":           live_load,
    "software":            software,
    "category_object":     category_object,
    "total_seismic_percent": total_seismic_percent,
    "snow_participation":  snow_participation,
    "period_x":            period_x,
    "period_y":            period_y,
    "total_height_h":      total_height_h,
    "max_displacement_x":  max_displacement_x,
    "max_displacement_y":  max_displacement_y,
    "pit_protection_required": pit_protection_required,
    "structure_type":          structure_type,
    "has_basement":             has_basement,
    "has_groundwater":          has_groundwater,
    "needs_drainage":           needs_drainage,
    "concrete_additives":       concrete_additives,
    "additive_type":            additive_type,
    "extra_waterproof_systems": json.dumps(extra_waterproof_systems, ensure_ascii=False),
    "hydro_protection_material": hydro_protection_material,
    "drainage_pipe_type":       drainage_pipe_type,
    "drainage_slope":           drainage_slope,
    "gravel_fraction":          gravel_fraction,
    "geotextile_weight":        geotextile_weight,
    "backfill_material":        backfill_material,
    "layer_thickness":          layer_thickness,
    "ms_backfill":              ms_backfill,
    "humus_depth":         humus_depth,
    "buffer_thickness":    buffer_thickness,
    "tampon_layers":       tampon_layers,
    "tampon_compaction":   tampon_compaction,
    "ms_value":            ms_value,
    "lean_concrete_class": lean_concrete_class,
    "lean_concrete_thick": lean_concrete_thick,
    "foundation_concrete":  foundation_concrete,
    "slab_thickness_ab":    slab_thickness_ab,
    "stair_slab_thickness": stair_slab_thickness,
    "roof_type":                roof_type,
    "roof_rafter_dims":         roof_rafter_dims,
    "rafter_spacing":           rafter_spacing,
    "roof_post_dims":           roof_post_dims,
    "anchor_rebar":             anchor_rebar,
    "anchor_spacing":           anchor_spacing,
    "flat_roof_type":           flat_roof_type,
    "roof_thermal_insulation":  roof_thermal_insulation,
    "roof_hydro_material":      roof_hydro_material,
    "steel_roof_profiles":      steel_roof_profiles,
    "steel_purlin_dims":        steel_purlin_dims,
    "steel_grade":              steel_grade,
    "steel_connection_type":    steel_connection_type,
    "anti_corrosion_fix":       anti_corrosion_fix,
    "roof_cladding_material":   roof_cladding_material,
    # Steel hall
    "construction_mode":        construction_mode,
    "steel_modules_x_count":    steel_modules_x_count,
    "steel_modules_x_spacing":  steel_modules_x_spacing,
    "steel_span_y":             steel_span_y,
    "steel_clear_height":       steel_clear_height,
    "steel_ridge_height":       steel_ridge_height,
    "steel_columns_profile":    steel_columns_profile,
    "steel_main_beams":         steel_main_beams,
    "steel_main_beam_type":     steel_main_beam_type,
    "steel_purlins":            steel_purlins,
    "steel_bracing_vert":       steel_bracing_vert,
    "steel_bracing_horiz":      steel_bracing_horiz,
    "steel_conn_grade":         steel_conn_grade,
    "steel_anchor_count":       steel_anchor_count,
    "steel_anchor_diam":        steel_anchor_diam,
    "steel_anchor_grade":       steel_anchor_grade,
    "steel_bolt_grade":         steel_bolt_grade,
    "steel_base_plate":         steel_base_plate,
    "steel_grout_thick":        steel_grout_thick,
    "steel_floor_slab_thick":   steel_floor_slab_thick,
    "steel_floor_mesh":         steel_floor_mesh,
    "steel_sandblasting":       steel_sandblasting,
    "steel_primer_um":          steel_primer_um,
    "steel_topcoat_um":         steel_topcoat_um,
    "steel_fire_prot":          steel_fire_prot,
    "steel_fire_material":      steel_fire_material,
}

lamellas = st.session_state.lamellas

# ═══════════════════════════════════════════════════════════════════════
#  MAIN AREA
# ═══════════════════════════════════════════════════════════════════════

_mode_label = {
    "АБ Скелетен систем":   "АБ Скелетен систем",
    "Челична хала/склад":   "🔩 Челична хала/склад",
    "Мешовита конструкција": "🔩 Мешовита конструкција",
}.get(construction_mode, construction_mode)

st.title("Технички извештај за градежни конструкции")
st.caption(
    f"Генератор на документи  |  Режим: **{_mode_label}**  |  Норматив: **{norm}**"
)

# Metrics row — adapt to construction mode
if _is_steel and not _is_ab:
    _dim_x = eng["steel_modules_x_count"] * eng["steel_modules_x_spacing"]
    cm1, cm2, cm3, cm4, cm5 = st.columns(5)
    cm1.metric("Габарит (m)", f"{_dim_x:.0f} × {eng['steel_span_y']:.0f}")
    cm2.metric("Столбови", eng["steel_columns_profile"])
    cm3.metric("Носачи", eng["steel_main_beams"])
    cm4.metric("Сеизм. зона",  seizmicka_zona)
    cm5.metric("Заштита / ПП", f"{eng['steel_primer_um']+eng['steel_topcoat_um']} μm  /  {eng['steel_fire_prot']}")
else:
    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Ламели",       len(lamellas))
    c2.metric("Бетон",        beton)
    c3.metric("Арматура",     armatura)
    c4.metric("Сеизм. зона",  seizmicka_zona)
    c5.metric("Ks / Ko / Kd / Kp", f"{Ks:.3f} / {Ko:.2f} / {Kd:.2f} / {Kp:.2f}")

st.divider()

# ── Summary table — AB lamellas or Steel hall overview ─────────────────
if _is_ab:
    st.subheader("Ламели / Конструктивни единици")
    st.dataframe(
        {
            "Назив":             [l["name"]            for l in lamellas],
            "Катност":           [l["floors"]          for l in lamellas],
            "Конструкт. систем": [l.get("system_type", "") for l in lamellas],
            "Темелење":          [l["foundation_type"] for l in lamellas],
            "Носивост (kN/m²)":  [l.get("soil_capacity", "") for l in lamellas],
            "Столбови":          [l.get("columns", "") for l in lamellas],
            "Греди":             [l.get("beams", "")   for l in lamellas],
        },
        use_container_width=True, hide_index=True,
    )

if _is_steel:
    _dim_x_s = eng["steel_modules_x_count"] * eng["steel_modules_x_spacing"]
    st.subheader("Параметри на челична хала")
    _steel_sum = {
        "Габарит (m)":           f"{_dim_x_s:.1f} × {eng['steel_span_y']:.1f}",
        "Модули X":              f"{eng['steel_modules_x_count']} × {eng['steel_modules_x_spacing']:.2f} m",
        "Светла висина (m)":     f"{eng['steel_clear_height']:.2f}",
        "Висина до слеме (m)":   f"{eng['steel_ridge_height']:.2f}",
        "Столбови":              eng["steel_columns_profile"],
        "Главни носачи":         f"{eng['steel_main_beams']} ({eng['steel_main_beam_type']})",
        "Рожници":               eng["steel_purlins"],
        "Верт. спрегови":        eng["steel_bracing_vert"],
        "Хориз. спрегови":       eng["steel_bracing_horiz"],
        "Квалитет на челик":     eng["steel_conn_grade"],
        "Анкери":                f"{eng['steel_anchor_count']}× {eng['steel_anchor_diam']} кл. {eng['steel_anchor_grade']}",
        "Заштита (μm)":          f"{eng['steel_primer_um'] + eng['steel_topcoat_um']} μm  (грунд {eng['steel_primer_um']} + финиш {eng['steel_topcoat_um']})",
        "ПП заштита":            f"{eng['steel_fire_prot']}  —  {eng['steel_fire_material']}",
        "Подна плоча":           f"{eng['steel_floor_slab_thick']:.0f} cm  /  {eng['steel_floor_mesh']}",
    }
    st.table({"Параметар": list(_steel_sum.keys()), "Вредност": list(_steel_sum.values())})

st.divider()

# ── Main area tabs ────────────────────────────────────────────────────
texts       = build_texts(eng, lamellas)
steel_texts = build_steel_texts(eng, meta) if _is_steel else {}

# Build section list depending on mode
SECTIONS_AB = [
    ("1.",  "ПРИПРЕМНИ РАБОТИ", "s1_intro", [
        ("1.1.", "Претходни испитувања", "s1_1_text"),
        ("1.2.", "Организација на градилиштето", "s1_2_text"),
    ]),
    ("2.",  "ОБЕЛЕЖУВАЊЕ НА ОБЈЕКТОТ И ГЕОДЕТСКИ МЕРЕЊА", "s2_intro", []),
    ("3.",  "ЗЕМЈАНИ РАБОТИ", "s3_intro", [
        ("3.1.", "Ископ и формирање на градежна јама", "s3_1_text"),
        ("3.2.", "Подготовка на подлога", "s3_2_text"),
    ]),
    ("4.",  "БЕТОНСКИ И АРМИРАНО-БЕТОНСКИ РАБОТИ", None, [
        ("4.1.", "Општини услови...", "s4_1_text"),
        ("4.2.", "Изработка на кофражот", "s4_2_text"),
        ("4.3.", "Бетонирање", "s4_3_text"),
        ("4.4.", "Заскелување и оплатирање", "s4_4_text"),
        (f"4.5.", f"Подложен слој д = {texts['s4_5_dim']} см.", "s4_5_text"),
        ("4.6.", "Монтирање и демонтирање на оплата", "s4_6_text"),
        ("4.7.", "Бетонирање на темелни греди", "s4_7_text"),
    ]),
    ("5.",  "КРОВНА КОНСТРУКЦИЈА", "s5_intro", [
        ("5.1.", "Изведба на кровна конструкција", "s5_1_text"),
    ]),
    ("6.",  "ЗАШТИТА НА БЕТОНИ ВО ДОПИР СО ЗЕМЈА", "s6_intro", [
        ("6.1.", "Хидроизолација и заштитна облога", "s6_1_text"),
    ]),
    ("7.",  "УРЕДУВАЊЕ НА ТЕРЕНОТ", "s7_intro", [
        ("7.1.", "Дренажен систем", "s7_1_text"),
        ("7.2.", "Засип и набивање", "s7_2_text"),
    ]),
    ("8.",  "АРМИРАНОБЕТОНСКА КОНСТРУКЦИЈА", "s8_intro", [
        ("8.1.", "Темелна конструкција", "s8_1_text"),
        ("8.2.", "Вертикални и хоризонтални елементи", "s8_2_text"),
        ("8.3.", "Квалитет на материјали и изведба", "s8_3_text"),
    ]),
    ("9.",  "СЕИЗМИЧКА АНАЛИЗА И ПРЕСМЕТКА", "s9_intro", [
        ("9.1.", "Сеизмички параметри и сили", "s9_1_text"),
    ]),
]

# Steel-only sections rendered directly (not via the generic loop)
SECTIONS_STEEL_KEYS = [
    ("A.",  "ЧЕЛИЧНА КОНСТРУКЦИЈА — ПРЕГЛЕД",            "s_steel_intro"),
    ("A.1.", "Геометрија и модули",                       "s_steel_geometry"),
    ("A.2.", "Носечки елементи и профили",                "s_steel_elements"),
    ("A.3.", "Споеви, заварување и монтажни завртки (EN 1090)", "s_steel_connections"),
    ("A.4.", "Антикорозивна заштита (ISO 12944)",         "s_steel_protection"),
    ("A.5.", "Противпожарна заштита (EN 1363)",           "s_steel_fire"),
    ("A.6.", "Индустриски под",                           "s_steel_floor"),
    ("A.7.", "Задолжителни технички услови за монтажа",   "s_steel_conditions"),
]

main_tab1, main_tab_loads, main_tab2, main_tab3 = st.tabs([
    "📄 Секции", "⚖️ Товари", "🌐 HTML Преглед", "⬇️ Извези DOCX",
])

# ── Main tab 1: Section expanders ─────────────────────────────────────
with main_tab1:
    # AB sections (shown for AB and Mixed modes)
    if _is_ab:
        for num, title, intro_key, subs in SECTIONS_AB:
            with st.expander(f"**{num} {title}**", expanded=False):
                if num == "4.":
                    st.markdown(texts["s4_intro_main"])
                    st.markdown(f"*{texts['s4_intro_seismic']}*")
                elif intro_key:
                    st.markdown(texts[intro_key])
                for snum, stitle, skey in subs:
                    st.markdown(f"**{snum} {stitle}**")
                    st.markdown(texts[skey])
                    if snum == "4.3.":
                        sub3_labels = {
                            "s4_3_1_text": "4.3.1. Претходни испитувања",
                            "s4_3_2_text": "4.3.2. Производство, транспорт...",
                            "s4_3_3_text": "4.3.3. Нега на вградените бетони",
                            "s4_3_4_text": "4.3.4. Припрема на подлогата",
                            "s4_3_5_text": "4.3.5. Армирачки работи",
                        }
                        for k, lbl in sub3_labels.items():
                            st.markdown(f"> **{lbl}**")
                            st.markdown(f"> {texts[k]}")

    # Steel sections (shown for Steel and Mixed modes)
    if _is_steel:
        if _is_ab:
            st.markdown("---")
            st.subheader("🔩 ЧЕЛИЧНА КОНСТРУКЦИЈА — СЕКЦИИ")
        for snum, stitle, skey in SECTIONS_STEEL_KEYS:
            with st.expander(f"**{snum} {stitle}**", expanded=False):
                st.markdown(steel_texts.get(skey, ""))

    st.markdown("---")
    st.markdown(f"**Напомена:** {NAPOMENA_TEXT}")

# ── Main tab: Load analysis ───────────────────────────────────────────
with main_tab_loads:
    # ── CSS: monospace numbers, engineering table style ──────────────
    st.markdown("""<style>
    .lib-num { font-family: 'Roboto Mono','Courier New',monospace; }
    </style>""", unsafe_allow_html=True)

    st.subheader("📐 Библиотека на позиции / товари")
    st.caption(
        "Дефинирај пресечни конструкции по позиции. "
        "Резултатите (Gk, Qk) се нудат автоматски во Чекор 3 — Сеизмика."
    )

    _lp = st.session_state.load_positions   # shorthand alias

    # ── Per-position expanders ────────────────────────────────────────
    for _pi, _pos in enumerate(_lp):
        _gk_total, _ = _pos_calc(_pos)
        _cat = _LIB_QK.get(_pos.get("category", "A"), _LIB_QK["A"])
        _qk  = _cat["qk"]
        _ed  = round(1.35 * _gk_total + 1.5 * _qk, 3)

        with st.expander(
            f"**{_pos['pos_id']}** — {_pos['name']}  ·  "
            f"Gk={_gk_total:.2f} | Qk={_qk:.1f} | Ed={_ed:.2f} kN/m²",
            expanded=(_pi == 0),
        ):
            # ── Header fields ─────────────────────────────────────────
            _hc1, _hc2, _hc3 = st.columns([1, 2, 2])
            with _hc1:
                _pos["pos_id"] = st.text_input(
                    "ID", _pos["pos_id"], key=f"pid_{_pi}")
            with _hc2:
                _pos["name"] = st.text_input(
                    "Назив", _pos["name"], key=f"pname_{_pi}")
            with _hc3:
                _cat_keys   = list(_LIB_QK.keys())
                _cat_labels = [f"{k} — {v['label'].split('—')[1].strip()} (Qk={v['qk']} kN/m²)"
                               for k, v in _LIB_QK.items()]
                _cat_idx = _cat_keys.index(_pos.get("category", "A"))
                _chosen  = st.selectbox(
                    "Категорија на употреба (Qk)",
                    _cat_keys,
                    index=_cat_idx,
                    format_func=lambda k: _cat_labels[_cat_keys.index(k)],
                    key=f"pcat_{_pi}",
                    help="EN 1991-1-1 Табела 6.1 — ψ₀ за сеизмичка комбинација",
                )
                _pos["category"] = _chosen

            st.markdown("**Слоеви на конструкцијата** (EN 1991-1-1 Annex A)")

            # ── Column headers ────────────────────────────────────────
            _th1, _th2, _th3, _th4, _th5 = st.columns([3, 1.2, 0.8, 0.9, 0.4])
            _th1.caption("Материјал")
            _th2.caption("d [cm]")
            _th3.caption("γ [kN/m³]")
            _th4.caption("gₖ [kN/m²]")
            _th5.caption("")

            # ── Layer rows ────────────────────────────────────────────
            _layers = _pos.setdefault("layers", [])
            _to_remove = None
            for _li, _lay in enumerate(_layers):
                _r1, _r2, _r3, _r4, _r5 = st.columns([3, 1.2, 0.8, 0.9, 0.4])
                with _r1:
                    _mk_cur = _lay.get("mat_key", _LIB_MAT_KEYS[0])
                    _mk_idx = _LIB_MAT_KEYS.index(_mk_cur) if _mk_cur in _LIB_MAT_KEYS else 0
                    _chosen_mat = st.selectbox(
                        "Материјал",
                        _LIB_MAT_KEYS,
                        index=_mk_idx,
                        format_func=lambda k: _LIB_MAT[k]["name"],
                        key=f"mat_{_pi}_{_li}",
                        label_visibility="collapsed",
                        help=_LIB_MAT.get(_mk_cur, {}).get("ref", ""),
                    )
                    _lay["mat_key"] = _chosen_mat
                with _r2:
                    _d = st.number_input(
                        "d", min_value=0.1, max_value=200.0,
                        value=float(_lay.get("thickness_cm", 10.0)),
                        step=0.5, format="%.1f",
                        key=f"d_{_pi}_{_li}",
                        label_visibility="collapsed",
                    )
                    _lay["thickness_cm"] = _d
                _mat_data = _LIB_MAT.get(_chosen_mat, {})
                _gamma = _mat_data.get("γ", 0.0)
                _gk_i  = round((_d / 100.0) * _gamma, 3)
                _r3.markdown(f"<div class='lib-num' style='padding-top:6px'>{_gamma:.1f}</div>",
                             unsafe_allow_html=True)
                _r4.markdown(f"<div class='lib-num' style='padding-top:6px;font-weight:700'>{_gk_i:.3f}</div>",
                             unsafe_allow_html=True)
                with _r5:
                    if st.button("✕", key=f"rm_{_pi}_{_li}", help="Отстрани слој"):
                        _to_remove = _li
                # Move up/down buttons (reorder)
                if len(_layers) > 1:
                    _mu, _md = st.columns([1, 1])
                    with _mu:
                        if _li > 0 and st.button("↑", key=f"up_{_pi}_{_li}", help="Помести нагоре"):
                            _layers[_li], _layers[_li - 1] = _layers[_li - 1], _layers[_li]
                            st.rerun()
                    with _md:
                        if _li < len(_layers) - 1 and st.button("↓", key=f"dn_{_pi}_{_li}", help="Помести надолу"):
                            _layers[_li], _layers[_li + 1] = _layers[_li + 1], _layers[_li]
                            st.rerun()

            if _to_remove is not None:
                _layers.pop(_to_remove)
                st.rerun()

            if st.button("＋ Додај слој", key=f"add_lay_{_pi}"):
                _layers.append({"mat_key": "cement_screed", "thickness_cm": 5.0})
                st.rerun()

            # ── Extra loads (beams, walls, custom) ───────────────────
            with st.expander("➕ Дополнителни товари (греди, ѕидови, опрема)", expanded=False):
                _ea, _eb, _ec = st.columns(3)
                with _ea:
                    _pos["extra_beams"] = st.number_input(
                        "Греди — расподелено (kN/m²)",
                        min_value=0.0, max_value=20.0,
                        value=float(_pos.get("extra_beams", 0.0)),
                        step=0.05, format="%.2f",
                        key=f"exb_{_pi}",
                        help="Сопствена тежина на греди распоредена по м² на плочата. "
                             "Типично: 0.5–2.0 kN/m² зависно од распон.",
                    )
                with _eb:
                    _pos["extra_walls"] = st.number_input(
                        "Ѕидови — расподелено (kN/m²)",
                        min_value=0.0, max_value=20.0,
                        value=float(_pos.get("extra_walls", 0.0)),
                        step=0.05, format="%.2f",
                        key=f"exw_{_pi}",
                        help="Тежина на преградни ѕидови по м² на плочата. "
                             "Типично: 0.5–1.5 kN/m².",
                    )
                with _ec:
                    _pos["extra_custom"] = st.number_input(
                        "Особен товар (kN/m²)",
                        min_value=0.0, max_value=50.0,
                        value=float(_pos.get("extra_custom", 0.0)),
                        step=0.1, format="%.2f",
                        key=f"exc_{_pi}",
                        help="Специфична опрема, вентилација, резервоари и сл.",
                    )

            # ── Live summary metrics ──────────────────────────────────
            _gk_total2, _ = _pos_calc(_pos)
            _gk_total2 += _pos.get("extra_custom", 0.0)
            _gk_total2 = round(_gk_total2, 3)
            _qk2 = _LIB_QK.get(_pos.get("category", "A"), _LIB_QK["A"])["qk"]
            _ed2 = round(1.35 * _gk_total2 + 1.5 * _qk2, 3)
            _psi0 = _LIB_QK.get(_pos.get("category", "A"), _LIB_QK["A"])["psi0"]
            _w_seism = round(_gk_total2 + _psi0 * _qk2, 3)

            _mc1, _mc2, _mc3, _mc4 = st.columns(4)
            _mc1.metric("Gk [kN/m²]",  f"{_gk_total2:.3f}")
            _mc2.metric("Qk [kN/m²]",  f"{_qk2:.1f}")
            _mc3.metric("Ed [kN/m²]",  f"{_ed2:.3f}",
                        help="1.35·Gk + 1.50·Qk  (EN 1990 Eq. 6.10)")
            _mc4.metric("G+ψ₀Q [kN/m²]", f"{_w_seism:.3f}",
                        help=f"Сеизмичка маса: Gk + ψ₀·Qk  (ψ₀={_psi0})")

            # ── Export HTML table ────────────────────────────────────
            _html_tbl = _pos_html_table(_pos)
            st.download_button(
                "⬇ Извези табела (HTML)",
                data=_html_tbl.encode("utf-8"),
                file_name=f"{_pos['pos_id'].replace(' ','_')}_товари.html",
                mime="text/html",
                key=f"dl_{_pi}",
            )

            # ── Delete position ───────────────────────────────────────
            if len(_lp) > 1:
                if st.button("🗑 Избриши позиција", key=f"del_pos_{_pi}",
                             help="Оваа акција е неповратна."):
                    _lp.pop(_pi)
                    st.rerun()

    # ── Add new position ──────────────────────────────────────────────
    st.divider()
    _nc1, _nc2 = st.columns([3, 1])
    with _nc1:
        _new_id   = st.text_input("ID на нова позиција", f"ПОЗ-{len(_lp)+1:03d}",
                                  key="new_pos_id")
        _new_name = st.text_input("Назив", "Нова конструкција", key="new_pos_name")
    with _nc2:
        st.write("")
        st.write("")
        if st.button("＋ Нова позиција", use_container_width=True, type="primary",
                     key="btn_new_pos"):
            import copy as _copy2
            _np = _copy2.deepcopy(_DEFAULT_POS)
            _np["pos_id"] = _new_id.strip() or f"ПОЗ-{len(_lp)+1:03d}"
            _np["name"]   = _new_name.strip() or "Нова конструкција"
            _np["layers"] = []
            _lp.append(_np)
            st.rerun()

    # ── Summary table of all positions ───────────────────────────────
    if _lp:
        st.divider()
        st.markdown("**Преглед на сите позиции**")
        _sum_rows = []
        for _p in _lp:
            _g, _ = _pos_calc(_p)
            _g   += _p.get("extra_custom", 0.0)
            _g    = round(_g, 3)
            _q    = _LIB_QK.get(_p.get("category", "A"), _LIB_QK["A"])["qk"]
            _ψ    = _LIB_QK.get(_p.get("category", "A"), _LIB_QK["A"])["psi0"]
            _sum_rows.append({
                "ID":       _p["pos_id"],
                "Назив":    _p["name"],
                "Кат.":     _p.get("category", "A"),
                "Gk":       _g,
                "Qk":       _q,
                "Ed":       round(1.35 * _g + 1.5 * _q, 3),
                "G+ψ₀Q":   round(_g + _ψ * _q, 3),
            })
        st.dataframe(_sum_rows, use_container_width=True, hide_index=True)

# ── Main tab 2: HTML preview ──────────────────────────────────────────
with main_tab2:
    ctx = build_context(meta, eng, lamellas, editable=True)

    # ── Notification after click-to-edit ─────────────────────────
    if "_edit_notif" in st.session_state:
        _en_key, _en_sec = st.session_state.pop("_edit_notif")
        if _en_sec:
            st.info(
                f"↖ Поле **{_en_key}** → одете во таб **⚙️ Инженеринг** "
                f"→ секција **{_en_sec}** (веќе е отворена)",
                icon="✏️",
            )
        else:
            st.info(
                f"↖ Поле **{_en_key}** → одете во таб **🔩 Челик**",
                icon="✏️",
            )

    # ── Full HTML report — rendered via declared component (enables click→Python) ───
    _css_editable = (
        "<style>"
        "[data-ek]{color:#1a73e8;cursor:pointer;border-bottom:1px dashed #1a73e8;}"
        "[data-ek]:hover{background:#eef4ff;border-radius:3px;}"
        "@media print{[data-ek]{color:inherit!important;border-bottom:none!important;cursor:default;}}"
        "</style>"
    )
    html_out = render_html(ctx)
    html_out = html_out.replace("</head>", _css_editable + "</head>")
    # Make META table values clickable
    _meta_subs = [
        (f"<td>{ ctx.get('objekt','')}</td>",    f'<td data-ek="objekt">{ctx.get("objekt","")}</td>'),
        (f"<td>{ctx.get('lokacija','')}</td>",   f'<td data-ek="lokacija">{ctx.get("lokacija","")}</td>'),
        (f"<td>{ctx.get('investor','')}</td>",   f'<td data-ek="investor">{ctx.get("investor","")}</td>'),
        (f"<td>{ctx.get('teh_broj','')}</td>",   f'<td data-ek="teh_broj">{ctx.get("teh_broj","")}</td>'),
    ]
    for _old, _new in _meta_subs:
        html_out = html_out.replace(_old, _new, 1)

    # Use a counter key so the component resets to default=None after each click
    _rv = st.session_state.get("_report_ver", 0)
    _clicked = _html_click(
        html=html_out,
        key=f"rpt_{_rv}",
        default=None,
    )
    if _clicked and isinstance(_clicked, str):
        st.session_state["_report_ver"] = _rv + 1
        _tgt = _KEY_TO_SECTION.get(_clicked)
        if _tgt:
            st.session_state["active_section"] = _tgt
        st.session_state["_edit_notif"] = (_clicked, _tgt)
        st.rerun()

# ── Main tab 3: DOCX export ───────────────────────────────────────────
with main_tab3:
    # ── Preview Summary ───────────────────────────────────────────────
    st.subheader("Преглед пред генерирање")
    st.caption("Проверете ги параметрите пред да генерирате документ.")

    _prot_u = NORMS[norm]["prot_unit"]
    _preview_rows = {
        "Объект / Локација":          f"{objekt}  ·  {lokacija}",
        "Инвеститор":                 investor or "—",
        "Тех. број / Датум":          f"{teh_broj or '—'}  ·  {datum}",
        "Норматив":                   norm,
        "Бетон — конструкција":       beton,
        "Бетон — темели":             foundation_concrete,
        "Мршав бетон — класа / деб.": f"{lean_concrete_class}  /  {_cm(lean_concrete_thick)} cm",
        "Арматура":                   armatura,
        f"Заш. слој ({_prot_u})  плочи / греди / темели":
                                      f"{prot_ploca}  /  {prot_gr_stb}  /  {prot_temel}",
        "Сеизм. зона / категорија":   f"{seizmicka_zona}  ·  {category_object}",
        "Ks / Ko / Kd / Kp":          f"{Ks:.3f}  /  {Ko:.2f}  /  {Kd:.2f}  /  {Kp:.2f}",
        "Сеизмичка сила":             f"{total_seismic_percent:.1f} % од тежина",
        "Учество снег во маса":       f"{snow_participation} %",
        "Дехумусирање":               f"{_cm(humus_depth)} cm",
        "Тампонски слој":             f"{_cm(buffer_thickness)} cm",
        "Модул стисливост Ms":        f"{_cm(ms_value)} MPa",
        "Плоча — деб. (АБ)":          f"{_cm(slab_thickness_ab)} cm",
        "Снег / Ветер":               f"{sneg:.2f}  /  {veter:.2f} kN/m²",
        "Ламели":                     f"{len(lamellas)}  ({', '.join(l['name'] for l in lamellas)})",
        "Софтвер":                    software,
    }
    st.table({"Параметар": list(_preview_rows.keys()),
              "Вредност":  list(_preview_rows.values())})

    st.divider()

    col_btn1, col_btn2 = st.columns(2)
    with col_btn1:
        if st.button("Генерирај DOCX", type="primary", use_container_width=True):
            with st.spinner("Рендерирање на шаблон..."):
                try:
                    buf = render_docx(meta, eng, lamellas)
                    safe  = objekt.replace(" ", "_").replace("/", "-")
                    fname = f"Teh_izvestaj_{safe}_{datum.replace('.', '-')}.docx"
                    st.download_button(
                        "⬇️ Преземи DOCX", data=buf, file_name=fname,
                        mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                        use_container_width=True,
                    )
                except Exception as e:
                    st.error(f"Грешка при генерирање: {e}")
    with col_btn2:
        if st.button("🔄 Регенерирај шаблон", use_container_width=True,
                     help="Ресетирај го template.docx"):
            create_template(TEMPLATE_PATH)
            st.success("Шаблонот е регенериран!")

    st.divider()
    with st.expander("🔍 JSON преглед на сите параметри", expanded=False):
        st.caption("Проверете ги сите внесени вредности пред финалното генерирање.")
        preview_json = {
            "meta":         meta,
            "engineering":  {k: v for k, v in eng.items()},
            "lamellas":     lamellas,
            "generated_texts": {
                k: v for k, v in build_texts(eng, lamellas, meta).items()
                if k not in ("s4_5_dim",)   # skip internal dim helper
            },
        }
        st.json(preview_json, expanded=False)
