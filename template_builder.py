"""
template_builder.py
───────────────────
Creates template.docx — a Word document with Jinja2 placeholders
that docxtpl will fill in at render time.

Run once (or whenever the template structure changes):
    python template_builder.py
"""

from docx import Document
from docx.shared import Pt, Cm, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH

TEMPLATE_PATH = "template.docx"
TNR = "Times New Roman"


def _p(doc, text, bold=False, size=11,
       align=WD_ALIGN_PARAGRAPH.JUSTIFY,
       sb=0, sa=6, indent=0, italic=False, color=None):
    """Add a single-run paragraph."""
    para = doc.add_paragraph()
    para.alignment = align
    para.paragraph_format.space_before = Pt(sb)
    para.paragraph_format.space_after  = Pt(sa)
    if indent:
        para.paragraph_format.left_indent = Cm(indent)
    run = para.add_run(text)
    run.bold   = bold
    run.italic = italic
    run.font.size = Pt(size)
    run.font.name = TNR
    if color:
        run.font.color.rgb = RGBColor(*color)
    return para


def _mixed(doc, parts, align=WD_ALIGN_PARAGRAPH.LEFT, sb=0, sa=3):
    """Add a paragraph with mixed bold/regular runs. parts = [(text, bold), ...]"""
    para = doc.add_paragraph()
    para.alignment = align
    para.paragraph_format.space_before = Pt(sb)
    para.paragraph_format.space_after  = Pt(sa)
    for txt, bold in parts:
        run = para.add_run(txt)
        run.bold = bold
        run.font.size = Pt(11)
        run.font.name = TNR
    return para


def _sec1(doc, num, title):
    """Section-1 heading (12pt bold)."""
    _p(doc, f"{num} {title}", bold=True, size=12,
       align=WD_ALIGN_PARAGRAPH.LEFT, sb=10, sa=4)


def _sec2(doc, num, title, indent=0):
    """Section-2 heading (11pt bold)."""
    _p(doc, f"{num} {title}", bold=True,
       align=WD_ALIGN_PARAGRAPH.LEFT, sb=6, sa=3, indent=indent)


def _sec3(doc, num, title):
    """Section-3 heading (11pt bold, indented)."""
    _p(doc, f"{num} {title}", bold=True,
       align=WD_ALIGN_PARAGRAPH.LEFT, sb=4, sa=2, indent=0.5)


def _tbl_cell(cell, text, bold=False, size=9):
    for para in cell.paragraphs:
        for run in para.runs:
            run.clear()
    p = cell.paragraphs[0]
    run = p.add_run(text)
    run.bold = bold
    run.font.size = Pt(size)
    run.font.name = TNR


def create_template(output_path=TEMPLATE_PATH):
    doc = Document()

    # ── Page margins ────────────────────────────────────────────────
    for sec in doc.sections:
        sec.top_margin    = Cm(2.5)
        sec.bottom_margin = Cm(2.5)
        sec.left_margin   = Cm(3.0)
        sec.right_margin  = Cm(2.0)

    # ════════════════════════════════════════════════════════════════
    #  TITLE BLOCK
    # ════════════════════════════════════════════════════════════════
    _p(doc, "ТЕХНИЧКИ ИЗВЕШТАЈ", bold=True, size=14,
       align=WD_ALIGN_PARAGRAPH.CENTER, sa=4)
    _p(doc, "за градежни конструкции", size=12,
       align=WD_ALIGN_PARAGRAPH.CENTER, sa=2)
    _p(doc, "Норматив: {{ norm }}", size=10, italic=True,
       align=WD_ALIGN_PARAGRAPH.CENTER, sa=14)

    # ════════════════════════════════════════════════════════════════
    #  PROJECT META
    # ════════════════════════════════════════════════════════════════
    meta_fields = [
        ("Објект:",     "objekt"),
        ("Локација:",   "lokacija"),
        ("Инвеститор:", "investor"),
        ("Тех. број:",  "teh_broj"),
        ("Фаза:",       "faza"),
        ("Датум:",      "datum"),
    ]
    for label, var in meta_fields:
        _mixed(doc, [(f"{label} ", True), ("{{ " + var + " }}", False)], sa=2)

    doc.add_paragraph()

    # ════════════════════════════════════════════════════════════════
    #  LAMELLA TABLE  (docxtpl tr-repeat)
    # ════════════════════════════════════════════════════════════════
    _p(doc, "Преглед на ламели:", bold=True,
       align=WD_ALIGN_PARAGRAPH.LEFT, sb=6, sa=3)

    # 4 rows: header | for-tag | data | endfor-tag
    # The for-tag and endfor-tag rows get consumed by docxtpl and replaced with
    # Jinja2 {% for %}...{% endfor %} control flow wrapping the data row.
    tbl = doc.add_table(rows=4, cols=5)
    tbl.style = "Table Grid"

    # Row 0 — header
    for cell, h in zip(tbl.rows[0].cells,
                       ["Ламела", "Катност", "Конструктивен систем",
                        "Темелење", "Носивост (kN/m²)"]):
        _tbl_cell(cell, h, bold=True)

    # Row 1 — for-tag control row (entire row replaced by docxtpl with {% for %})
    _tbl_cell(tbl.rows[1].cells[0], "{%tr for unit in structural_units %}")
    for cell in tbl.rows[1].cells[1:]:
        _tbl_cell(cell, "")

    # Row 2 — data row (this row is repeated for each unit)
    for cell, val in zip(tbl.rows[2].cells, [
        "{{ unit.name }}",
        "{{ unit.floors }}",
        "{{ unit.system_type }}",
        "{{ unit.foundation_type }}",
        "{{ unit.soil_capacity }}",
    ]):
        _tbl_cell(cell, val)

    # Row 3 — endfor-tag control row (entire row replaced by docxtpl with {% endfor %})
    _tbl_cell(tbl.rows[3].cells[0], "{%tr endfor %}")
    for cell in tbl.rows[3].cells[1:]:
        _tbl_cell(cell, "")

    doc.add_paragraph()

    # ════════════════════════════════════════════════════════════════
    #  1. ПРИПРЕМНИ РАБОТИ
    # ════════════════════════════════════════════════════════════════
    _sec1(doc, "1.", "ПРИПРЕМНИ РАБОТИ")
    _p(doc, "{{ s1_intro }}", sa=4)

    _sec2(doc, "1.1.", "Претходни испитувања на материјалите")
    _p(doc, "{{ s1_1_text }}", sa=4)

    _sec2(doc, "1.2.", "Организација на градилиштето")
    _p(doc, "{{ s1_2_text }}", sa=4)

    # ════════════════════════════════════════════════════════════════
    #  2. ОБЕЛЕЖУВАЊЕ
    # ════════════════════════════════════════════════════════════════
    _sec1(doc, "2.", "ОБЕЛЕЖУВАЊЕ НА ОБЈЕКТОТ И ГЕОДЕТСКИ МЕРЕЊА")
    _p(doc, "{{ s2_intro }}", sa=4)

    # ════════════════════════════════════════════════════════════════
    #  3. ЗЕМЈАНИ РАБОТИ
    # ════════════════════════════════════════════════════════════════
    _sec1(doc, "3.", "ЗЕМЈАНИ РАБОТИ")
    _p(doc, "{{ s3_intro }}", sa=4)

    _sec2(doc, "3.1.", "Ископ и формирање на градежна јама")
    _p(doc, "{{ s3_1_text }}", sa=4)

    _sec2(doc, "3.2.", "Подготовка на подлога")
    _p(doc, "{{ s3_2_text }}", sa=4)

    # ════════════════════════════════════════════════════════════════
    #  4. БЕТОНСКИ И АБ РАБОТИ
    # ════════════════════════════════════════════════════════════════
    _sec1(doc, "4.", "БЕТОНСКИ И АРМИРАНО-БЕТОНСКИ РАБОТИ")
    _p(doc, "{{ s4_intro_main }}", sa=3)
    _p(doc, "{{ s4_intro_seismic }}", sa=4,
       italic=True, color=(60, 80, 120))  # subtle blue for seismic line

    _sec2(doc, "4.1.", "Општини услови за изведба на бетонски и армирано-бетонски работи")
    _p(doc, "{{ s4_1_text }}", sa=4)

    _sec2(doc, "4.2.", "Изработка на кофражот – оплатирање")
    _p(doc, "{{ s4_2_text }}", sa=4)

    _sec2(doc, "4.3.", "Бетонирање")
    _p(doc, "{{ s4_3_text }}", sa=4)

    _sec3(doc, "4.3.1.", "Претходни испитувања на составните материјали")
    _p(doc, "{{ s4_3_1_text }}", sa=4, indent=0.5)

    _sec3(doc, "4.3.2.", "Производство, транспорт и вградување на бетонот")
    _p(doc, "{{ s4_3_2_text }}", sa=4, indent=0.5)

    _sec3(doc, "4.3.3.", "Нега на вградените бетони")
    _p(doc, "{{ s4_3_3_text }}", sa=4, indent=0.5)

    _sec3(doc, "4.3.4.", "Припрема на подлогата")
    _p(doc, "{{ s4_3_4_text }}", sa=4, indent=0.5)

    _sec3(doc, "4.3.5.", "Армирачки работи")
    _p(doc, "{{ s4_3_5_text }}", sa=4, indent=0.5)

    _sec2(doc, "4.4.", "Заскелување и оплатирање")
    _p(doc, "{{ s4_4_text }}", sa=4)

    # 4.5 — dynamic title (includes подложен слој dimension)
    _p(doc, "4.5. Бетонирање подложен слој д = {{ s4_5_dim }} см.", bold=True,
       align=WD_ALIGN_PARAGRAPH.LEFT, sb=6, sa=3)
    _p(doc, "{{ s4_5_text }}", sa=4)

    _sec2(doc, "4.6.", "Монтирање и демонтирање на оплата")
    _p(doc, "{{ s4_6_text }}", sa=4)

    _sec2(doc, "4.7.", "Бетонирање на темелни греди")
    _p(doc, "{{ s4_7_text }}", sa=4)

    # ════════════════════════════════════════════════════════════════
    #  5. КРОВНА КОНСТРУКЦИЈА
    # ════════════════════════════════════════════════════════════════
    _sec1(doc, "5.", "КРОВНА КОНСТРУКЦИЈА")
    _p(doc, "{{ s5_intro }}", sa=4)

    _sec2(doc, "5.1.", "Изведба на кровна конструкција")
    _p(doc, "{{ s5_1_text }}", sa=4)

    # ════════════════════════════════════════════════════════════════
    #  6. ЗАШТИТА НА БЕТОНИ ВО ДОПИР СО ЗЕМЈА
    # ════════════════════════════════════════════════════════════════
    _sec1(doc, "6.", "ЗАШТИТА НА БЕТОНИ ВО ДОПИР СО ЗЕМЈА")
    _p(doc, "{{ s6_intro }}", sa=4)

    _sec2(doc, "6.1.", "Хидроизолација и заштитна облога")
    _p(doc, "{{ s6_1_text }}", sa=4)

    # ════════════════════════════════════════════════════════════════
    #  7. УРЕДУВАЊЕ НА ТЕРЕНОТ
    # ════════════════════════════════════════════════════════════════
    _sec1(doc, "7.", "УРЕДУВАЊЕ НА ТЕРЕНОТ")
    _p(doc, "{{ s7_intro }}", sa=4)

    _sec2(doc, "7.1.", "Дренажен систем")
    _p(doc, "{{ s7_1_text }}", sa=4)

    _sec2(doc, "7.2.", "Засип и набивање")
    _p(doc, "{{ s7_2_text }}", sa=4)

    # ════════════════════════════════════════════════════════════════
    #  8. АРМИРАНОБЕТОНСКА КОНСТРУКЦИЈА
    # ════════════════════════════════════════════════════════════════
    _sec1(doc, "8.", "АРМИРАНОБЕТОНСКА КОНСТРУКЦИЈА")
    _p(doc, "{{ s8_intro }}", sa=4)

    _sec2(doc, "8.1.", "Темелна конструкција")
    _p(doc, "{{ s8_1_text }}", sa=4)

    _sec2(doc, "8.2.", "Вертикални и хоризонтални елементи")
    _p(doc, "{{ s8_2_text }}", sa=4)

    _sec2(doc, "8.3.", "Квалитет на материјали и изведба")
    _p(doc, "{{ s8_3_text }}", sa=4)

    # ════════════════════════════════════════════════════════════════
    #  9. СЕИЗМИЧКА АНАЛИЗА И ПРЕСМЕТКА
    # ════════════════════════════════════════════════════════════════
    _sec1(doc, "9.", "СЕИЗМИЧКА АНАЛИЗА И ПРЕСМЕТКА")
    _p(doc, "{{ s9_intro }}", sa=4)

    _sec2(doc, "9.1.", "Сеизмички параметри и сили")
    _p(doc, "{{ s9_1_text }}", sa=4)

    # ════════════════════════════════════════════════════════════════
    #  10. ЧЕЛИЧНА КОНСТРУКЦИЈА  (conditional — steel/mixed mode)
    # ════════════════════════════════════════════════════════════════
    # docxtpl paragraph-level conditional: whole paragraph is kept only
    # when the Jinja2 expression evaluates to True.
    _p(doc, "{%p if is_steel_hall %}", sa=0)

    _sec1(doc, "10.", "ЧЕЛИЧНА КОНСТРУКЦИЈА")
    _p(doc, "{{ s_steel_intro }}", sa=4)

    _sec2(doc, "10.1.", "Геометрија и модули")
    _p(doc,
       "Објектот е проектиран како челична хала со димензии "
       "{{ steel_dim_x }} × {{ steel_dim_y }} m. "
       "Конструкцијата е организирана во {{ steel_modules_x }}, "
       "со распон на попречните рами {{ steel_dim_y }} m. "
       "Светлата висина изнесува {{ steel_height_ground }} m, "
       "а висината до слеме {{ steel_height_ridge }} m.",
       sa=4)

    _sec2(doc, "10.2.", "Носечки профили и елементи")
    _mixed(doc, [
        ("Столбови: ", True),  ("{{ steel_columns }}", False), ("  |  ", False),
        ("Носачи: ",  True),   ("{{ steel_main_beam }}", False),
    ], sa=2)
    _mixed(doc, [
        ("Рожници: ", True),   ("{{ steel_purlins }}", False), ("  |  ", False),
        ("Спрегови: ", True),  ("{{ steel_bracing }}", False),
    ], sa=2)
    _mixed(doc, [("Квалитет на челик: ", True), ("{{ steel_grade }}", False)], sa=4)
    _p(doc, "{{ s_steel_elements }}", sa=4)

    _sec2(doc, "10.3.", "Споеви, заварување и анкерни завртки (EN 1090)")
    _p(doc, "{{ s_steel_connections }}", sa=3)
    _p(doc,
       "Врската со темелите се остварува преку анкери {{ anchor_type }} "
       "со квалитет {{ anchor_grade }}. "
       "Лежишна плоча: {{ base_plate_dim }} mm. "
       "Подлевање со безсобивна малтер-маса (Grout): {{ grout_thickness }} mm.",
       sa=4)

    _sec2(doc, "10.4.", "Антикорозивна заштита (ISO 12944)")
    _p(doc, "{{ s_steel_protection }}", sa=3)
    _mixed(doc, [
        ("Вкупна дебелина на заштита: ", True),
        ("{{ paint_thickness }} μm", False),
    ], sa=4)

    _sec2(doc, "10.5.", "Противпожарна заштита (EN 1363)")
    _p(doc, "{{ s_steel_fire }}", sa=4)

    _sec2(doc, "10.6.", "Индустриски под")
    _p(doc,
       "Подна плоча: дебелина {{ floor_slab_thickness }} cm, "
       "армирана со мрежа {{ floor_mesh }}.",
       sa=3)
    _p(doc, "{{ s_steel_floor }}", sa=4)

    _p(doc, "{%p endif %}", sa=0)

    # ════════════════════════════════════════════════════════════════
    #  НАПОМЕНА
    # ════════════════════════════════════════════════════════════════
    _p(doc, "Напомена:", bold=True,
       align=WD_ALIGN_PARAGRAPH.LEFT, sb=12, sa=3)
    _p(doc, "{{ napomena }}", sa=14)

    # ════════════════════════════════════════════════════════════════
    #  SIGNATURE
    # ════════════════════════════════════════════════════════════════
    for txt, bold in [
        ("Составил:",            True),
        ("{{ designer_name }}",  False),
        ("{{ designer_title }}", False),
        ("{{ designer_lic }}",   False),
    ]:
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        p.paragraph_format.space_after = Pt(2)
        run = p.add_run(txt)
        run.bold = bold
        run.font.size = Pt(11)
        run.font.name = TNR

    doc.save(output_path)
    return output_path


if __name__ == "__main__":
    path = create_template()
    print(f"Template saved: {path}")
