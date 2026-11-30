import asyncio
import re
from datetime import datetime, timedelta
from playwright.async_api import async_playwright

BOOKING_URL = "https://booking.centrum-air.com/ibe/C6/home/?language=ru"

# Airport display names for the form
AIRPORT_NAMES = {
    "TAS": "TAS (Ташкент)",
    "KUF": "KUF (Самара)",
    "TMJ": "TMJ (Термез)",
    "FEG": "FEG (Фергана)",
    "BHK": "BHK (Бухара)",
    "NCU": "NCU (Нукус)",
    "UGC": "UGC (Ургенч)",
    "SKD": "SKD (Самарканд)",
    "DXB": "DXB (Дубай)",
    "GYD": "GYD (Баку)",
    "CAN": "CAN (Гуанчжоу)",
    "FRA": "FRA (Франкфурт)",
    "SSH": "SSH (Шарм-эль-Шейх)",
    "KTT": "KTT (Киттиля)",
    "TBS": "TBS (Тбилиси)",
    "BUS": "BUS (Батуми)",
    "TLV": "TLV (Тель-Авив)",
    "DEL": "DEL (Дели)",
    "BSZ": "BSZ (Бишкек)",
    "OSS": "OSS (Ош)",
    "IKU": "IKU (Иссык-Куль)",
    "ICN": "ICN (Сеул)",
    "ALA": "ALA (Алматы)",
    "NQZ": "NQZ (Астана)",
    "SCO": "SCO (Актау)",
    "GUW": "GUW (Атырау)",
    "URA": "URA (Уральск)",
    "KSN": "KSN (Костанай)",
    "MLE": "MLE (Мале)",
    "LHE": "LHE (Лахор)",
    "DOH": "DOH (Доха)",
    "SVO": "SVO (Шереметьево)",
    "OVB": "OVB (Новосибирск)",
    "LED": "LED (Санкт-Петербург)",
    "VVO": "VVO (Владивосток)",
    "GRV": "GRV (Грозный)",
    "KZN": "KZN (Казань)",
    "AER": "AER (Сочи)",
    "MRV": "MRV (Минеральные Воды)",
    "UUD": "UUD (Улан-Удэ)",
    "KRR": "KRR (Краснодар)",
    "OMS": "OMS (Омск)",
    "KJA": "KJA (Красноярск)",
    "JED": "JED (Джидда)",
    "MED": "MED (Медина)",
    "MGQ": "MGQ (Могадишо)",
    "BKK": "BKK (Бангкок)",
    "HKT": "HKT (Пхукет)",
    "DYU": "DYU (Душанбе)",
    "IST": "IST (Стамбул)",
    "TZX": "TZX (Трабзон)",
    "PQC": "PQC (Фукуок)",
    "DAD": "DAD (Дананг)",
    "CXR": "CXR (Камрань)",
    "TNA": "TNA (Jinan)",
    "AYT": "AYT (Анталья)",
    "AZN": "AZN (Андижан)",
    "KSQ": "KSQ (Карши)",
    "NMA": "NMA (Наманган)",
}


def get_display_name(code):
    return AIRPORT_NAMES.get(code.upper(), f"{code.upper()}")


async def fill_and_search(page, origin, destination, center_date):
    """Fill search form and click search. Waits for results."""
    date_str = center_date.strftime('%d/%m/%Y')
    origin_display = get_display_name(origin)
    dest_display = get_display_name(destination)

    # Navigate to search form (handles both initial load and re-search from results page)
    current_url = page.url
    if "searchResults" in current_url or "searchForm" not in current_url:
        await page.evaluate("window.location.hash = '#searchForm'")
        await page.wait_for_selector('#PRSF_from', timeout=10000)
        await asyncio.sleep(0.5)

    # Set form values via JS (bypasses jQuery UI autocomplete interaction)
    await page.evaluate(f"""
        (function() {{
            var from = document.querySelector('#PRSF_from');
            var to = document.querySelector('#PRSF_to');
            var dep = document.querySelector('#PRSF_dep_date');
            var cur = document.querySelector('#PRSF_currency_selector');
            if (!from || !to || !dep) return;
            from.value = '{origin_display}';
            from.setAttribute('attr-val', '{origin}');
            to.value = '{dest_display}';
            to.setAttribute('attr-val', '{destination}');
            dep.value = '{date_str}';
            $(dep).trigger('change');
            if (cur) {{ cur.value = 'USD'; $(cur).trigger('change'); }}
        }})();
    """)

    await asyncio.sleep(0.3)

    # Click search button
    await page.click('#PRSF_search_form_do')

    # Wait for fare calendar to appear
    try:
        await page.wait_for_selector('a.modify-date[data-date]', timeout=25000)
        await asyncio.sleep(0.5)
    except Exception:
        return []

    return await extract_calendar_prices(page)


async def extract_fare_price(page, label):
    """Read the price shown in the fare-class panel matching `label`
    ('Base' / 'Optimal' / 'Comfort'). Returns None if that class isn't offered."""
    divs = await page.query_selector_all('.fpCenterDiv')
    for d in divs:
        span = await d.query_selector('.fareProdSpan')
        if not span:
            continue
        text = (await span.inner_text()).strip()
        if text.lower() != label.lower():
            continue
        amount_el = await d.query_selector('.fare-amount')
        if not amount_el:
            return None
        amount_text = (await amount_el.inner_text()).strip()
        try:
            return float(amount_text.replace(' ', '').replace(' ', ''))
        except ValueError:
            return None
    return None


async def get_optimal_price_for_date(page, date_str, expected_base_price=None):
    """Click the given calendar date (dd/mm/yyyy) and read its Optimal fare price.

    The fare panel updates via AJAX after the click (observed to take ~200-500ms,
    but not bounded by any DOM event we can wait on directly). Since the panel
    element already exists from the previous date, waiting for its mere presence
    returns immediately and can read stale data. If `expected_base_price` (the
    Base price already known for this date from the calendar strip) is given, we
    poll until the panel's Base value matches it, confirming the AJAX has settled.
    """
    target = await page.query_selector(f'a.modify-date[data-date="{date_str}"]')
    if not target:
        return None
    class_name = await target.get_attribute('class') or ''
    if 'no-flights-day' in class_name:
        return None
    await target.click()
    try:
        await page.wait_for_selector('.fpCenterDiv .fareProdSpan', timeout=10000)
        if expected_base_price is not None:
            expected_str = f"{expected_base_price:.2f}"
            await page.wait_for_function(
                """(expected) => {
                    const divs = document.querySelectorAll('.fpCenterDiv');
                    for (const d of divs) {
                        const label = d.querySelector('.fareProdSpan');
                        const amount = d.querySelector('.fare-amount');
                        if (label && amount && label.textContent.trim().toLowerCase() === 'base') {
                            return amount.textContent.trim() === expected;
                        }
                    }
                    return false;
                }""",
                arg=expected_str,
                timeout=10000,
            )
        else:
            await asyncio.sleep(1.0)
    except Exception:
        return None
    return await extract_fare_price(page, 'Optimal')


async def extract_calendar_prices(page):
    """Extract date→price pairs from the fare calendar currently shown."""
    items = await page.query_selector_all('a.modify-date[data-date]')
    results = []
    for item in items:
        data_date = await item.get_attribute('data-date')
        if not data_date:
            continue
        class_name = await item.get_attribute('class') or ''
        is_available = 'no-flights-day' not in class_name

        price = None
        if is_available:
            text = await item.inner_text()
            # Text like "Пн. 6 Июл\n243.93\nUSD" (USD uses dot decimal);
            # may include space thousand separators e.g. "1 243.93 USD".
            match = re.search(r'([\d  ]+\.\d{2})\s*USD', text)
            if match:
                price_str = match.group(1).replace(' ', '').replace(' ', '')
                try:
                    price = float(price_str)
                except ValueError:
                    price = None

        try:
            flight_date = datetime.strptime(data_date, '%d/%m/%Y').date()
        except ValueError:
            continue

        results.append({'date': flight_date, 'price': price})

    return results


async def scrape_route(origin, destination, date_from, date_to, progress_cb=None):
    """
    Scrape prices for a single direction (origin→destination).
    Returns dict: {date: {"base": price_or_None, "optimal": price_or_None}}
    """
    results = {}

    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=False)
        context = await browser.new_context(
            viewport={"width": 1280, "height": 800},
            locale="ru-RU",
        )
        page = await context.new_page()

        # Load booking page once. NOT networkidle — analytics beacons may never
        # go quiet; the search form is the real readiness signal.
        await page.goto(BOOKING_URL, wait_until="domcontentloaded", timeout=60000)
        await page.wait_for_selector('#PRSF_from', timeout=30000)

        # Ensure one-way mode
        ow_link = await page.query_selector('a[href="#oneway"]')
        if ow_link:
            await ow_link.click()
            await asyncio.sleep(0.3)

        # Iterate weeks (each search covers center ± 3 days = 7 days)
        center = date_from + timedelta(days=3)
        total_weeks = ((date_to - date_from).days // 7) + 2
        week_num = 0

        while center - timedelta(days=3) <= date_to:
            week_num += 1
            window_start = max(date_from, center - timedelta(days=3))
            window_end = min(date_to, center + timedelta(days=3))

            if progress_cb:
                progress_cb({
                    "status": "searching",
                    "direction": f"{origin}→{destination}",
                    "week": week_num,
                    "total": total_weeks,
                    "from": window_start.strftime('%d.%m.%Y'),
                    "to": window_end.strftime('%d.%m.%Y'),
                })

            week_data = await fill_and_search(page, origin, destination, center)

            # Base prices are already read straight from the calendar strip text.
            # Optimal requires clicking each available date to open its fare panel.
            available = [
                row for row in week_data
                if row['price'] is not None and date_from <= row['date'] <= date_to
                and row['date'] not in results
            ]

            for idx, row in enumerate(available, start=1):
                d = row['date']
                if progress_cb:
                    progress_cb({
                        "status": "expanding",
                        "direction": f"{origin}→{destination}",
                        "date": d.strftime('%d.%m.%Y'),
                        "day": idx,
                        "total_days": len(available),
                    })
                optimal_price = await get_optimal_price_for_date(
                    page, d.strftime('%d/%m/%Y'), expected_base_price=row['price']
                )
                results[d] = {"base": row['price'], "optimal": optimal_price}
                await asyncio.sleep(0.6)

            # Record no-flight / out-of-range-skip dates too, so scrape_prices sees them.
            for row in week_data:
                d = row['date']
                if date_from <= d <= date_to and d not in results:
                    results[d] = {"base": row['price'], "optimal": None}

            center += timedelta(days=7)
            await asyncio.sleep(1.5)

        await browser.close()

    return results


async def scrape_prices(origin, destination, date_from_str, date_to_str, progress_cb=None):
    """
    Main entry point. Scrapes both directions.
    date_from_str / date_to_str: 'YYYY-MM-DD'
    Returns list of dicts sorted by date:
      [{date, weekday, price_outbound, price_return, days_to_departure}]
    """
    date_from = datetime.strptime(date_from_str, '%Y-%m-%d').date()
    date_to = datetime.strptime(date_to_str, '%Y-%m-%d').date()
    collection_date = datetime.now().date()

    if progress_cb:
        progress_cb({"status": "start", "message": f"Начинаю сбор {origin}→{destination}"})

    outbound = await scrape_route(origin, destination, date_from, date_to, progress_cb)

    if progress_cb:
        progress_cb({"status": "start", "message": f"Начинаю сбор {destination}→{origin}"})

    inbound = await scrape_route(destination, origin, date_from, date_to, progress_cb)

    # Build combined result for every date in range
    rows = []
    current = date_from
    while current <= date_to:
        out = outbound.get(current) or {}
        inb = inbound.get(current) or {}
        rows.append({
            "date": current,
            "weekday": current.isoweekday(),  # 1=Mon, 7=Sun
            "price_outbound": out.get("base"),            # origin→dest, Base
            "price_inbound": inb.get("base"),             # dest→origin, Base
            "price_outbound_optimal": out.get("optimal"),  # origin→dest, Optimal
            "price_inbound_optimal": inb.get("optimal"),   # dest→origin, Optimal
            "days_to_departure": (current - collection_date).days,
            "collection_date": collection_date,
        })
        current += timedelta(days=1)

    if progress_cb:
        progress_cb({"status": "done", "rows": len(rows)})

    return rows
