"""Actualiza data/prices.json para el Simulador de Portafolios Evolve.

- Precios de cierre ajustados por dividendos y splits (Yahoo Finance chart API) de los ETFs del universo y
  USD/MXN. Se descarga SIEMPRE la historia completa: Yahoo reescala todo el adjclose en cada ex-dividend o
  split, así que mezclar historia vieja con días nuevos rompería el total return.
- CAPVX: el sitio oficial no admite descargas automatizadas. Se reconstruye en cada corrida con:
    * data/seed_core_custom.json (repo Core-Custom-Portfolios): NAV diario hasta dic-2025; proxy PSP antes del
      20-sep-2024;
    * data/capvx_monthly_official.json: rendimientos mensuales oficiales del factsheet (2026 en adelante);
    * data/capvx_nav_manual.json: NAV diarios capturados a mano después del último mes oficial.
- Solo librería estándar (corre en GitHub Actions sin instalar nada).

Uso:  python scripts/update_data.py
"""
import json
import sys
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PRICES = ROOT / "data" / "prices.json"
SEED = ROOT / "data" / "seed_core_custom.json"
CAPVX_MANUAL = ROOT / "data" / "capvx_nav_manual.json"
CAPVX_MONTHLY = ROOT / "data" / "capvx_monthly_official.json"
CAPVX_CUT = "2025-12-31"  # hasta aquí el seed trae NAV diarios reales; después interpolaba entre puntos sueltos
START = "2021-08-30"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"

# Universo: productos Evolve + bloques de construcción + benchmarks. "MXN=X" = USD/MXN.
TICKERS = [
    "SPY", "ACWI", "VGT", "XLK", "XLV", "EWJ", "CNYA", "IGF", "MRVL", "CLS",    # Core/Custom (IGF = proxy de INFR)
    "FJP", "GRID", "FTXL", "CIBR", "TDIV", "SDVY", "AIRR", "FCG", "FEP", "FDD",  # First Trust
    "EWW", "EFA", "EEM",                                                          # regiones
    "AGG", "IEF", "TLT", "LQD", "HYG", "BKLN", "BIL",                             # renta fija / crédito
    "GLD", "PSP",                                                                 # oro / private equity listado
    "IWM", "VGK", "TIP", "EMB", "VNQ", "DBC",                                     # bloques para el portafolio optimizado
    "V", "OXY", "UBER", "CRH", "LRCX", "ANT",                                     # acciones de Mi portafolio (satélite)
    "MXN=X",
]
# Si alguno de estos falla, la corrida termina con error (no se publica un archivo incompleto).
CRITICAL = {"SPY", "AGG", "IEF", "ACWI", "MXN=X", "VGT", "XLV", "XLK", "EWJ", "CNYA", "IGF"}


def bar_date(t: int) -> str:
    """Fecha de la barra. Yahoo marca las barras diarias en la apertura local: ETFs de EUA ~13:30-14:30 UTC;
    MXN=X a medianoche de Londres (23:00 UTC del día previo en horario de verano). +6 h deja ambos en su día."""
    return (datetime.fromtimestamp(t, tz=timezone.utc) + timedelta(hours=6)).strftime("%Y-%m-%d")


def yahoo(ticker: str) -> dict:
    p1 = int(datetime.strptime(START, "%Y-%m-%d").replace(tzinfo=timezone.utc).timestamp())
    now = int(time.time())
    url = (f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.request.quote(ticker)}"
           f"?period1={p1}&period2={now}&interval=1d&events=div%2Csplit")
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        js = json.load(r)
    res = js["chart"]["result"][0]
    ts = res.get("timestamp") or []
    quote = res["indicators"]["quote"][0]
    if not ts or "close" not in quote:
        raise ValueError("sin precios")
    close = quote["close"]
    adj = (res["indicators"].get("adjclose") or [{}])[0].get("adjclose")
    # Barra de hoy con la sesión abierta: es un precio en vivo, no un cierre. Se descarta.
    reg = (res["meta"].get("currentTradingPeriod") or {}).get("regular") or {}
    open_bar_date = bar_date(reg["start"]) if reg.get("end") and now < reg["end"] + 15 * 60 else None
    out = {}
    for i, t in enumerate(ts):
        v = adj[i] if adj and adj[i] is not None else close[i]
        d = bar_date(t)
        if v is None or d == open_bar_date:
            continue
        out[d] = round(v, 4)
    return out


def build_capvx(seed_capvx: dict, dates: list) -> dict:
    """NAV reales del seed hasta CAPVX_CUT; después, rendimientos mensuales oficiales (interpolación geométrica
    dentro de cada mes) y, al final, los NAV diarios capturados a mano.
    Nota: el encadenado de rendimiento total coincide con el NAV publicado mientras no haya distribuciones
    (verificado: 11.04 × (1 + 8.33% YTD al 25-nov-2026) = 11.96 = NAV del 25-nov). Si el fondo distribuye,
    ajustar los NAV manuales posteriores por la distribución."""
    s = {d: v for d, v in seed_capvx.items() if d <= CAPVX_CUT}
    base_d = max(s)
    level = s[base_d]
    monthly = {k: v for k, v in json.loads(CAPVX_MONTHLY.read_text(encoding="utf-8")).items() if not k.startswith("_")} \
        if CAPVX_MONTHLY.exists() else {}
    months = sorted(monthly)
    expect = base_d[:7]
    for ym in months:  # validar meses consecutivos: un mes faltante se perdería en silencio
        y, m = map(int, expect.split("-"))
        expect = f"{y + (m == 12)}-{1 if m == 12 else m + 1:02d}"
        if ym != expect:
            raise ValueError(f"capvx_monthly_official.json: falta {expect} (siguiente encontrado: {ym})")
    manual = json.loads(CAPVX_MANUAL.read_text(encoding="utf-8")) if CAPVX_MANUAL.exists() else {}
    anchors = [(base_d, level)]
    for ym in months:
        month_days = [d for d in dates if d[:7] == ym]
        if not month_days:
            continue
        level *= 1 + monthly[ym] / 100
        anchors.append((month_days[-1], level))
    last_official = anchors[-1][0]
    for d in sorted(manual):
        if d > last_official:
            anchors.append((d, float(manual[d])))
    for (d0, v0), (d1, v1) in zip(anchors, anchors[1:]):
        seg = [d for d in dates if d0 < d <= d1]
        for k, d in enumerate(seg, 1):
            s[d] = round(v0 * (v1 / v0) ** (k / len(seg)), 4)
    return s


def main():
    prices, errors, last_real = {}, [], {}
    for tk in TICKERS:
        try:
            prices[tk] = yahoo(tk)
        except Exception as e:  # fuente caída / ticker sin datos: seguir con los demás y decidir al final
            errors.append(f"{tk}: {e}")
        time.sleep(0.4)
    failed = {e.split(":")[0] for e in errors}
    if failed & CRITICAL or len(failed) > 5:
        print(f"ABORTADO: fallaron {sorted(failed)}; no se modificó {PRICES.name}.")
        sys.exit(1)

    dates = sorted(d for d in prices["SPY"] if d >= START)  # calendario de EUA
    seed = json.loads(SEED.read_text(encoding="utf-8"))
    prices["CAPVX"] = build_capvx(seed["prices"]["CAPVX"], dates)
    dset = set(dates)
    for tk, s in prices.items():
        real = [d for d in s if d in dset]
        last_real[tk] = max(real) if real else None
        last, filled = None, {}
        for d in sorted(dset | set(s)):  # forward-fill sobre el calendario de EUA
            if d in s:
                last = s[d]
            if d in dset and last is not None:
                filled[d] = last
        prices[tk] = filled

    new = {"dates": dates, "prices": prices}
    if PRICES.exists():
        old = json.loads(PRICES.read_text(encoding="utf-8"))
        if old.get("dates") == dates and old.get("prices") == prices:
            print("Sin cambios: no hay sesión nueva disponible.")
            return
    new["updated"] = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    new["last_real"] = last_real
    new["notes"] = {
        "fuente": "Yahoo Finance (cierre ajustado por dividendos y splits, no oficial)",
        "capvx": "Hasta 2025: NAV diario (proxy PSP antes del 20-sep-2024). 2026: rendimientos mensuales oficiales "
                 "del factsheet interpolados dentro del mes, y NAV diarios capturados a mano después del último mes oficial",
        "errores_ultima_corrida": errors,
    }
    PRICES.write_text(json.dumps(new, separators=(",", ":")), encoding="utf-8")
    print(f"OK {len(dates)} fechas, {dates[0]} a {dates[-1]}; errores: {errors or 'ninguno'}")


if __name__ == "__main__":
    main()
