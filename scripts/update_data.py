"""Actualiza data/prices.json para el Simulador de Portafolios Evolve.

- Precios de cierre ajustados (Yahoo Finance chart API) de los ETFs del universo y USD/MXN.
- CAPVX: serie empalmada del repo Core-Custom-Portfolios (data/seed_core_custom.json; proxy PSP antes
  del 20-sep-2024) + NAV capturados a mano en data/capvx_nav_manual.json. No se descarga del sitio
  oficial porque no admite acceso automatizado.
- Sin dependencias externas (solo librería estándar) para correr en GitHub Actions.

Uso:  python scripts/update_data.py            (incremental, últimos 30 días)
      python scripts/update_data.py --full     (reconstruye desde 2021-08-30)
"""
import json
import re
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PRICES = ROOT / "data" / "prices.json"
SEED = ROOT / "data" / "seed_core_custom.json"
START = "2021-08-30"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"

# Universo: productos Evolve + bloques de construcción + benchmarks. "MXN=X" = USD/MXN.
TICKERS = [
    "SPY", "ACWI", "VGT", "XLK", "XLV", "EWJ", "CNYA", "INFR", "MRVL", "CLS",   # Core/Custom
    "FJP", "GRID", "FTXL", "CIBR", "TDIV", "SDVY", "AIRR", "FCG", "FEP", "FDD",  # First Trust
    "EWW", "EFA", "EEM",                                                          # regiones
    "AGG", "IEF", "TLT", "LQD", "HYG", "BKLN", "BIL",                             # renta fija / crédito
    "GLD", "PSP",                                                                 # oro / private equity listado
    "MXN=X",
]


def yahoo(ticker: str, period1: int) -> dict:
    now = int(time.time())
    url = (f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.request.quote(ticker)}"
           f"?period1={period1}&period2={now}&interval=1d&events=div%2Csplit")
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        js = json.load(r)
    res = js["chart"]["result"][0]
    ts = res.get("timestamp") or []
    close = res["indicators"]["quote"][0]["close"]
    adj = res["indicators"].get("adjclose", [{}])[0].get("adjclose")
    out = {}
    for i, t in enumerate(ts):
        v = adj[i] if adj and adj[i] is not None else close[i]
        if v is None:
            continue
        out[datetime.fromtimestamp(t, tz=timezone.utc).strftime("%Y-%m-%d")] = round(v, 4)
    return out


CAPVX_MANUAL = ROOT / "data" / "capvx_nav_manual.json"  # {"AAAA-MM-DD": nav} capturado a mano del sitio oficial


def main(full: bool):
    data = {"dates": [], "prices": {}, "capvx": {}, "updated": None, "notes": {}}
    if PRICES.exists() and not full:
        data = json.loads(PRICES.read_text(encoding="utf-8"))
    p1 = int(datetime.strptime(START, "%Y-%m-%d").replace(tzinfo=timezone.utc).timestamp()) if full or not data["prices"] \
        else int(time.time()) - 30 * 86400
    errors = []
    for tk in TICKERS:
        try:
            s = yahoo(tk, p1)
            data["prices"].setdefault(tk, {}).update(s)
        except Exception as e:  # fuente caída / ticker sin datos: seguir con los demás
            errors.append(f"{tk}: {e}")
        time.sleep(0.4)
    # CAPVX: serie empalmada del repo Core-Custom (incluye proxy PSP antes del 20-sep-2024) + NAV oficial.
    if SEED.exists():
        seed = json.loads(SEED.read_text(encoding="utf-8"))
        if full or not data.get("capvx"):
            data["capvx"] = dict(seed["prices"]["CAPVX"])
        # Respaldo: si Yahoo falla para un ticker que está en el seed (p.ej. INFR), completar con el seed.
        for tk, s in seed["prices"].items():
            if tk != "CAPVX":
                cur = data["prices"].setdefault(tk, {})
                for d, v in s.items():
                    cur.setdefault(d, v)
    if len(errors) > len(TICKERS) // 2:  # red caída: no sobrescribir el archivo bueno
        print(f"ABORTADO: {len(errors)} de {len(TICKERS)} tickers fallaron; no se modificó {PRICES.name}. Primer error: {errors[0]}")
        sys.exit(1)
    # El sitio de CAPVX no admite descargas automatizadas: los NAV nuevos se capturan a mano en
    # data/capvx_nav_manual.json (o se toman del seed del repo Core-Custom-Portfolios).
    if CAPVX_MANUAL.exists():
        data["capvx"].update(json.loads(CAPVX_MANUAL.read_text(encoding="utf-8")))
    data["prices"]["CAPVX"] = data["capvx"]

    # Fechas = días con precio de SPY (calendario de EUA). Rellenar hacia adelante los huecos de cada serie.
    dates = sorted(d for d in data["prices"]["SPY"] if d >= START)
    for tk, s in data["prices"].items():
        last, filled = None, {}
        for d in sorted(set(s) | set(dates)):
            if d in s:
                last = s[d]
            if d in dates and last is not None:
                filled[d] = last
        data["prices"][tk] = filled
    data["dates"] = dates
    data["updated"] = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    data["notes"] = {
        "fuente": "Yahoo Finance (cierre ajustado por dividendos, no oficial); CAPVX: NAV oficial capturado a mano",
        "capvx_proxy": "Antes del 20-sep-2024 CAPVX usa la serie empalmada con PSP (proxy) del repo Core-Custom-Portfolios",
        "errores_ultima_corrida": errors,
    }
    PRICES.write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")
    print(f"OK {len(dates)} fechas, {dates[0]} a {dates[-1]}; errores: {errors or 'ninguno'}")


if __name__ == "__main__":
    main("--full" in sys.argv)
