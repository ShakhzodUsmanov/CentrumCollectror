import asyncio
import sys
import time
from datetime import datetime, timedelta

from scraper import scrape_prices
from api_client import scrape_prices_api


def fmt(v):
    return f"{v:.2f}" if v is not None else "  -  "


async def main():
    if len(sys.argv) >= 5:
        origin, destination, date_from, date_to = sys.argv[1:5]
    else:
        origin, destination = "TAS", "KUF"
        start = datetime.now().date() + timedelta(days=7)
        end = start + timedelta(days=13)
        date_from, date_to = start.isoformat(), end.isoformat()

    print(f"Route: {origin} <-> {destination}  |  {date_from} .. {date_to}")
    print()

    print(">>> Running click-based scraper (scraper.py)...")
    t0 = time.time()
    click_rows = await scrape_prices(origin, destination, date_from, date_to)
    click_elapsed = time.time() - t0
    print(f"    done in {click_elapsed:.1f}s")

    print(">>> Running API-based scraper (api_client.py)...")
    t0 = time.time()
    api_rows = await scrape_prices_api(origin, destination, date_from, date_to)
    api_elapsed = time.time() - t0
    print(f"    done in {api_elapsed:.1f}s")

    click_by_date = {r["date"]: r for r in click_rows}
    api_by_date = {r["date"]: r for r in api_rows}

    weekday_names = ["", "Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"]

    print()
    header = f"{'Date':<12}{'Day':<5}{'Base click':<12}{'Base API':<12}{'Opt click':<12}{'Opt API':<12}"
    print(header)
    print("-" * len(header))

    mismatches = 0
    all_dates = sorted(set(click_by_date) | set(api_by_date))
    for d in all_dates:
        c = click_by_date.get(d, {})
        a = api_by_date.get(d, {})
        cb, ab = c.get("price_outbound"), a.get("price_outbound")
        co, ao = c.get("price_outbound_optimal"), a.get("price_outbound_optimal")

        def close(x, y, tol=0.02):
            if x is None and y is None:
                return True
            if x is None or y is None:
                return False
            return abs(x - y) <= tol

        flag = ""
        if not close(cb, ab) or not close(co, ao):
            flag = "  <-- MISMATCH"
            mismatches += 1

        wd = weekday_names[d.isoweekday()]
        print(f"{d.isoformat():<12}{wd:<5}{fmt(cb):<12}{fmt(ab):<12}{fmt(co):<12}{fmt(ao):<12}{flag}")

    print()
    print(f"Total dates compared: {len(all_dates)} | Mismatches: {mismatches}")
    print(f"Click-based time: {click_elapsed:.1f}s | API-based time: {api_elapsed:.1f}s "
          f"| Speedup: {click_elapsed / api_elapsed:.1f}x")


if __name__ == "__main__":
    asyncio.run(main())
