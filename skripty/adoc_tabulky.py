"""Tabulky v syntaxi AsciiDoc uvnitř Markdownu extraktu → HTML tabulka (sloučené buňky, zarovnání, hlavička).

V md se tabulka zapíše jako blok kódu s jazykem `adoc-table`:

    ```adoc-table
    [cols="2,1,^1,^1,4",options="header",hrows=2]
    |===
    .2+|Atribut 2+^|Identifikace .2+|Čtení .2+|Poznámka
    |AttrId |Délka
    |ApplicationContextMark |N/A |16 |ano |inicializace (VST)
    |===
    ```

Podporovaná podmnožina AsciiDoc:
- atributy tabulky: cols (počet sloupců, `3*`, relativní šířky, zarovnání `<` `^` `>` a svislé `.<` `.^` `.>`,
  styl sloupce `h` = záhlaví řádku), options="header" / %header (1. řádek je záhlaví), vlastní hrows=N
  (počet řádků záhlaví), options="noheader" / %noheader;
- specifikace buňky před `|`: `N+` colspan, `.N+` rowspan, `N.M+` obojí, `N*` opakování buňky,
  zarovnání `<` `^` `>`, svislé `.<` `.^` `.>`, styl `h` (buňka záhlaví);
- bez explicitní volby header: první řádek je záhlaví, pokud za ním v bloku následuje prázdný řádek (jako v Asciidoctoru);
- obsah buňky: *tučně*, _kurzíva_, `kód`, ^horní^, ~dolní~ index, `\\|` = svislítko, ` +` na konci = zalomení řádku.
Výsledné HTML zpracuje pandoc (Word) i md2web (StandardLand) stejně jako ručně psanou HTML tabulku.
"""
import html as _html
import re

BLOK = re.compile(r'(?ms)^```adoc-table[ \t]*\n(.*?)^```[ \t]*$')
SPEC = re.compile(r'(?:(\d+)\*|(\d+)?(?:\.(\d+))?\+)?([<^>])?(?:\.([<^>]))?([ahmdels])?$')
ZAR = {'<': 'left', '^': 'center', '>': 'right'}
SVISLE = {'<': 'top', '^': 'middle', '>': 'bottom'}


def _atributy(radek):
    """[cols="…",options="header",hrows=2] nebo [%header,cols=…] → slovník."""
    a = {}
    vnitrek = radek.strip()[1:-1]
    for m in re.finditer(r'(%\w+)|(\w+)\s*=\s*("([^"]*)"|[^,]*)', vnitrek):
        if m.group(1):
            a.setdefault('options', set()).add(m.group(1)[1:])
        else:
            klic, hodnota = m.group(2), (m.group(4) if m.group(4) is not None else m.group(3)).strip()
            if klic == 'options':
                a.setdefault('options', set()).update(x.strip() for x in hodnota.split(','))
            else:
                a[klic] = hodnota
    return a


def _sloupce(cols):
    """cols="2,^1,<3" / "3*" / "3*^" → seznam (šířka, zarovnání, svislé, styl)."""
    vysledek = []
    for cast in [c.strip() for c in cols.split(',') if c.strip()]:
        m = re.fullmatch(r'(?:(\d+)\*)?([<^>])?(?:\.([<^>]))?(\d+)?%?([ahmdels])?', cast)
        if not m:
            raise ValueError(f'neznámá specifikace sloupce: {cast}')
        pocet = int(m.group(1)) if m.group(1) else 1
        vysledek += [(int(m.group(4) or 1), m.group(2), m.group(3), m.group(5))] * pocet
    return vysledek


def _inline(t):
    """Obsah buňky AsciiDoc → HTML (escapování a základní formátování)."""
    t = _html.escape(t.strip(), quote=False)
    kody = []
    t = re.sub(r'`([^`]+)`', lambda m: kody.append(m[1]) or f'\x00{len(kody) - 1}\x00', t)
    t = re.sub(r'(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])', r'<strong>\1</strong>', t)
    t = re.sub(r'(?<![\w_])_(?!\s)(.+?)(?<!\s)_(?![\w_])', r'<em>\1</em>', t)
    t = re.sub(r'\^(\S+?)\^', r'<sup>\1</sup>', t)
    t = re.sub(r'~(\S+?)~', r'<sub>\1</sub>', t)
    t = re.sub(r' \+\n', '<br/>', t)
    t = t.replace('\n', ' ')
    t = re.sub(r'\x00(\d+)\x00', lambda m: f'<code>{kody[int(m[1])]}</code>', t)
    return t


def _bunky(telo):
    """Text mezi |=== → seznam (spec, text, konec_radku_v_zdroji)."""
    # svislítko escapované \| dočasně nahradit
    telo = telo.replace('\\|', '\x01')
    bunky = []
    # rozdělit na buňky: specifikace bezprostředně před | (na začátku řádku nebo po mezeře)
    vzor = re.compile(r'(?:(?<=\s)|^)((?:\d+\*|\d*(?:\.\d+)?\+)?[<^>]?(?:\.[<^>])?[ahmdels]?)\|', re.M)
    pozice = [(m.start(), m.end(), m.group(1)) for m in vzor.finditer(telo)]
    for i, (zac, kon, spec) in enumerate(pozice):
        dalsi = pozice[i + 1][0] if i + 1 < len(pozice) else len(telo)
        text = telo[kon:dalsi]
        prazdny_radek_za = bool(re.search(r'\n[ \t]*\n', text))
        bunky.append((spec, text.replace('\x01', '|').strip('\n').rstrip(), prazdny_radek_za))
    return bunky


def na_html(zdroj):
    """Obsah bloku adoc-table → <table>…</table>."""
    radky = zdroj.strip('\n').split('\n')
    attr = {}
    if radky and radky[0].strip().startswith('['):
        attr = _atributy(radky.pop(0))
    if not radky or radky[0].strip() != '|===' or radky[-1].strip() != '|===':
        raise ValueError('tabulka musí být ohraničená řádky |===')
    telo = '\n'.join(radky[1:-1])
    bunky = _bunky(telo)
    moznosti = attr.get('options', set())

    sloupce = _sloupce(attr['cols']) if 'cols' in attr else None
    if sloupce is None:                          # počet sloupců podle prvního řádku zdroje
        prvni = telo.lstrip('\n').split('\n', 1)[0]
        n = sum(int(re.match(r'(\d+)', s).group(1)) if re.match(r'\d+\+', s) else 1
                for s, _, _ in _bunky(prvni))
        sloupce = [(1, None, None, None)] * n
    n = len(sloupce)

    # rozvinout opakované buňky N*
    rozvinute = []
    for spec, text, mezera in bunky:
        m = SPEC.match(spec)
        if not m:
            raise ValueError(f'neznámá specifikace buňky: {spec}|')
        if m.group(1):
            rozvinute += [(re.sub(r'^\d+\*', '', spec), text, False)] * (int(m.group(1)) - 1)
            spec = re.sub(r'^\d+\*', '', spec)
        rozvinute.append((spec, text, mezera))

    # skládání do řádků podle obsazenosti mřížky (rowspan přesahuje do dalších řádků)
    radky_html, obsazeno, radek, sloupec, mezera_po = [], {}, [], 0, []
    def dalsi_volny(r, s):
        while s < n and obsazeno.get((r, s)):
            s += 1
        return s
    r = 0
    sloupec = dalsi_volny(r, 0)
    for spec, text, mezera in rozvinute:
        m = SPEC.match(spec)
        cs = int(m.group(2)) if m.group(2) else 1
        rs = int(m.group(3)) if m.group(3) else 1
        h = m.group(4) or (sloupce[sloupec][1] if sloupec < n else None)
        v = m.group(5) or (sloupce[sloupec][2] if sloupec < n else None)
        styl = m.group(6) or (sloupce[sloupec][3] if sloupec < n else None)
        if sloupec + cs > n:
            raise ValueError(f'buňka „{text[:30]}“ přesahuje {n} sloupců (řádek {r + 1})')
        for i in range(rs):
            for j in range(cs):
                obsazeno[(r + i, sloupec + j)] = True
        radek.append((text, cs, rs, h, v, styl))
        sloupec = dalsi_volny(r, sloupec + cs)
        if sloupec >= n:
            radky_html.append(radek); mezera_po.append(mezera)
            radek, r = [], r + 1
            sloupec = dalsi_volny(r, 0)
    if radek:
        raise ValueError(f'neúplný poslední řádek tabulky (řádek {r + 1})')

    if 'hrows' in attr:
        hlavicka = int(attr['hrows'])
    elif 'header' in moznosti:
        hlavicka = 1
    elif 'noheader' in moznosti:
        hlavicka = 0
    else:
        hlavicka = 1 if mezera_po and mezera_po[0] else 0

    sirky = [s[0] for s in sloupce]
    celkem = sum(sirky)
    out = ['<table>' if hlavicka else '<table class="bez-hlavicky">', '<colgroup>']
    out += [f'<col style="width: {100 * w / celkem:.0f}%" />' for w in sirky]
    out.append('</colgroup>')
    for i, rad in enumerate(radky_html):
        if i == 0 and hlavicka:
            out.append('<thead>')
        if i == hlavicka:
            out.append('<tbody>')
        out.append('<tr>')
        for text, cs, rs, h, v, styl in rad:
            tag = 'th' if (i < hlavicka or styl == 'h') else 'td'
            a = ''
            if cs > 1: a += f' colspan="{cs}"'
            if rs > 1: a += f' rowspan="{rs}"'
            st = []
            if h: a += f' align="{ZAR[h]}"'; st.append(f'text-align: {ZAR[h]}')
            if v: st.append(f'vertical-align: {SVISLE[v]}')
            if st: a += ' style="' + '; '.join(st) + '"'
            out.append(f'<{tag}{a}>{_inline(text)}</{tag}>')
        out.append('</tr>')
        if i == hlavicka - 1:
            out.append('</thead>')
    if len(radky_html) > hlavicka:
        out.append('</tbody>')
    out.append('</table>')
    return '\n'.join(out)


def nahrad(text):
    """Všechny bloky ```adoc-table v Markdownu nahradí HTML tabulkou."""
    return BLOK.sub(lambda m: na_html(m.group(1)), text)


if __name__ == '__main__':
    import sys
    from pathlib import Path
    for p in sys.argv[1:]:
        t = Path(p).read_text(encoding='utf-8')
        for m in BLOK.finditer(t):
            print(na_html(m.group(1)), end='\n\n')
