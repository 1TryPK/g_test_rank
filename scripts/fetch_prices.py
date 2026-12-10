import json
import math
from datetime import datetime, timezone
from pathlib import Path
import yfinance as yf

ROOT = Path(__file__).resolve().parent.parent
INDEX_PATH = ROOT / "data" / "index.json"


def _to_clean_float(val) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    try:
        num = float(val)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(num):
        return None
    return num


def _extract_last_price(symbol: str) -> float | None:
    try:
        t = yf.Ticker(symbol)
        price = None
        try:
            price = _to_clean_float(t.fast_info.get("last_price"))
        except Exception:
            pass

        if price is None:
            hist = t.history(period="1d")
            if not hist.empty:
                price = _to_clean_float(hist["Close"].iloc[-1])

        return price
    except Exception:
        return None


def get_yahoo_price(symbol: str) -> tuple[float | None, str | None]:
    try:
        t = yf.Ticker(symbol)
        price = None
        currency = None
        try:
            price = _to_clean_float(t.fast_info.get("last_price"))
            currency = t.fast_info.get("currency")
        except Exception:
            pass

        if price is None:
            hist = t.history(period="1d")
            if not hist.empty:
                price = _to_clean_float(hist["Close"].iloc[-1])

        clean_curr = str(currency).strip() if currency else None
        return price, clean_curr
    except Exception as e:
        print(f"Error consultando {symbol}: {e}")
        return None, None


def get_usd_rate(curr: str | None) -> float | None:
    """Devuelve cuántos USD equivale 1 unidad de `curr`."""
    if not curr:
        return None
    c = curr.strip()
    upper = c.upper()
    if upper == "USD":
        return 1.0

    # Caso especial peniques británicos (GBp -> GBP)
    pence_factor = 1.0
    base_curr = upper
    if c == "GBp" or upper == "GBP_PENCE":
        pence_factor = 0.01
        base_curr = "GBP"

    direct = _extract_last_price(f"{base_curr}USD=X")
    if direct is not None and direct > 0:
        return direct * pence_factor

    inverse = _extract_last_price(f"USD{base_curr}=X")
    if inverse is not None and inverse > 0:
        return (1.0 / inverse) * pence_factor

    return None


def compute_fx_to_fill(price_curr: str | None, fill_curr: str | None, fx_to_usd: float | None) -> float | None:
    """Devuelve cuántos `fill_curr` equivale 1 unidad de `price_curr`."""
    if not price_curr:
        return None
    p_up = price_curr.strip().upper()
    f_up = (fill_curr or p_up).strip().upper()

    if p_up == f_up:
        return 1.0
    if f_up == "USD":
        return fx_to_usd

    usd_per_price = fx_to_usd if fx_to_usd is not None else get_usd_rate(price_curr)
    usd_per_fill = get_usd_rate(f_up)

    if usd_per_price is not None and usd_per_fill is not None and usd_per_fill > 0:
        return usd_per_price / usd_per_fill

    direct_pair = _extract_last_price(f"{p_up}{f_up}=X")
    if direct_pair is not None and direct_pair > 0:
        return direct_pair

    inv_pair = _extract_last_price(f"{f_up}{p_up}=X")
    if inv_pair is not None and inv_pair > 0:
        return 1.0 / inv_pair

    return None


def main() -> None:
    if not INDEX_PATH.exists():
        print("No existe data/index.json")
        return

    index_data = json.loads(INDEX_PATH.read_text(encoding="utf-8"))
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    for entry in index_data.get("companies", []):
        ticker = entry.get("ticker")
        rel_file = entry.get("file") or f"data/companies/{ticker}.json"
        company_path = ROOT / rel_file
        if not company_path.exists():
            continue

        company = json.loads(company_path.read_text(encoding="utf-8"))

        # Limpiar si el archivo ya traía NaN en price
        if _to_clean_float(company.get("price")) is None and company.get("price") is not None:
            company["price"] = None

        price, currency = get_yahoo_price(ticker)
        if price is not None:
            company["price"] = price
            company["priceDate"] = today
            if currency and not company.get("currency"):
                company["currency"] = currency

            active_curr = company.get("currency") or currency
            fill_curr = company.get("fillCurr") or active_curr

            fx_to_usd = get_usd_rate(active_curr)
            fx_curr_to_fill = compute_fx_to_fill(active_curr, fill_curr, fx_to_usd)

            company["fxToUsd"] = fx_to_usd
            company["fxCurrToFill"] = fx_curr_to_fill
            company["fxUpdated"] = today

            company_path.write_text(json.dumps(company, indent=2, ensure_ascii=False), encoding="utf-8")
            print(
                f"Actualizado {ticker}: {price} {active_curr or ''} | "
                f"fxToUsd={company.get('fxToUsd')} | fxToFill({fill_curr})={company.get('fxCurrToFill')}"
            )
        else:
            print(f"Sin precio disponible para {ticker}")


if __name__ == "__main__":
    main()
