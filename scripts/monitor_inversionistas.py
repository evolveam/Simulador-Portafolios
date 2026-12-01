"""Monitor de inversionistas destacados (SEC EDGAR). Corre a diario en GitHub Actions; solo librería estándar.

Qué hace
- Revisa los filings recientes de cada inversionista de data/inversionistas.json:
  * 13F-HR (posiciones trimestrales, ~45 días de rezago),
  * SC 13D / 13G (participaciones > 5%, se reportan en días),
  * Forms 3/4/5 (cuando el inversionista es insider/10% holder; se reportan en 2 días hábiles).
- Para los dos últimos 13F-HR baja la tabla de posiciones (infotable), suma líneas repetidas del mismo CUSIP y calcula
  altas, salidas y cambios > 20% en acciones.
- Genera alertas (con fecha de detección) y señales:
  * consenso de compra / venta: la misma emisora movida en la misma dirección por 2+ inversionistas;
  * cruce con "Mi portafolio": movimientos de los inversionistas en los mismos ETFs/activos que tengo (por CUSIP o
    nombre) y en las mayores emisoras del S&P 500 (que pesan en mi posición en SPY).
- Escribe data/inversionistas_13f.json (lo lee inversionistas.html y mi-portafolio.html).

Requiere la variable de entorno SEC_USER_AGENT ("Nombre correo") — política de acceso de la SEC (≤ 10 req/s).
En GitHub: Settings → Secrets and variables → Actions → New repository secret → SEC_USER_AGENT.
Uso: python scripts/monitor_inversionistas.py
"""
import json
import os
import re
import sys
import time
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CFG = ROOT / "data" / "inversionistas.json"
OUT = ROOT / "data" / "inversionistas_13f.json"
CACHE = ROOT / "data" / "13f_cache"
SUBS = "https://data.sec.gov/submissions/CIK{cik:010d}.json"
ARCH = "https://www.sec.gov/Archives/edgar/data/{cik}/{acc}/"
FAST_FORMS = ("SC 13D", "SC 13D/A", "SC 13G", "SC 13G/A", "SCHEDULE 13D", "SCHEDULE 13D/A", "SCHEDULE 13G",
              "SCHEDULE 13G/A", "3", "4", "5")
UA = os.environ.get("SEC_USER_AGENT", "").strip()


def get(url: str, as_json=True):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Encoding": "identity"})
    with urllib.request.urlopen(req, timeout=60) as r:
        data = r.read()
    time.sleep(0.15)
    return json.loads(data) if as_json else data.decode("utf-8", errors="replace")


def parse_infotable(cik: int, acc: str) -> list[dict]:
    CACHE.mkdir(parents=True, exist_ok=True)
    cf = CACHE / f"{cik}_{acc.replace('-', '')}.json"
    if cf.exists():
        return json.loads(cf.read_text(encoding="utf-8"))
    base = ARCH.format(cik=cik, acc=acc.replace("-", ""))
    idx = get(base + "index.json")
    name = next((it["name"] for it in idx["directory"]["item"]
                 if it["name"].lower().endswith(".xml") and "primary" not in it["name"].lower()), None)
    if not name:
        return []
    x = get(base + name, as_json=False)
    x = re.sub(r'\sxmlns(:\w+)?\s*=\s*"[^"]+"', "", x)
    x = re.sub(r'\s\w+:\w+\s*=\s*"[^"]*"', "", x)
    x = re.sub(r"<(/?)\w+:", r"<\1", x)
    root = ET.fromstring(x)
    agg = {}
    for it in root.iter("infoTable"):
        g = lambda t: (it.findtext(t) or "").strip()
        if g("putCall"):
            continue  # opciones fuera: no son posición larga directa
        key = g("cusip")
        v = float(g("value") or 0)
        sh = float(it.findtext("shrsOrPrnAmt/sshPrnamt") or 0)
        a = agg.setdefault(key, {"issuer": g("nameOfIssuer"), "cusip": key, "title": g("titleOfClass"), "value": 0.0, "shares": 0.0})
        a["value"] += v
        a["shares"] += sh
    rows = list(agg.values())
    px = sorted(r["value"] / r["shares"] for r in rows if r["shares"] > 0 and r["value"] > 0)
    if px and px[len(px) // 2] < 1.0:  # algunos filers reportan en miles
        for r in rows:
            r["value"] *= 1000
    cf.write_text(json.dumps(rows), encoding="utf-8")
    return rows


def diff(cur: list[dict], prev: list[dict], excl: list[str]) -> dict:
    ex = lambda r: any(e in (r["issuer"] or "").upper() for e in excl)
    cur = [r for r in cur if not ex(r)]
    prev = [r for r in prev if not ex(r)]
    C = {r["cusip"]: r for r in cur}
    P = {r["cusip"]: r for r in prev}
    tot = sum(r["value"] for r in cur) or 1
    w = lambda r: round(r["value"] / tot * 100, 2)
    new = [{**r, "weight": w(r)} for k, r in C.items() if k not in P]
    gone = [{**r, "weight_prev": round(r["value"] / (sum(x["value"] for x in prev) or 1) * 100, 2)} for k, r in P.items() if k not in C]
    chg = []
    for k, r in C.items():
        if k in P and P[k]["shares"]:
            d = r["shares"] / P[k]["shares"] - 1
            if abs(d) >= 0.2:
                chg.append({**r, "weight": w(r), "chg_shares": round(d * 100, 1)})
    top = sorted(({**r, "weight": w(r)} for r in cur), key=lambda r: -r["value"])[:15]
    return {"total": tot, "n": len(cur), "top": top, "new": sorted(new, key=lambda r: -r["value"]),
            "exited": sorted(gone, key=lambda r: -r["value"]), "changed": sorted(chg, key=lambda r: -abs(r["chg_shares"]))}


def main() -> int:
    if not UA:
        print("Falta SEC_USER_AGENT: no se consulta la SEC (configúralo como secret del repo).")
        return 0
    cfg = json.loads(CFG.read_text(encoding="utf-8"))
    old = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    seen = {a["id"]: a for a in old.get("alerts", [])}
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    since = (datetime.now(timezone.utc) - timedelta(days=120)).strftime("%Y-%m-%d")
    investors, alerts, errors = [], dict(seen), []
    for inv in cfg["investors"]:
        try:
            j = get(SUBS.format(cik=inv["cik"]))
            rec = j["filings"]["recent"]
            forms = list(zip(rec["form"], rec["filingDate"], rec["reportDate"], rec["accessionNumber"], rec["primaryDocument"]))
            f13 = [f for f in forms if f[0] == "13F-HR"][:2]
            summ = {"name": inv["name"], "slug": inv.get("slug"), "cik": inv["cik"], "nota": inv.get("nota", "")}
            if len(f13) >= 1:
                cur = parse_infotable(inv["cik"], f13[0][3])
                prev = parse_infotable(inv["cik"], f13[1][3]) if len(f13) > 1 else []
                d = diff(cur, prev, inv.get("excluir", []))
                summ.update({"report_date": f13[0][2], "filed": f13[0][1], "prev_date": f13[1][2] if len(f13) > 1 else None, **d})
                aid = f"13F:{inv['cik']}:{f13[0][3]}"
                if aid not in alerts:
                    alerts[aid] = {"id": aid, "detected": today, "filed": f13[0][1], "investor": inv["name"], "kind": "13F",
                                   "text": f"Nuevo 13F al {f13[0][2]}: {len(d['new'])} altas, {len(d['exited'])} salidas, {len(d['changed'])} cambios >20%",
                                   "url": ARCH.format(cik=inv["cik"], acc=f13[0][3].replace('-', ''))}
            for form, filed, rep, acc, doc in forms:
                if form in FAST_FORMS and filed >= since:
                    aid = f"{form}:{inv['cik']}:{acc}"
                    if aid not in alerts:
                        alerts[aid] = {"id": aid, "detected": today, "filed": filed, "investor": inv["name"], "kind": form,
                                       "text": f"{form} presentado el {filed}" + (" (participación > 5%)" if "13" in form else " (operación de insider / 10% holder)"),
                                       "url": ARCH.format(cik=inv["cik"], acc=acc.replace('-', '')) + (doc or "")}
            investors.append(summ)
        except Exception as e:  # una fuente caída no detiene a las demás
            errors.append(f"{inv['name']}: {e}")
    # --- señales ---
    buys, sells = {}, {}
    for s in investors:
        for r in s.get("new", []) + [c for c in s.get("changed", []) if c["chg_shares"] > 0]:
            buys.setdefault(r["cusip"], {"issuer": r["issuer"], "who": []})["who"].append(s["name"].split(" /")[0])
        for r in s.get("exited", []) + [c for c in s.get("changed", []) if c["chg_shares"] < 0]:
            sells.setdefault(r["cusip"], {"issuer": r["issuer"], "who": []})["who"].append(s["name"].split(" /")[0])
    def merge(dct):  # juntar clases de acciones (p. ej. Alphabet A y C) por nombre de emisora
        out = {}
        for v in dct.values():
            k = " ".join(re.sub(r"[^A-Z0-9 ]", " ", (v["issuer"] or "").upper()).split()[:2])
            o = out.setdefault(k, {"issuer": v["issuer"], "who": []})
            o["who"] = sorted(set(o["who"]) | set(v["who"]))
        return out
    buys_m, sells_m = merge(buys), merge(sells)
    cons_buy = sorted((v for v in buys_m.values() if len(v["who"]) >= 2), key=lambda v: -len(v["who"]))
    cons_sell = sorted((v for v in sells_m.values() if len(v["who"]) >= 2), key=lambda v: -len(v["who"]))
    mine = cfg.get("mi_portafolio", {})
    hits = []
    for cusip, info in mine.get("cusips", {}).items():
        for side, dct in (("compra", buys), ("venta", sells)):
            if cusip in dct:
                hits.append({"holding": info, "side": side, "who": sorted(set(dct[cusip]["who"])), "issuer": dct[cusip]["issuer"]})
    for name_pat, info in mine.get("megacaps", {}).items():
        for side, dct in (("compra", buys), ("venta", sells)):
            for v in dct.values():
                if name_pat in (v["issuer"] or "").upper():
                    hits.append({"holding": info, "side": side, "who": sorted(set(v["who"])), "issuer": v["issuer"]})
    hm = {}
    for h in hits:  # una fila por (posición, dirección)
        o = hm.setdefault((h["holding"], h["side"]), {**h, "who": []})
        o["who"] = sorted(set(o["who"]) | set(h["who"]))
    hits = list(hm.values())
    al = sorted(alerts.values(), key=lambda a: (a["filed"], a["detected"]), reverse=True)[:200]
    out = {"updated": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"), "investors": investors, "alerts": al,
           "consensus_buy": cons_buy[:25], "consensus_sell": cons_sell[:25], "my_portfolio_hits": hits, "errors": errors,
           "reglas": cfg.get("reglas", [])}
    if old and {k: v for k, v in old.items() if k != "updated"} == {k: v for k, v in out.items() if k != "updated"}:
        print("Sin cambios.")
        return 0
    OUT.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"OK {len(investors)} inversionistas, {len(al)} alertas, {len(hits)} cruces con mi portafolio; errores: {errors or 'ninguno'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
