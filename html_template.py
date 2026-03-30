"""
html_template.py — Jinja2 HTML template for report preview.
Same context dict as docxtpl (build_context() from app.py).
"""

from jinja2 import Environment, BaseLoader

HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="mk">
<head>
<meta charset="UTF-8">
<style>
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body {
    font-family: "Times New Roman", Times, serif;
    font-size: 11pt;
    line-height: 1.55;
    color: #111;
    background: #fff;
    max-width: 820px;
    margin: 0 auto;
    padding: 2.5cm 2cm 2.5cm 3cm;
  }

  /* ── Title block ─────────────────────────────────────── */
  .doc-title      { text-align: center; font-size: 16pt; font-weight: bold; margin-bottom: 4pt; }
  .doc-subtitle   { text-align: center; font-size: 13pt; margin-bottom: 4pt; }
  .doc-norm       { text-align: center; font-size: 10pt; font-style: italic; color: #555;
                    border-bottom: 1px solid #ccc; margin-bottom: 14pt; padding-bottom: 6pt; }

  /* ── Meta key-value ──────────────────────────────────── */
  .meta-table     { border-collapse: collapse; margin-bottom: 14pt; }
  .meta-table td  { padding: 1pt 8pt 1pt 0; vertical-align: top; }
  .meta-label     { font-weight: bold; white-space: nowrap; }

  /* ── Lamella table ───────────────────────────────────── */
  .section-label  { font-weight: bold; font-size: 11pt;
                    margin: 10pt 0 4pt 0; }
  .lam-table      { border-collapse: collapse; width: 100%; margin-bottom: 14pt; font-size: 9pt; }
  .lam-table th   { background: #dce3ef; border: 1px solid #aaa;
                    padding: 4pt 6pt; font-weight: bold; text-align: left; }
  .lam-table td   { border: 1px solid #aaa; padding: 3pt 6pt; vertical-align: top; }
  .lam-table tr:nth-child(even) td { background: #f7f8fc; }

  /* ── Section headings ────────────────────────────────── */
  h2 {
    font-size: 12pt; font-weight: bold;
    margin: 18pt 0 5pt 0;
    border-bottom: 1px solid #ddd;
    padding-bottom: 2pt;
  }
  h3 {
    font-size: 11pt; font-weight: bold;
    margin: 10pt 0 3pt 0;
  }
  h4 {
    font-size: 11pt; font-weight: bold;
    margin: 8pt 0 2pt 1cm;
  }
  p  { text-align: justify; margin-bottom: 5pt; }
  .indent { margin-left: 1cm; }

  /* ── Seismic line ────────────────────────────────────── */
  .seismic { font-style: italic; color: #3c5078; }

  /* ── Напомена ────────────────────────────────────────── */
  .note-block {
    border-left: 3px solid #c0392b;
    background: #fdf5f5;
    padding: 6pt 10pt;
    margin-top: 18pt;
    margin-bottom: 14pt;
  }
  .note-label { font-weight: bold; }

  /* ── Signature ───────────────────────────────────────── */
  .signature { text-align: right; margin-top: 30pt; line-height: 1.8; }
  .sig-label { font-weight: bold; }

  /* ── Print ───────────────────────────────────────────── */
  @media print {
    body { padding: 0; max-width: 100%; }
    h2   { page-break-after: avoid; }
  }
</style>
</head>
<body>

<!-- ═══════ TITLE ════════════════════════════════════════════════════ -->
<p class="doc-title">ТЕХНИЧКИ ИЗВЕШТАЈ</p>
<p class="doc-subtitle">за градежни конструкции</p>
<p class="doc-norm">Норматив: {{ norm }}</p>

<!-- ═══════ META ═════════════════════════════════════════════════════ -->
<table class="meta-table">
  <tr><td class="meta-label">Објект:</td>    <td>{{ objekt }}</td></tr>
  <tr><td class="meta-label">Локација:</td>  <td>{{ lokacija }}</td></tr>
  <tr><td class="meta-label">Инвеститор:</td><td>{{ investor }}</td></tr>
  <tr><td class="meta-label">Тех. број:</td> <td>{{ teh_broj }}</td></tr>
  <tr><td class="meta-label">Фаза:</td>      <td>{{ faza }}</td></tr>
  <tr><td class="meta-label">Датум:</td>     <td>{{ datum }}</td></tr>
</table>

<!-- ═══════ LAMELLA TABLE ════════════════════════════════════════════ -->
{% if is_multi_lamella %}
<p class="section-label">Преглед на ламели:</p>
{% else %}
<p class="section-label">Преглед на објект:</p>
{% endif %}
<table class="lam-table">
  <thead>
    <tr>
      <th>{% if is_multi_lamella %}Ламела{% else %}Објект{% endif %}</th>
      <th>Катност</th><th>Конструктивен систем</th>
      <th>Темелење</th><th>Носивост тло (kN/m²)</th>
    </tr>
  </thead>
  <tbody>
    {% for unit in structural_units %}
    <tr>
      <td>{{ unit.name }}</td>
      <td>{{ unit.floors }}</td>
      <td>{{ unit.system_type }}</td>
      <td>{{ unit.foundation_type }}</td>
      <td>{{ unit.soil_capacity }}</td>
    </tr>
    {% endfor %}
  </tbody>
</table>

<!-- ═══════ 1. ПРИПРЕМНИ РАБОТИ ══════════════════════════════════════ -->
<h2>1. ПРИПРЕМНИ РАБОТИ</h2>
<p>{{ s1_intro }}</p>
<h3>1.1. Претходни испитувања на материјалите</h3>
<p style="white-space: pre-line;">{{ s1_1_text }}</p>
<h3>1.2. Организација на градилиштето</h3>
<p>{{ s1_2_text }}</p>

<!-- ═══════ 2. ОБЕЛЕЖУВАЊЕ ═══════════════════════════════════════════ -->
<h2>2. ОБЕЛЕЖУВАЊЕ НА ОБЈЕКТОТ И ГЕОДЕТСКИ МЕРЕЊА</h2>
<p>{{ s2_intro }}</p>

<!-- ═══════ 3. ЗЕМЈАНИ РАБОТИ ════════════════════════════════════════ -->
<h2>3. ЗЕМЈАНИ РАБОТИ</h2>
<p>{{ s3_intro }}</p>
<h3>3.1. Ископ и формирање на градежна јама</h3>
<p>{{ s3_1_text }}</p>
<h3>3.2. Подготовка на подлога</h3>
<p>{{ s3_2_text }}</p>

<!-- ═══════ 4. БЕТОНСКИ И АБ РАБОТИ ══════════════════════════════════ -->
<h2>4. БЕТОНСКИ И АРМИРАНО-БЕТОНСКИ РАБОТИ</h2>
<p>{{ s4_intro_main }}</p>
<p class="seismic">{{ s4_intro_seismic }}</p>

<h3>4.1. Општини услови за изведба на бетонски и армирано-бетонски работи</h3>
<p>{{ s4_1_text }}</p>

<h3>4.2. Изработка на кофражот – оплатирање</h3>
<p>{{ s4_2_text }}</p>

<h3>4.3. Бетонирање</h3>
<p>{{ s4_3_text }}</p>

<h4>4.3.1. Претходни испитувања на составните материјали</h4>
<p class="indent">{{ s4_3_1_text }}</p>

<h4>4.3.2. Производство, транспорт и вградување на бетонот</h4>
<p class="indent">{{ s4_3_2_text }}</p>

<h4>4.3.3. Нега на вградените бетони</h4>
<p class="indent">{{ s4_3_3_text }}</p>

<h4>4.3.4. Припрема на подлогата</h4>
<p class="indent">{{ s4_3_4_text }}</p>

<h4>4.3.5. Армирачки работи</h4>
<p class="indent">{{ s4_3_5_text }}</p>

<h3>4.4. Заскелување и оплатирање</h3>
<p>{{ s4_4_text }}</p>

<h3>4.5. Бетонирање подложен слој д = {{ s4_5_dim }} см.</h3>
<p>{{ s4_5_text }}</p>

<h3>4.6. Монтирање и демонтирање на оплата</h3>
<p>{{ s4_6_text }}</p>

<h3>4.7. Бетонирање на темелни греди</h3>
<p>{{ s4_7_text }}</p>

<!-- ═══════ 5. КРОВНА КОНСТРУКЦИЈА ═══════════════════════════════════ -->
<h2>5. КРОВНА КОНСТРУКЦИЈА</h2>
<p>{{ s5_intro }}</p>
<h3>5.1. Изведба на кровна конструкција</h3>
<p>{{ s5_1_text }}</p>

<!-- ═══════ 6. ЗАШТИТА НА БЕТОНИ ════════════════════════════════════ -->
<h2>6. ЗАШТИТА НА БЕТОНИ ВО ДОПИР СО ЗЕМЈА</h2>
<p>{{ s6_intro }}</p>
<h3>6.1. Хидроизолација и заштитна облога</h3>
<p>{{ s6_1_text }}</p>

<!-- ═══════ 7. УРЕДУВАЊЕ НА ТЕРЕНОТ ═════════════════════════════════ -->
<h2>7. УРЕДУВАЊЕ НА ТЕРЕНОТ</h2>
<p>{{ s7_intro }}</p>
<h3>7.1. Дренажен систем</h3>
<p>{{ s7_1_text }}</p>
<h3>7.2. Засип и набивање</h3>
<p style="white-space: pre-line;">{{ s7_2_text }}</p>

<!-- ═══════ 8. АБ КОНСТРУКЦИЈА ═════════════════════════════════════ -->
<h2>8. АРМИРАНОБЕТОНСКА КОНСТРУКЦИЈА</h2>
<p>{{ s8_intro }}</p>
<h3>8.1. Темелна конструкција</h3>
<p>{{ s8_1_text }}</p>
<h3>8.2. Вертикални и хоризонтални елементи</h3>
<p>{{ s8_2_text }}</p>
<h3>8.3. Квалитет на материјали и изведба</h3>
<p style="white-space: pre-line;">{{ s8_3_text }}</p>

<!-- ═══════ 9. СЕИЗМИЧКА АНАЛИЗА ═══════════════════════════════════ -->
<h2>9. СЕИЗМИЧКА АНАЛИЗА И ПРЕСМЕТКА</h2>
<p style="white-space: pre-line;">{{ s9_intro }}</p>
<h3>9.1. Сеизмички параметри и сили</h3>
<p style="white-space: pre-line;">{{ s9_1_text }}</p>

<!-- ═══════ НАПОМЕНА ══════════════════════════════════════════════════ -->
<div class="note-block">
  <span class="note-label">Напомена: </span>{{ napomena }}
</div>

<!-- ═══════ SIGNATURE ════════════════════════════════════════════════ -->
<div class="signature">
  <p class="sig-label">Составил:</p>
  <p>{{ designer_name }}</p>
  <p>{{ designer_title }}</p>
  {% if designer_lic %}<p>{{ designer_lic }}</p>{% endif %}
</div>

</body>
</html>"""


_env = Environment(loader=BaseLoader(), autoescape=False)
_tpl = _env.from_string(HTML_TEMPLATE)


def render_html(ctx: dict) -> str:
    """Render the HTML template with the given context dict."""
    return _tpl.render(**ctx)
