"""
db.py — SQLite persistence for Teknicki Izvestaj projects.
"""

import sqlite3
from datetime import datetime
from pathlib import Path

DB_PATH = Path("projects.db")

DDL = """
CREATE TABLE IF NOT EXISTS projects (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    name             TEXT    NOT NULL,
    saved_at         TEXT    NOT NULL,
    -- Tab 1: meta
    objekt           TEXT    DEFAULT '',
    lokacija         TEXT    DEFAULT '',
    investor         TEXT    DEFAULT '',
    teh_broj         TEXT    DEFAULT '',
    faza             TEXT    DEFAULT 'Основен проект',
    datum            TEXT    DEFAULT '',
    designer_name    TEXT    DEFAULT '',
    designer_title   TEXT    DEFAULT '',
    designer_license TEXT    DEFAULT '',
    object_purpose   TEXT    DEFAULT 'станбен',
    -- Tab 3: engineering (scalar)
    norm             TEXT    DEFAULT 'ПБАБ 87',
    beton            TEXT    DEFAULT '',
    beton_podloga    TEXT    DEFAULT '',
    armatura         TEXT    DEFAULT '',
    sloj_podloga     REAL    DEFAULT 10.0,
    prot_ploca       TEXT    DEFAULT '',
    prot_gr_stb      TEXT    DEFAULT '',
    prot_temel       TEXT    DEFAULT '',
    seizmicka_zona   TEXT    DEFAULT 'VIII степен',
    Ks               REAL    DEFAULT 0.050,
    Ko               REAL    DEFAULT 1.00,
    Kp               REAL    DEFAULT 1.00,
    sneg             REAL    DEFAULT 0.75,
    veter            REAL    DEFAULT 0.40,
    software         TEXT    DEFAULT 'Radimpex Tower 8',
    -- Tab 3: земјени работи
    humus_depth          REAL    DEFAULT 40.0,
    buffer_thickness     REAL    DEFAULT 100.0,
    tampon_layers        INTEGER DEFAULT 2,
    tampon_compaction    TEXT    DEFAULT '95%',
    ms_value             REAL    DEFAULT 60.0,
    lean_concrete_class  TEXT    DEFAULT 'МБ15',
    lean_concrete_thick  REAL    DEFAULT 10.0,
    -- Tab 3: АБ конструкција
    foundation_concrete  TEXT    DEFAULT 'МБ30',
    slab_thickness_ab    REAL    DEFAULT 16.0,
    stair_slab_thickness REAL    DEFAULT 15.0,
    -- Tab 3: сеизмичка анализа
    category_object        TEXT    DEFAULT 'III категорија',
    Kd                     REAL    DEFAULT 1.00,
    total_seismic_percent  REAL    DEFAULT 5.0,
    snow_participation     INTEGER DEFAULT 100,
    period_x               REAL    DEFAULT 0.30,
    period_y               REAL    DEFAULT 0.30,
    live_load              REAL    DEFAULT 2.0,
    total_height_h         REAL    DEFAULT 8.0,
    max_displacement_x     REAL    DEFAULT 5.0,
    max_displacement_y     REAL    DEFAULT 5.0,
    structure_type         TEXT    DEFAULT 'Објект со повеќе ламели',
    has_basement           INTEGER DEFAULT 1,
    hydro_protection_material TEXT DEFAULT 'чепчеста мембрана',
    drainage_pipe_type     TEXT    DEFAULT 'PVC DN 100',
    drainage_slope         REAL    DEFAULT 1.0,
    gravel_fraction        TEXT    DEFAULT '16-32',
    geotextile_weight      REAL    DEFAULT 150.0,
    backfill_material      TEXT    DEFAULT 'песочно-чакалест материјал',
    layer_thickness        REAL    DEFAULT 30.0,
    ms_backfill            REAL    DEFAULT 30.0,
    -- Tab 3: подземни води и хидроизолација
    has_groundwater          INTEGER DEFAULT 0,
    needs_drainage           INTEGER DEFAULT 1,
    concrete_additives       INTEGER DEFAULT 0,
    additive_type            TEXT    DEFAULT 'кристализатори',
    extra_waterproof_systems TEXT    DEFAULT '[]',
    -- Tab 3: кровна конструкција
    roof_type                TEXT    DEFAULT 'Кос дрвен кров',
    roof_rafter_dims         TEXT    DEFAULT '10/12',
    rafter_spacing           REAL    DEFAULT 90.0,
    roof_post_dims           TEXT    DEFAULT '12/12',
    anchor_rebar             TEXT    DEFAULT 'Ø12',
    anchor_spacing           REAL    DEFAULT 100.0,
    flat_roof_type           TEXT    DEFAULT 'непрооден',
    roof_thermal_insulation  TEXT    DEFAULT 'XPS 10cm',
    roof_hydro_material      TEXT    DEFAULT 'ТПО мембрана',
    steel_roof_profiles      TEXT    DEFAULT 'IPE 200',
    steel_purlin_dims        TEXT    DEFAULT 'IPE 120',
    steel_grade              TEXT    DEFAULT 'S235',
    steel_connection_type    TEXT    DEFAULT 'заварување',
    anti_corrosion_fix       TEXT    DEFAULT 'антикорозивна боја',
    roof_cladding_material   TEXT    DEFAULT 'термопанели',
    -- Steel hall / industrial building fields
    construction_mode        TEXT    DEFAULT 'АБ Скелетен систем',
    steel_modules_x_count    INTEGER DEFAULT 5,
    steel_modules_x_spacing  REAL    DEFAULT 6.0,
    steel_span_y             REAL    DEFAULT 14.0,
    steel_clear_height       REAL    DEFAULT 5.0,
    steel_ridge_height       REAL    DEFAULT 6.5,
    steel_columns_profile    TEXT    DEFAULT 'HEA 200',
    steel_main_beams         TEXT    DEFAULT 'IPE 360',
    steel_main_beam_type     TEXT    DEFAULT 'Полноѕидни (IPE/HEA)',
    steel_purlins            TEXT    DEFAULT 'C160',
    steel_bracing_vert       TEXT    DEFAULT 'CHS 76.1x4',
    steel_bracing_horiz      TEXT    DEFAULT 'CHS 60.3x3.2',
    steel_conn_grade         TEXT    DEFAULT 'S235',
    steel_anchor_count       INTEGER DEFAULT 4,
    steel_anchor_diam        TEXT    DEFAULT 'M24',
    steel_anchor_grade       TEXT    DEFAULT '8.8',
    steel_base_plate         TEXT    DEFAULT '400x400x20',
    steel_grout_thick        REAL    DEFAULT 30.0,
    steel_floor_slab_thick   REAL    DEFAULT 15.0,
    steel_floor_mesh         TEXT    DEFAULT 'Q257',
    steel_sandblasting       TEXT    DEFAULT 'Sa 2.5',
    steel_primer_um          INTEGER DEFAULT 80,
    steel_topcoat_um         INTEGER DEFAULT 60,
    steel_fire_prot          TEXT    DEFAULT 'R30',
    steel_fire_material      TEXT    DEFAULT 'противпожарен интумесцентен премаз'
);

CREATE TABLE IF NOT EXISTS project_lamellas (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id       INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    sort_order       INTEGER NOT NULL DEFAULT 0,
    name             TEXT    DEFAULT 'Ламела 1',
    floors           TEXT    DEFAULT '',
    system_type      TEXT    DEFAULT '',
    foundation_type  TEXT    DEFAULT 'Темелни греди и самци',
    soil_capacity    TEXT    DEFAULT '200',
    foundation_dims  TEXT    DEFAULT '',
    columns_dims     TEXT    DEFAULT '',
    walls_thickness  TEXT    DEFAULT '20',
    platna           TEXT    DEFAULT '',
    beams            TEXT    DEFAULT '',
    slabs            TEXT    DEFAULT ''
);
"""


def _conn(path=DB_PATH):
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    return con


def _migrate_db(con):
    """Add columns introduced after initial schema creation."""
    # ── project_lamellas migrations ──────────────────────────────────────
    lam_existing = {row[1] for row in con.execute("PRAGMA table_info(project_lamellas)").fetchall()}
    lam_new_cols = [
        ("platna", "TEXT DEFAULT ''"),
    ]
    for col, typedef in lam_new_cols:
        if col not in lam_existing:
            con.execute(f"ALTER TABLE project_lamellas ADD COLUMN {col} {typedef}")

    # ── projects migrations ──────────────────────────────────────────────
    existing = {row[1] for row in con.execute("PRAGMA table_info(projects)").fetchall()}
    new_cols = [
        ("humus_depth",         "REAL DEFAULT 40.0"),
        ("buffer_thickness",    "REAL DEFAULT 100.0"),
        ("tampon_layers",       "INTEGER DEFAULT 2"),
        ("tampon_compaction",   "TEXT DEFAULT '95%'"),
        ("ms_value",            "REAL DEFAULT 60.0"),
        ("lean_concrete_class", "TEXT DEFAULT 'МБ15'"),
        ("lean_concrete_thick", "REAL DEFAULT 10.0"),
        ("foundation_concrete",   "TEXT DEFAULT 'МБ30'"),
        ("slab_thickness_ab",     "REAL DEFAULT 16.0"),
        ("stair_slab_thickness",  "REAL DEFAULT 15.0"),
        ("object_purpose",         "TEXT DEFAULT 'станбен'"),
        ("pit_protection_required", "INTEGER DEFAULT 0"),
        ("category_object",       "TEXT DEFAULT 'III категорија'"),
        ("Kd",                    "REAL DEFAULT 1.00"),
        ("total_seismic_percent", "REAL DEFAULT 5.0"),
        ("snow_participation",    "INTEGER DEFAULT 100"),
        ("period_x",              "REAL DEFAULT 0.30"),
        ("period_y",              "REAL DEFAULT 0.30"),
        ("live_load",             "REAL DEFAULT 2.0"),
        ("total_height_h",        "REAL DEFAULT 8.0"),
        ("max_displacement_x",    "REAL DEFAULT 5.0"),
        ("max_displacement_y",    "REAL DEFAULT 5.0"),
        ("structure_type",         "TEXT DEFAULT 'Објект со повеќе ламели'"),
        ("has_basement",           "INTEGER DEFAULT 1"),
        ("hydro_protection_material", "TEXT DEFAULT 'чепчеста мембрана'"),
        ("drainage_pipe_type",     "TEXT DEFAULT 'PVC DN 100'"),
        ("drainage_slope",         "REAL DEFAULT 1.0"),
        ("gravel_fraction",        "TEXT DEFAULT '16-32'"),
        ("geotextile_weight",      "REAL DEFAULT 150.0"),
        ("backfill_material",      "TEXT DEFAULT 'песочно-чакалест материјал'"),
        ("layer_thickness",        "REAL DEFAULT 30.0"),
        ("ms_backfill",            "REAL DEFAULT 30.0"),
        ("has_groundwater",          "INTEGER DEFAULT 0"),
        ("needs_drainage",           "INTEGER DEFAULT 1"),
        ("concrete_additives",       "INTEGER DEFAULT 0"),
        ("additive_type",            "TEXT DEFAULT 'кристализатори'"),
        ("extra_waterproof_systems", "TEXT DEFAULT '[]'"),
        ("roof_type",               "TEXT DEFAULT 'Кос дрвен кров'"),
        ("roof_rafter_dims",        "TEXT DEFAULT '10/12'"),
        ("rafter_spacing",          "REAL DEFAULT 90.0"),
        ("roof_post_dims",          "TEXT DEFAULT '12/12'"),
        ("anchor_rebar",            "TEXT DEFAULT 'Ø12'"),
        ("anchor_spacing",          "REAL DEFAULT 100.0"),
        ("flat_roof_type",          "TEXT DEFAULT 'непрооден'"),
        ("roof_thermal_insulation", "TEXT DEFAULT 'XPS 10cm'"),
        ("roof_hydro_material",     "TEXT DEFAULT 'ТПО мембрана'"),
        ("steel_roof_profiles",     "TEXT DEFAULT 'IPE 200'"),
        ("steel_purlin_dims",       "TEXT DEFAULT 'IPE 120'"),
        ("steel_grade",             "TEXT DEFAULT 'S235'"),
        ("steel_connection_type",   "TEXT DEFAULT 'заварување'"),
        ("anti_corrosion_fix",      "TEXT DEFAULT 'антикорозивна боја'"),
        ("roof_cladding_material",  "TEXT DEFAULT 'термопанели'"),
        # Steel hall fields
        ("construction_mode",       "TEXT DEFAULT 'АБ Скелетен систем'"),
        ("steel_modules_x_count",   "INTEGER DEFAULT 5"),
        ("steel_modules_x_spacing", "REAL DEFAULT 6.0"),
        ("steel_span_y",            "REAL DEFAULT 14.0"),
        ("steel_clear_height",      "REAL DEFAULT 5.0"),
        ("steel_ridge_height",      "REAL DEFAULT 6.5"),
        ("steel_columns_profile",   "TEXT DEFAULT 'HEA 200'"),
        ("steel_main_beams",        "TEXT DEFAULT 'IPE 360'"),
        ("steel_main_beam_type",    "TEXT DEFAULT 'Полноѕидни (IPE/HEA)'"),
        ("steel_purlins",           "TEXT DEFAULT 'C160'"),
        ("steel_bracing_vert",      "TEXT DEFAULT 'CHS 76.1x4'"),
        ("steel_bracing_horiz",     "TEXT DEFAULT 'CHS 60.3x3.2'"),
        ("steel_conn_grade",        "TEXT DEFAULT 'S235'"),
        ("steel_anchor_count",      "INTEGER DEFAULT 4"),
        ("steel_anchor_diam",       "TEXT DEFAULT 'M24'"),
        ("steel_anchor_grade",      "TEXT DEFAULT '8.8'"),
        ("steel_base_plate",        "TEXT DEFAULT '400x400x20'"),
        ("steel_grout_thick",       "REAL DEFAULT 30.0"),
        ("steel_floor_slab_thick",  "REAL DEFAULT 15.0"),
        ("steel_floor_mesh",        "TEXT DEFAULT 'Q257'"),
        ("steel_sandblasting",      "TEXT DEFAULT 'Sa 2.5'"),
        ("steel_primer_um",         "INTEGER DEFAULT 80"),
        ("steel_topcoat_um",        "INTEGER DEFAULT 60"),
        ("steel_fire_prot",         "TEXT DEFAULT 'R30'"),
        ("steel_fire_material",     "TEXT DEFAULT 'противпожарен интумесцентен премаз'"),
    ]
    for col, typedef in new_cols:
        if col not in existing:
            con.execute(f"ALTER TABLE projects ADD COLUMN {col} {typedef}")
    con.commit()


def init_db(path=DB_PATH):
    with _conn(path) as con:
        con.executescript(DDL)
        con.commit()
        _migrate_db(con)


# ── SAVE ────────────────────────────────────────────────────────────────

def save_project(name: str, meta: dict, eng: dict, lamellas: list) -> int:
    """Insert or overwrite a project with the given name. Returns project id."""
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    with _conn() as con:
        existing = con.execute(
            "SELECT id FROM projects WHERE name = ?", (name,)
        ).fetchone()

        if existing:
            pid = existing["id"]
            con.execute(
                """UPDATE projects SET
                    saved_at=?, objekt=?, lokacija=?, investor=?, teh_broj=?,
                    faza=?, datum=?, designer_name=?, designer_title=?,
                    designer_license=?, object_purpose=?, norm=?, beton=?, beton_podloga=?,
                    armatura=?, sloj_podloga=?, prot_ploca=?, prot_gr_stb=?,
                    prot_temel=?, seizmicka_zona=?, Ks=?, Ko=?, Kp=?,
                    sneg=?, veter=?, software=?,
                    pit_protection_required=?,
                    humus_depth=?, buffer_thickness=?, tampon_layers=?, tampon_compaction=?, ms_value=?,
                    lean_concrete_class=?, lean_concrete_thick=?,
                    foundation_concrete=?, slab_thickness_ab=?, stair_slab_thickness=?,
                    category_object=?, Kd=?,
                    total_seismic_percent=?, snow_participation=?,
                    period_x=?, period_y=?, live_load=?,
                    total_height_h=?, max_displacement_x=?, max_displacement_y=?,
                    structure_type=?, has_basement=?, hydro_protection_material=?,
                    drainage_pipe_type=?, drainage_slope=?,
                    gravel_fraction=?, geotextile_weight=?,
                    backfill_material=?, layer_thickness=?, ms_backfill=?,
                    has_groundwater=?, needs_drainage=?, concrete_additives=?,
                    additive_type=?, extra_waterproof_systems=?,
                    roof_type=?, roof_rafter_dims=?, rafter_spacing=?,
                    roof_post_dims=?, anchor_rebar=?, anchor_spacing=?,
                    flat_roof_type=?, roof_thermal_insulation=?, roof_hydro_material=?,
                    steel_roof_profiles=?, steel_purlin_dims=?, steel_grade=?,
                    steel_connection_type=?, anti_corrosion_fix=?, roof_cladding_material=?,
                    construction_mode=?, steel_modules_x_count=?, steel_modules_x_spacing=?,
                    steel_span_y=?, steel_clear_height=?, steel_ridge_height=?,
                    steel_columns_profile=?, steel_main_beams=?, steel_main_beam_type=?,
                    steel_purlins=?, steel_bracing_vert=?, steel_bracing_horiz=?,
                    steel_conn_grade=?, steel_anchor_count=?, steel_anchor_diam=?,
                    steel_anchor_grade=?, steel_base_plate=?, steel_grout_thick=?,
                    steel_floor_slab_thick=?, steel_floor_mesh=?, steel_sandblasting=?,
                    steel_primer_um=?, steel_topcoat_um=?, steel_fire_prot=?, steel_fire_material=?
                WHERE id=?""",
                (now,
                 meta["objekt"], meta["lokacija"], meta["investor"], meta["teh_broj"],
                 meta["faza"], meta["datum"], meta["designer_name"],
                 meta["designer_title"], meta["designer_license"],
                 meta.get("object_purpose", "станбен"),
                 eng["norm"], eng["beton"], eng["beton_podloga"], eng["armatura"],
                 eng["sloj_podloga"], eng["prot_ploca"], eng["prot_gr_stb"],
                 eng["prot_temel"], eng["seizmicka_zona"],
                 eng["Ks"], eng["Ko"], eng["Kp"], eng["sneg"], eng["veter"],
                 eng["software"],
                 int(eng.get("pit_protection_required", False)),
                 eng["humus_depth"], eng["buffer_thickness"],
                 int(eng.get("tampon_layers", 2)), eng.get("tampon_compaction", "95%"),
                 eng["ms_value"],
                 eng["lean_concrete_class"], eng["lean_concrete_thick"],
                 eng["foundation_concrete"], eng["slab_thickness_ab"],
                 eng.get("stair_slab_thickness", 15.0),
                 eng["category_object"], eng["Kd"],
                 eng["total_seismic_percent"], eng["snow_participation"],
                 eng.get("period_x", 0.30), eng.get("period_y", 0.30),
                 eng.get("live_load", 2.0),
                 eng.get("total_height_h", 8.0),
                 eng.get("max_displacement_x", 5.0),
                 eng.get("max_displacement_y", 5.0),
                 eng.get("structure_type", "Објект со повеќе ламели"),
                 int(eng.get("has_basement", True)),
                 eng.get("hydro_protection_material", "чепчеста мембрана"),
                 eng.get("drainage_pipe_type", "PVC DN 100"),
                 eng.get("drainage_slope", 1.0),
                 eng.get("gravel_fraction", "16-32"),
                 eng.get("geotextile_weight", 150.0),
                 eng.get("backfill_material", "песочно-чакалест материјал"),
                 eng.get("layer_thickness", 30.0),
                 eng.get("ms_backfill", 30.0),
                 int(eng.get("has_groundwater", False)),
                 int(eng.get("needs_drainage", True)),
                 int(eng.get("concrete_additives", False)),
                 eng.get("additive_type", "кристализатори"),
                 eng.get("extra_waterproof_systems", "[]"),
                 eng.get("roof_type", "Кос дрвен кров"),
                 eng.get("roof_rafter_dims", "10/12"),
                 eng.get("rafter_spacing", 90.0),
                 eng.get("roof_post_dims", "12/12"),
                 eng.get("anchor_rebar", "Ø12"),
                 eng.get("anchor_spacing", 100.0),
                 eng.get("flat_roof_type", "непрооден"),
                 eng.get("roof_thermal_insulation", "XPS 10cm"),
                 eng.get("roof_hydro_material", "ТПО мембрана"),
                 eng.get("steel_roof_profiles", "IPE 200"),
                 eng.get("steel_purlin_dims", "IPE 120"),
                 eng.get("steel_grade", "S235"),
                 eng.get("steel_connection_type", "заварување"),
                 eng.get("anti_corrosion_fix", "антикорозивна боја"),
                 eng.get("roof_cladding_material", "термопанели"),
                 eng.get("construction_mode", "АБ Скелетен систем"),
                 int(eng.get("steel_modules_x_count", 5)),
                 float(eng.get("steel_modules_x_spacing", 6.0)),
                 float(eng.get("steel_span_y", 14.0)),
                 float(eng.get("steel_clear_height", 5.0)),
                 float(eng.get("steel_ridge_height", 6.5)),
                 eng.get("steel_columns_profile", "HEA 200"),
                 eng.get("steel_main_beams", "IPE 360"),
                 eng.get("steel_main_beam_type", "Полноѕидни (IPE/HEA)"),
                 eng.get("steel_purlins", "C160"),
                 eng.get("steel_bracing_vert", "CHS 76.1x4"),
                 eng.get("steel_bracing_horiz", "CHS 60.3x3.2"),
                 eng.get("steel_conn_grade", "S235"),
                 int(eng.get("steel_anchor_count", 4)),
                 eng.get("steel_anchor_diam", "M24"),
                 eng.get("steel_anchor_grade", "8.8"),
                 eng.get("steel_base_plate", "400x400x20"),
                 float(eng.get("steel_grout_thick", 30.0)),
                 float(eng.get("steel_floor_slab_thick", 15.0)),
                 eng.get("steel_floor_mesh", "Q257"),
                 eng.get("steel_sandblasting", "Sa 2.5"),
                 int(eng.get("steel_primer_um", 80)),
                 int(eng.get("steel_topcoat_um", 60)),
                 eng.get("steel_fire_prot", "R30"),
                 eng.get("steel_fire_material", "противпожарен интумесцентен премаз"),
                 pid),
            )
            con.execute("DELETE FROM project_lamellas WHERE project_id=?", (pid,))
        else:
            cur = con.execute(
                """INSERT INTO projects
                   (name, saved_at, objekt, lokacija, investor, teh_broj,
                    faza, datum, designer_name, designer_title, designer_license,
                    object_purpose,
                    norm, beton, beton_podloga, armatura, sloj_podloga,
                    prot_ploca, prot_gr_stb, prot_temel, seizmicka_zona,
                    Ks, Ko, Kp, sneg, veter, software,
                    pit_protection_required,
                    humus_depth, buffer_thickness, tampon_layers, tampon_compaction, ms_value,
                    lean_concrete_class, lean_concrete_thick,
                    foundation_concrete, slab_thickness_ab, stair_slab_thickness,
                    category_object, Kd,
                    total_seismic_percent, snow_participation,
                    period_x, period_y, live_load,
                    total_height_h, max_displacement_x, max_displacement_y,
                    structure_type, has_basement, hydro_protection_material,
                    drainage_pipe_type, drainage_slope,
                    gravel_fraction, geotextile_weight,
                    backfill_material, layer_thickness, ms_backfill,
                    has_groundwater, needs_drainage, concrete_additives,
                    additive_type, extra_waterproof_systems,
                    roof_type, roof_rafter_dims, rafter_spacing,
                    roof_post_dims, anchor_rebar, anchor_spacing,
                    flat_roof_type, roof_thermal_insulation, roof_hydro_material,
                    steel_roof_profiles, steel_purlin_dims, steel_grade,
                    steel_connection_type, anti_corrosion_fix, roof_cladding_material,
                    construction_mode, steel_modules_x_count, steel_modules_x_spacing,
                    steel_span_y, steel_clear_height, steel_ridge_height,
                    steel_columns_profile, steel_main_beams, steel_main_beam_type,
                    steel_purlins, steel_bracing_vert, steel_bracing_horiz,
                    steel_conn_grade, steel_anchor_count, steel_anchor_diam,
                    steel_anchor_grade, steel_base_plate, steel_grout_thick,
                    steel_floor_slab_thick, steel_floor_mesh, steel_sandblasting,
                    steel_primer_um, steel_topcoat_um, steel_fire_prot, steel_fire_material)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (name, now,
                 meta["objekt"], meta["lokacija"], meta["investor"], meta["teh_broj"],
                 meta["faza"], meta["datum"], meta["designer_name"],
                 meta["designer_title"], meta["designer_license"],
                 meta.get("object_purpose", "станбен"),
                 eng["norm"], eng["beton"], eng["beton_podloga"], eng["armatura"],
                 eng["sloj_podloga"], eng["prot_ploca"], eng["prot_gr_stb"],
                 eng["prot_temel"], eng["seizmicka_zona"],
                 eng["Ks"], eng["Ko"], eng["Kp"], eng["sneg"], eng["veter"],
                 eng["software"],
                 int(eng.get("pit_protection_required", False)),
                 eng["humus_depth"], eng["buffer_thickness"],
                 int(eng.get("tampon_layers", 2)), eng.get("tampon_compaction", "95%"),
                 eng["ms_value"],
                 eng["lean_concrete_class"], eng["lean_concrete_thick"],
                 eng["foundation_concrete"], eng["slab_thickness_ab"],
                 eng.get("stair_slab_thickness", 15.0),
                 eng["category_object"], eng["Kd"],
                 eng["total_seismic_percent"], eng["snow_participation"],
                 eng.get("period_x", 0.30), eng.get("period_y", 0.30),
                 eng.get("live_load", 2.0),
                 eng.get("total_height_h", 8.0),
                 eng.get("max_displacement_x", 5.0),
                 eng.get("max_displacement_y", 5.0),
                 eng.get("structure_type", "Објект со повеќе ламели"),
                 int(eng.get("has_basement", True)),
                 eng.get("hydro_protection_material", "чепчеста мембрана"),
                 eng.get("drainage_pipe_type", "PVC DN 100"),
                 eng.get("drainage_slope", 1.0),
                 eng.get("gravel_fraction", "16-32"),
                 eng.get("geotextile_weight", 150.0),
                 eng.get("backfill_material", "песочно-чакалест материјал"),
                 eng.get("layer_thickness", 30.0),
                 eng.get("ms_backfill", 30.0),
                 int(eng.get("has_groundwater", False)),
                 int(eng.get("needs_drainage", True)),
                 int(eng.get("concrete_additives", False)),
                 eng.get("additive_type", "кристализатори"),
                 eng.get("extra_waterproof_systems", "[]"),
                 eng.get("roof_type", "Кос дрвен кров"),
                 eng.get("roof_rafter_dims", "10/12"),
                 eng.get("rafter_spacing", 90.0),
                 eng.get("roof_post_dims", "12/12"),
                 eng.get("anchor_rebar", "Ø12"),
                 eng.get("anchor_spacing", 100.0),
                 eng.get("flat_roof_type", "непрооден"),
                 eng.get("roof_thermal_insulation", "XPS 10cm"),
                 eng.get("roof_hydro_material", "ТПО мембрана"),
                 eng.get("steel_roof_profiles", "IPE 200"),
                 eng.get("steel_purlin_dims", "IPE 120"),
                 eng.get("steel_grade", "S235"),
                 eng.get("steel_connection_type", "заварување"),
                 eng.get("anti_corrosion_fix", "антикорозивна боја"),
                 eng.get("roof_cladding_material", "термопанели"),
                 eng.get("construction_mode", "АБ Скелетен систем"),
                 int(eng.get("steel_modules_x_count", 5)),
                 float(eng.get("steel_modules_x_spacing", 6.0)),
                 float(eng.get("steel_span_y", 14.0)),
                 float(eng.get("steel_clear_height", 5.0)),
                 float(eng.get("steel_ridge_height", 6.5)),
                 eng.get("steel_columns_profile", "HEA 200"),
                 eng.get("steel_main_beams", "IPE 360"),
                 eng.get("steel_main_beam_type", "Полноѕидни (IPE/HEA)"),
                 eng.get("steel_purlins", "C160"),
                 eng.get("steel_bracing_vert", "CHS 76.1x4"),
                 eng.get("steel_bracing_horiz", "CHS 60.3x3.2"),
                 eng.get("steel_conn_grade", "S235"),
                 int(eng.get("steel_anchor_count", 4)),
                 eng.get("steel_anchor_diam", "M24"),
                 eng.get("steel_anchor_grade", "8.8"),
                 eng.get("steel_base_plate", "400x400x20"),
                 float(eng.get("steel_grout_thick", 30.0)),
                 float(eng.get("steel_floor_slab_thick", 15.0)),
                 eng.get("steel_floor_mesh", "Q257"),
                 eng.get("steel_sandblasting", "Sa 2.5"),
                 int(eng.get("steel_primer_um", 80)),
                 int(eng.get("steel_topcoat_um", 60)),
                 eng.get("steel_fire_prot", "R30"),
                 eng.get("steel_fire_material", "противпожарен интумесцентен премаз")),
            )
            pid = cur.lastrowid

        # Insert lamellas
        for i, lam in enumerate(lamellas):
            con.execute(
                """INSERT INTO project_lamellas
                   (project_id, sort_order, name, floors, system_type,
                    foundation_type, soil_capacity, foundation_dims,
                    columns_dims, walls_thickness, platna, beams, slabs)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (pid, i,
                 lam.get("name", ""),
                 lam.get("floors", ""),
                 lam.get("system_type", ""),
                 lam.get("foundation_type", ""),
                 lam.get("soil_capacity", ""),
                 lam.get("foundation_dims", ""),
                 lam.get("columns", ""),
                 lam.get("walls_thickness", "20"),
                 lam.get("platna", ""),
                 lam.get("beams", ""),
                 lam.get("slabs", "")),
            )
        con.commit()
    return pid


# ── LIST ────────────────────────────────────────────────────────────────

def list_projects() -> list[dict]:
    """Return [{id, name, saved_at, objekt}, ...] sorted newest first."""
    with _conn() as con:
        rows = con.execute(
            "SELECT id, name, saved_at, objekt FROM projects ORDER BY saved_at DESC"
        ).fetchall()
    return [dict(r) for r in rows]


# ── LOAD ────────────────────────────────────────────────────────────────

def load_project(project_id: int) -> tuple[dict, dict, list]:
    """Return (meta, eng, lamellas) dicts matching app.py structure."""
    with _conn() as con:
        row = con.execute(
            "SELECT * FROM projects WHERE id=?", (project_id,)
        ).fetchone()
        if not row:
            return {}, {}, []
        lam_rows = con.execute(
            """SELECT * FROM project_lamellas
               WHERE project_id=? ORDER BY sort_order""",
            (project_id,),
        ).fetchall()

    meta = {
        "objekt":           row["objekt"],
        "lokacija":         row["lokacija"],
        "investor":         row["investor"],
        "teh_broj":         row["teh_broj"],
        "faza":             row["faza"],
        "datum":            row["datum"],
        "designer_name":    row["designer_name"],
        "designer_title":   row["designer_title"],
        "designer_license": row["designer_license"],
        "object_purpose":   row["object_purpose"] or "станбен",
    }

    eng = {
        "norm":           row["norm"],
        "beton":          row["beton"],
        "beton_podloga":  row["beton_podloga"],
        "armatura":       row["armatura"],
        "sloj_podloga":   float(row["sloj_podloga"]),
        "prot_ploca":     row["prot_ploca"],
        "prot_gr_stb":    row["prot_gr_stb"],
        "prot_temel":     row["prot_temel"],
        "seizmicka_zona": row["seizmicka_zona"],
        "Ks":             float(row["Ks"]),
        "Ko":             float(row["Ko"]),
        "Kp":             float(row["Kp"]),
        "sneg":           float(row["sneg"]),
        "veter":          float(row["veter"]),
        "software":       row["software"],
        "humus_depth":         float(row["humus_depth"]   or 40.0),
        "buffer_thickness":    float(row["buffer_thickness"] or 100.0),
        "tampon_layers":       int(row["tampon_layers"] if "tampon_layers" in row.keys() else 2),
        "tampon_compaction":   str(row["tampon_compaction"] if "tampon_compaction" in row.keys() else "95%"),
        "ms_value":            float(row["ms_value"]      or 60.0),
        "lean_concrete_class": row["lean_concrete_class"] or "МБ15",
        "lean_concrete_thick": float(row["lean_concrete_thick"] or 10.0),
        "foundation_concrete":    row["foundation_concrete"] or "МБ30",
        "slab_thickness_ab":      float(row["slab_thickness_ab"]   or 16.0),
        "stair_slab_thickness":   float(row["stair_slab_thickness"] or 15.0) if "stair_slab_thickness" in row.keys() else 15.0,
        "category_object":        row["category_object"]      or "III категорија",
        "Kd":                     float(row["Kd"]               or 1.00),
        "total_seismic_percent":  float(row["total_seismic_percent"] or 5.0),
        "snow_participation":     int(row["snow_participation"]  or 100),
        "period_x":               float(row["period_x"] or 0.30) if "period_x" in row.keys() else 0.30,
        "period_y":               float(row["period_y"] or 0.30) if "period_y" in row.keys() else 0.30,
        "live_load":              float(row["live_load"] or 2.0)  if "live_load" in row.keys() else 2.0,
        "total_height_h":         float(row["total_height_h"] or 8.0) if "total_height_h" in row.keys() else 8.0,
        "max_displacement_x":     float(row["max_displacement_x"] or 5.0) if "max_displacement_x" in row.keys() else 5.0,
        "max_displacement_y":     float(row["max_displacement_y"] or 5.0) if "max_displacement_y" in row.keys() else 5.0,
        "pit_protection_required": bool(row["pit_protection_required"] or 0),
        "structure_type":           row["structure_type"] if "structure_type" in row.keys() else "Објект со повеќе ламели",
        "has_basement":             bool(row["has_basement"] if "has_basement" in row.keys() else 1),
        "hydro_protection_material": row["hydro_protection_material"] if "hydro_protection_material" in row.keys() else "чепчеста мембрана",
        "drainage_pipe_type":       row["drainage_pipe_type"] if "drainage_pipe_type" in row.keys() else "PVC DN 100",
        "drainage_slope":           float(row["drainage_slope"] or 1.0) if "drainage_slope" in row.keys() else 1.0,
        "gravel_fraction":          row["gravel_fraction"] if "gravel_fraction" in row.keys() else "16-32",
        "geotextile_weight":        float(row["geotextile_weight"] or 150.0) if "geotextile_weight" in row.keys() else 150.0,
        "backfill_material":        row["backfill_material"] if "backfill_material" in row.keys() else "песочно-чакалест материјал",
        "layer_thickness":          float(row["layer_thickness"] or 30.0) if "layer_thickness" in row.keys() else 30.0,
        "ms_backfill":              float(row["ms_backfill"] or 30.0) if "ms_backfill" in row.keys() else 30.0,
        "has_groundwater":          bool(row["has_groundwater"] if "has_groundwater" in row.keys() else 0),
        "needs_drainage":           bool(row["needs_drainage"] if "needs_drainage" in row.keys() else 1),
        "concrete_additives":       bool(row["concrete_additives"] if "concrete_additives" in row.keys() else 0),
        "additive_type":            row["additive_type"] if "additive_type" in row.keys() else "кристализатори",
        "extra_waterproof_systems": row["extra_waterproof_systems"] if "extra_waterproof_systems" in row.keys() else "[]",
        "roof_type":                row["roof_type"] if "roof_type" in row.keys() else "Кос дрвен кров",
        "roof_rafter_dims":         row["roof_rafter_dims"] if "roof_rafter_dims" in row.keys() else "10/12",
        "rafter_spacing":           float(row["rafter_spacing"] or 90.0) if "rafter_spacing" in row.keys() else 90.0,
        "roof_post_dims":           row["roof_post_dims"] if "roof_post_dims" in row.keys() else "12/12",
        "anchor_rebar":             row["anchor_rebar"] if "anchor_rebar" in row.keys() else "Ø12",
        "anchor_spacing":           float(row["anchor_spacing"] or 100.0) if "anchor_spacing" in row.keys() else 100.0,
        "flat_roof_type":           row["flat_roof_type"] if "flat_roof_type" in row.keys() else "непрооден",
        "roof_thermal_insulation":  row["roof_thermal_insulation"] if "roof_thermal_insulation" in row.keys() else "XPS 10cm",
        "roof_hydro_material":      row["roof_hydro_material"] if "roof_hydro_material" in row.keys() else "ТПО мембрана",
        "steel_roof_profiles":      row["steel_roof_profiles"] if "steel_roof_profiles" in row.keys() else "IPE 200",
        "steel_purlin_dims":        row["steel_purlin_dims"] if "steel_purlin_dims" in row.keys() else "IPE 120",
        "steel_grade":              row["steel_grade"] if "steel_grade" in row.keys() else "S235",
        "steel_connection_type":    row["steel_connection_type"] if "steel_connection_type" in row.keys() else "заварување",
        "anti_corrosion_fix":       row["anti_corrosion_fix"] if "anti_corrosion_fix" in row.keys() else "антикорозивна боја",
        "roof_cladding_material":   row["roof_cladding_material"] if "roof_cladding_material" in row.keys() else "термопанели",
        # Steel hall fields
        "construction_mode":        row["construction_mode"] if "construction_mode" in row.keys() else "АБ Скелетен систем",
        "steel_modules_x_count":    int(row["steel_modules_x_count"] or 5) if "steel_modules_x_count" in row.keys() else 5,
        "steel_modules_x_spacing":  float(row["steel_modules_x_spacing"] or 6.0) if "steel_modules_x_spacing" in row.keys() else 6.0,
        "steel_span_y":             float(row["steel_span_y"] or 14.0) if "steel_span_y" in row.keys() else 14.0,
        "steel_clear_height":       float(row["steel_clear_height"] or 5.0) if "steel_clear_height" in row.keys() else 5.0,
        "steel_ridge_height":       float(row["steel_ridge_height"] or 6.5) if "steel_ridge_height" in row.keys() else 6.5,
        "steel_columns_profile":    row["steel_columns_profile"] if "steel_columns_profile" in row.keys() else "HEA 200",
        "steel_main_beams":         row["steel_main_beams"] if "steel_main_beams" in row.keys() else "IPE 360",
        "steel_main_beam_type":     row["steel_main_beam_type"] if "steel_main_beam_type" in row.keys() else "Полноѕидни (IPE/HEA)",
        "steel_purlins":            row["steel_purlins"] if "steel_purlins" in row.keys() else "C160",
        "steel_bracing_vert":       row["steel_bracing_vert"] if "steel_bracing_vert" in row.keys() else "CHS 76.1x4",
        "steel_bracing_horiz":      row["steel_bracing_horiz"] if "steel_bracing_horiz" in row.keys() else "CHS 60.3x3.2",
        "steel_conn_grade":         row["steel_conn_grade"] if "steel_conn_grade" in row.keys() else "S235",
        "steel_anchor_count":       int(row["steel_anchor_count"] or 4) if "steel_anchor_count" in row.keys() else 4,
        "steel_anchor_diam":        row["steel_anchor_diam"] if "steel_anchor_diam" in row.keys() else "M24",
        "steel_anchor_grade":       row["steel_anchor_grade"] if "steel_anchor_grade" in row.keys() else "8.8",
        "steel_base_plate":         row["steel_base_plate"] if "steel_base_plate" in row.keys() else "400x400x20",
        "steel_grout_thick":        float(row["steel_grout_thick"] or 30.0) if "steel_grout_thick" in row.keys() else 30.0,
        "steel_floor_slab_thick":   float(row["steel_floor_slab_thick"] or 15.0) if "steel_floor_slab_thick" in row.keys() else 15.0,
        "steel_floor_mesh":         row["steel_floor_mesh"] if "steel_floor_mesh" in row.keys() else "Q257",
        "steel_sandblasting":       row["steel_sandblasting"] if "steel_sandblasting" in row.keys() else "Sa 2.5",
        "steel_primer_um":          int(row["steel_primer_um"] or 80) if "steel_primer_um" in row.keys() else 80,
        "steel_topcoat_um":         int(row["steel_topcoat_um"] or 60) if "steel_topcoat_um" in row.keys() else 60,
        "steel_fire_prot":          row["steel_fire_prot"] if "steel_fire_prot" in row.keys() else "R30",
        "steel_fire_material":      row["steel_fire_material"] if "steel_fire_material" in row.keys() else "противпожарен интумесцентен премаз",
    }

    lamellas = [
        {
            "name":            r["name"],
            "floors":          r["floors"],
            "system_type":     r["system_type"],
            "foundation_type": r["foundation_type"],
            "soil_capacity":   r["soil_capacity"],
            "foundation_dims": r["foundation_dims"],
            "columns":         r["columns_dims"],
            "walls_thickness": r["walls_thickness"],
            "platna":          r["platna"] if "platna" in r.keys() else "",
            "beams":           r["beams"],
            "slabs":           r["slabs"],
        }
        for r in lam_rows
    ]

    return meta, eng, lamellas


# ── DELETE ──────────────────────────────────────────────────────────────

def delete_project(project_id: int):
    with _conn() as con:
        con.execute("DELETE FROM projects WHERE id=?", (project_id,))
        con.commit()
