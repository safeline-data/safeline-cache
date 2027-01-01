import csv, io, json, sys, urllib.request
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

BASE = "https://www.football-data.co.uk/"
LIGAS = {"E0":"Premier League","SP1":"LaLiga","I1":"Serie A","D1":"Bundesliga","F1":"Ligue 1",
         "N1":"Eredivisie","P1":"Primeira Liga","E1":"Championship","B1":"Bélgica","T1":"Turquía",
         "SC0":"Escocia","SP2":"LaLiga 2","I2":"Serie B","D2":"2. Bundesliga","F2":"Ligue 2","E2":"League One","E3":"League Two"}
TH, MAX = 80, 32
MADRID = ZoneInfo("Europe/Madrid")

def fetch(path):
    req = urllib.request.Request(BASE + path, headers={"User-Agent": "Mozilla/5.0"})
    text = urllib.request.urlopen(req, timeout=30).read().decode("utf-8-sig", "replace")
    rows = list(csv.DictReader(io.StringIO(text)))
    if not rows or "HomeTeam" not in rows[0]:
        raise ValueError("respuesta vacía o no es CSV")
    return [r for r in rows if r.get("HomeTeam")]

def fecha(r):
    s = r["Date"]
    return datetime.strptime(s, "%d/%m/%Y" if len(s) == 10 else "%d/%m/%y")

def n(r, k):
    try: return int(r[k])
    except (KeyError, ValueError, TypeError): return None

def total(a, b):
    def f(m):
        x, y = n(m, a), n(m, b)
        return None if x is None or y is None else x + y
    return f

def side(team, h, a):
    return lambda m: n(m, h if m["HomeTeam"] == team else a)

def count(s, f, cond):
    v = [cond(x) for x in map(f, s) if x is not None]
    return sum(v), len(v)

def pct(k, t): return f"{round(100*k/t, 1):g}% ({k}/{t})"
def ok(k, t): return t > 0 and 100*k/t >= TH

def linea(s, f, lineas, over=True):
    """(línea, texto, cumple). Si ninguna cumple, da la de mayor porcentaje."""
    if count(s, f, lambda v: True)[1] == 0: return None, "N/D", False
    for l in (reversed(lineas) if over else lineas):
        k, t = count(s, f, lambda v: v > l if over else v < l)
        if ok(k, t): return l, f"{'>' if over else '<'}{l} · {pct(k,t)}", True
    l = lineas[0] if over else lineas[-1]
    k, t = count(s, f, lambda v: v > l if over else v < l)
    return l, f"{'>' if over else '<'}{l} · {pct(k,t)} · fuera de safe line", False

def posiciones(res):
    t = {}
    for m in res:
        g, h = n(m, "FTHG"), n(m, "FTAG")
        if g is None or h is None: continue
        for eq, a, b in ((m["HomeTeam"], g, h), (m["AwayTeam"], h, g)):
            x = t.setdefault(eq, [0, 0, 0])
            x[0] += 3 if a > b else 1 if a == b else 0
            x[1] += a - b
            x[2] += a
    return {eq: i+1 for i, eq in enumerate(sorted(t, key=lambda e: t[e], reverse=True))}

def analizar(fx, hist, actual, cuando):
    L, V = fx["HomeTeam"], fx["AwayTeam"]
    h2h = [m for m in hist if {m["HomeTeam"], m["AwayTeam"]} == {L, V}]
    a = [m for m in h2h if m["HomeTeam"] == L][:4]
    b = [m for m in h2h if m["HomeTeam"] == V][:4]
    if len(a) == 4 and len(b) == 4:
        nivel, s, sl, sv = "H2H 4+4", a+b, a+b, a+b
    elif h2h:
        nivel, s, sl, sv = f"H2H parcial ({len(h2h)})", h2h, h2h, h2h
    else:
        def forma(eq, campo):
            gen = [m for m in actual if eq in (m["HomeTeam"], m["AwayTeam"])][:5]
            esp = [m for m in actual if m[campo] == eq][:5]
            return gen + [m for m in esp if m not in gen]
        sl, sv = forma(L, "HomeTeam"), forma(V, "AwayTeam")
        nivel, s = "Liga 5/5/5", sl + [m for m in sv if m not in sl]

    goles = total("FTHG", "FTAG")
    go = linea(s, goles, [1.5, 2.5, 3.5, 4.5])
    gu = linea(s, goles, [2.5, 3.5, 4.5], False)
    t1 = linea(s, total("HTHG", "HTAG"), [0.5, 1.5, 2.5])
    co = linea(s, total("HC", "AC"), [6.5, 7.5, 8.5, 9.5, 10.5, 11.5])
    tiros = [x + 0.5 for x in range(5, 22)]
    rl = linea(sl, side(L, "HS", "AS"), tiros)
    rv = linea(sv, side(V, "HS", "AS"), tiros)

    gv = [x for x in map(goles, s) if x is not None]
    opciones = []
    for i in range(8):
        for j in range(i+1, 9):
            k = sum(i <= x <= j for x in gv)
            if ok(k, len(gv)): opciones.append((j-i, -k, f"{i}-{j} goles · {pct(k,len(gv))}"))

    hc = []
    for eq, ms in ((L, sl), (V, sv)):
        def margen(m, eq=eq):
            g, h = n(m, "FTHG"), n(m, "FTAG")
            if g is None or h is None: return None
            return g-h if m["HomeTeam"] == eq else h-g
        for l in (-1.5, -0.5, 0.5, 1.5):
            k, t = count(ms, margen, lambda v: v + l > 0)
            if t and (ok(k, t) or l == 1.5):
                hc.append((not ok(k, t), l if ok(k, t) else 0, -k/t, eq, l, k, t))
                break
    htxt, h_ok = "N/D", False
    if hc:
        falla, _, _, eq, l, k, t = min(hc)
        h_ok = not falla and l <= 0.5
        htxt = f"A favor de {eq} {l:+} · {pct(k,t)}" + (" · fuera de safe line" if falla else "")

    def ambos(m):
        g, h = n(m, "FTHG"), n(m, "FTAG")
        return None if g is None or h is None else g > 0 and h > 0
    k, t = count(s, ambos, bool)
    btxt, b_ok = "N/D", False
    if t:
        si = 2*k >= t
        x = k if si else t-k
        b_ok = ok(x, t)
        btxt = f"{'Sí' if si else 'No'} {pct(x,t)}" + ("" if b_ok else " · fuera de safe line")

    mercado = []
    if go[2]: mercado.append("Goles " + go[1])
    if gu[2]: mercado.append("Goles " + gu[1])
    if t1[2]: mercado.append("Goles 1T " + t1[1])
    if co[2]: mercado.append("Córners " + co[1])
    if h_ok: mercado.append("Handicap " + htxt)
    if b_ok: mercado.append("Ambos marcan " + btxt)
    pos = posiciones(actual)
    p = lambda e: f"{e} ({pos[e]}º)" if e in pos else e
    total_txt = go[1] if not gu[2] else (gu[1] if not go[2] else f"{go[1]}; {gu[1]}")
    liga = LIGAS[fx["Div"]]
    return {
        "id": f"{fx['Div']}-{cuando:%Y%m%d}-{L}-{V}".replace(" ", "_"),
        "div": fx["Div"], "inicio": cuando.isoformat(), "nota": f"Muestra: {nivel}. Bajas: N/D",
        "fila": {
            "Competición": liga,
            "Hora y Partido": f"{cuando:%d/%m %H:%M} · {p(L)} vs {p(V)}",
            "Total de Goles": total_txt,
            "Intervalo de Goles": min(opciones)[2] if opciones else "N/D",
            "Goles 1T": t1[1], "Remates Local": rl[1], "Remates Visitante": rv[1],
            "Handicap": htxt, "Ambos marcan": btxt,
            "mercado": "; ".join(mercado) or "No apostar"}}

def main():
    ahora = datetime.now(MADRID)
    try:
        fixtures = fetch("fixtures.csv")
    except Exception as e:
        sys.exit(f"Fuente no disponible, se conserva la caché: {e}")
    proximos = []
    for fx in fixtures:
        if fx.get("Div") not in LIGAS: continue
        try:
            d = fecha(fx)
            h, m = map(int, (fx.get("Time") or "").split(":"))
        except ValueError:
            continue
        cuando = d.replace(hour=h, minute=m, tzinfo=ZoneInfo("Europe/London")).astimezone(MADRID)
        if 0 <= (cuando.date() - ahora.date()).days <= 3:
            proximos.append((fx, cuando))
    proximos.sort(key=lambda x: (list(LIGAS).index(x[0]["Div"]), x[1]))

    y = ahora.year if ahora.month >= 7 else ahora.year - 1
    cache, salida, fallidas = {}, [], set()
    for fx, cuando in proximos:
        div = fx["Div"]
        if len(salida) >= MAX: break
        if div not in cache:
            hist, actual = [], []
            for i in range(5):
                a = y - i
                try:
                    r = fetch(f"mmz4281/{a%100:02d}{(a+1)%100:02d}/{div}.csv")
                except Exception as e:
                    print(div, a, e)
                    if i == 0: fallidas.add(div)
                    continue
                r.sort(key=fecha, reverse=True)
                hist += r
                if i == 0: actual = r
            cache[div] = (hist, actual)
        if div not in fallidas:
            salida.append(analizar(fx, *cache[div], cuando))

    try:
        viejo = json.load(open("partidos.json", encoding="utf-8")).get("partidos", [])
    except (OSError, ValueError, AttributeError):
        viejo = []
    salida += [p for p in viejo if p.get("div") in fallidas and p["inicio"][:10] >= f"{ahora:%Y-%m-%d}"]
    if not salida:
        print("Sin partidos nuevos, se conserva la caché.")
             sys.exit(0)
         with open("partidos.json", "w", encoding="utf-8") as f:
        json.dump({"actualizado": ahora.isoformat(timespec="minutes"), "partidos": salida[:MAX]}, f, ensure_ascii=False, indent=1)
    print(len(salida[:MAX]), "partidos guardados")

main()
