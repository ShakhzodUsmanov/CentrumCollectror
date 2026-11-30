import asyncio
from datetime import datetime, timedelta

import httpx
from playwright.async_api import async_playwright

from scraper import BOOKING_URL, get_display_name

FLIGHT_URL = "https://booking.centrum-air.com/ibe/C6/availability/flight"
SEARCH_URL = "https://booking.centrum-air.com/ibe/C6/availability/search?captchaInput="

ANONYMOUS_USER_DTO = {
    "carrierCode": "C6",
    "carrierID": 26,
    "selectedLanguage": "ru",
    "salesChannel": "WEB",
    "sequenceKey": "",
}

# `fareProduct` code -> tier. Verified stable across many routes (TAS-KUF, OSS-TAS,
# TAS-IST, LHE-TAS, AER-TAS, DXB-TAS); unlike `fareClass`, which is a free-text label
# that varies per route and is sometimes IDENTICAL across tiers (e.g. OSS-TAS uses
# "PR1" for all three), so it cannot be used to tell tiers apart.
FARE_PRODUCT_TIER = {"P1": "base", "P3": "optimal", "P4": "comfort"}

# Transient-failure policy for the JSON endpoints. The site intermittently drops
# connections (ConnectTimeout) and sometimes answers 200 + success:false under
# load — both mean "we could not get the data", NOT "there are no flights", so
# both are retried and, once attempts run out, raised. A raised request fails
# the whole route, which keeps the route's previously collected data intact —
# far better than quietly persisting NULLs over good prices.
MAX_REQUEST_ATTEMPTS = 3
RETRY_SLEEP_SECONDS = 2.0  # attempt N waits (N-1) * this before retrying


class ApiRequestError(RuntimeError):
    """A request kept failing after retries (transport error, HTTP error,
    non-JSON body, or success:false)."""


async def _post_json(client, url, payload, what):
    """POST with retries; returns the parsed body only when success is true.
    `what` labels the request (route/date) in the raised error message."""
    last_reason = None
    for attempt in range(1, MAX_REQUEST_ATTEMPTS + 1):
        if attempt > 1:
            await asyncio.sleep(RETRY_SLEEP_SECONDS * (attempt - 1))
        try:
            resp = await client.post(url, json=payload)
            resp.raise_for_status()
            data = resp.json()
        except (httpx.HTTPError, ValueError) as e:  # ValueError = non-JSON body
            last_reason = f"{type(e).__name__}: {e}" if str(e) else type(e).__name__
            continue
        if not data.get("success"):
            last_reason = f"success=false: {str(data)[:200]}"
            continue
        return data
    raise ApiRequestError(
        f"{what} failed after {MAX_REQUEST_ATTEMPTS} attempts: {last_reason}")


async def bootstrap_session(max_attempts=3):
    """
    Launch a headless browser once, complete a real search to pass Cloudflare,
    and return an httpx.AsyncClient pre-loaded with the resulting session cookies.

    Retries the whole procedure on failure — bootstrap is the single point every
    mode (Live Search, batch collection) depends on, and a single attempt is
    inherently flaky (slow Cloudflare pass, transient network hiccup).
    """
    last_error = None
    for attempt in range(1, max_attempts + 1):
        try:
            return await _bootstrap_once()
        except Exception as e:
            last_error = e
            if attempt < max_attempts:
                await asyncio.sleep(3 * attempt)
    raise RuntimeError(
        f"Could not reach centrum-air.com after {max_attempts} attempts: {last_error}"
    )


async def _bootstrap_once():
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True)
        page = await browser.new_page()

        # NOT wait_until="networkidle": the page runs analytics beacons
        # (Metrika/GTM/Clarity) that may never go quiet, so networkidle times out
        # even though the page is ready. The search form is the real signal.
        await page.goto(BOOKING_URL, wait_until="domcontentloaded", timeout=60000)
        await page.wait_for_selector("#PRSF_from", timeout=30000)

        ow_link = await page.query_selector('a[href="#oneway"]')
        if ow_link:
            await ow_link.click()
            await asyncio.sleep(0.3)

        bootstrap_date = (datetime.now() + timedelta(days=14)).strftime("%d/%m/%Y")
        await page.evaluate(f"""
            (function() {{
                var from = document.querySelector('#PRSF_from');
                var to = document.querySelector('#PRSF_to');
                var dep = document.querySelector('#PRSF_dep_date');
                var cur = document.querySelector('#PRSF_currency_selector');
                from.value = '{get_display_name("TAS")}';
                from.setAttribute('attr-val', 'TAS');
                to.value = '{get_display_name("KUF")}';
                to.setAttribute('attr-val', 'KUF');
                dep.value = '{bootstrap_date}';
                $(dep).trigger('change');
                if (cur) {{ cur.value = 'USD'; $(cur).trigger('change'); }}
            }})();
        """)
        await asyncio.sleep(0.3)
        await page.click("#PRSF_search_form_do")
        await page.wait_for_selector('a.modify-date[data-date]', timeout=25000)
        await asyncio.sleep(1)

        cookies = await page.context.cookies()
        user_agent = await page.evaluate("navigator.userAgent")
        await browser.close()

    client = httpx.AsyncClient(
        headers={
            "User-Agent": user_agent,
            "Accept": "application/json, text/javascript, */*; q=0.01",
            "Content-Type": "application/json",
            "X-Requested-With": "XMLHttpRequest",
            "Referer": "https://booking.centrum-air.com/ibe/C6/home/?language=ru",
        },
        timeout=20,
    )
    for c in cookies:
        client.cookies.set(c["name"], c["value"], domain=c["domain"])

    return client


def _airport_ref(code):
    return {"code": code, "airportCodes": [code], "isAirport": True}


def _year_months_between(date_from, date_to):
    months = []
    y, m = date_from.year, date_from.month
    while (y, m) <= (date_to.year, date_to.month):
        months.append(f"{y:04d}-{m:02d}")
        m += 1
        if m > 12:
            m = 1
            y += 1
    return months


async def get_month_availability(client, origin, destination, year_months):
    """
    Returns {date: base_price_or_None} for every day in the given yearMonths
    (price is None for days with no flight).
    """
    payload = {
        "airlineID": 26,
        "requestedONDs": [{
            "origin": _airport_ref(origin),
            "destination": _airport_ref(destination),
            "requestedYearMonths": year_months,
            "direction": "O",
        }],
        "anonymousUserDTO": ANONYMOUS_USER_DTO,
        "owRT": "OW",
        "currencyCode": "USD",
    }
    data = await _post_json(client, FLIGHT_URL, payload,
                            f"availability {origin}-{destination}")

    onds = (data.get("result") or {}).get("onds") or []
    if not onds:
        # A success response echoes the requested OND back even when nothing
        # flies (its months just carry no available dates). No onds at all is
        # a malformed answer — raise instead of returning "no flight dates",
        # or the whole route would be silently zeroed out downstream.
        raise ApiRequestError(
            f"availability {origin}-{destination}: success=true but no onds in response")

    results = {}

    for month_info in onds[0].get("months", []):
        year, month = (int(x) for x in month_info["yearMonth"].split("-"))
        lowest = month_info.get("avlDateWithLowestFare", {})
        available_days = set(month_info.get("dateAvailability", {}).get("FlightAvailable", []))
        for day in available_days:
            d = datetime(year, month, day).date()
            results[d] = lowest.get(str(day))

    return results


def _search_payload(origin, destination, date_str):
    """Body of a /availability/search request (shared by the direct-fare and
    connecting-itinerary paths). date_str: dd/mm/yyyy."""
    return {
        "rand": datetime.now().isoformat(),
        "uuid": "",
        "travelPaxInfo": {"adultCount": 1, "infantCount": 0, "paxQuantities": {"ADT": "1"}},
        "availabilitySearchType": "OW",
        "pqPref": {"preferredCurrencyCode": "USD"},
        "searchedOnDInfos": [{
            "sequence": 1,
            "origin": _airport_ref(origin),
            "destination": _airport_ref(destination),
            "selectedDepDateStr": date_str,
            "depDayVariance": "PlusMinusThreeDays",
            "cabinClassCode": None,
        }],
        "depOrigin": _airport_ref(origin),
        "searchBehaviour": {"quotePriceForAllJourneys": True, "sameFareProductPerOnd": True},
        "anonymousUserDTO": ANONYMOUS_USER_DTO,
        "searchRequestContext": {"modifyBookingContext": False},
    }


async def get_date_fares(client, origin, destination, date_str):
    """
    date_str: dd/mm/yyyy. Returns {"base": price|None, "optimal": price|None, "comfort": price|None}.

    All-None tiers mean the API answered success and offered no direct flight
    that day (a normal outcome). A request that keeps failing raises
    ApiRequestError instead — never conflate "couldn't fetch" with "no flight".
    """
    payload = _search_payload(origin, destination, date_str)
    data = await _post_json(client, SEARCH_URL, payload,
                            f"search {origin}-{destination} {date_str}")
    result = {"base": None, "optimal": None, "comfort": None}

    try:
        fare_products = data["result"]["journeySegDTOs"][0]["journeySegDTOs"][0]["fareProductDetails"]
    except (KeyError, IndexError, TypeError):
        return result

    direct_code = f"{origin}-{destination}"
    for fp in fare_products:
        base_fares = (fp.get("fareProductPQ") or {}).get("baseFares") or [{}]
        # ONLY direct flights: a connection shows up as multiple segments
        # (e.g. AER-TAS + TAS-BSZ) instead of a single origin-destination code.
        seg_codes = {bf.get("segmentCode") for bf in base_fares if bf.get("segmentCode")}
        if seg_codes != {direct_code}:
            continue
        tier = FARE_PRODUCT_TIER.get(fp.get("fareProduct"))
        if tier is None:
            continue  # unrecognized fare product code — skip rather than misclassify
        amount = fp.get("amount")
        result[tier] = float(amount) if amount is not None else None

    return result


async def _scrape_route_api(client, origin, destination, date_from, date_to, progress_cb=None, direction_label=""):
    year_months = _year_months_between(date_from, date_to)
    availability = await get_month_availability(client, origin, destination, year_months)

    flight_dates = sorted(d for d in availability if date_from <= d <= date_to)

    results = {}
    semaphore = asyncio.Semaphore(8)

    async def fetch_one(d, idx):
        async with semaphore:
            if progress_cb:
                progress_cb({
                    "status": "expanding",
                    "direction": direction_label,
                    "date": d.strftime("%d.%m.%Y"),
                    "day": idx,
                    "total_days": len(flight_dates),
                })
            fares = await get_date_fares(client, origin, destination, d.strftime("%d/%m/%Y"))
            results[d] = fares
            await asyncio.sleep(0.2)

    await asyncio.gather(*(fetch_one(d, i) for i, d in enumerate(flight_dates, start=1)))
    return results


async def scrape_pair_with_client(client, origin, destination, date_from, date_to, progress_cb=None):
    """
    Scrape one route pair (both directions) with an ALREADY bootstrapped client.
    date_from/date_to are date objects. Returns the same row dicts as
    scraper.scrape_prices() — directly compatible with excel_export.build_excel().
    """
    collection_date = datetime.now().date()

    if progress_cb:
        progress_cb({"status": "start", "message": f"Collecting {origin}→{destination}"})
    outbound = await _scrape_route_api(
        client, origin, destination, date_from, date_to, progress_cb, f"{origin}→{destination}"
    )

    if progress_cb:
        progress_cb({"status": "start", "message": f"Collecting {destination}→{origin}"})
    inbound = await _scrape_route_api(
        client, destination, origin, date_from, date_to, progress_cb, f"{destination}→{origin}"
    )

    rows = []
    current = date_from
    while current <= date_to:
        out = outbound.get(current) or {}
        inb = inbound.get(current) or {}
        rows.append({
            "date": current,
            "weekday": current.isoweekday(),
            "price_outbound": out.get("base"),
            "price_inbound": inb.get("base"),
            "price_outbound_optimal": out.get("optimal"),
            "price_inbound_optimal": inb.get("optimal"),
            "days_to_departure": (current - collection_date).days,
            "collection_date": collection_date,
        })
        current += timedelta(days=1)

    return rows


async def scrape_many_routes(client, routes, date_from, date_to, progress_cb=None,
                              max_concurrent=4, on_route_done=None):
    """
    Scrape many route pairs on one shared session. routes: [(origin, destination)].
    A failure on one route never aborts the others. Returns
    {(origin, destination): {"rows": [...]} | {"error": "..."}}.

    If on_route_done(origin, destination, result) is given, it fires as soon as
    EACH route finishes (success or error) — lets the caller persist results
    incrementally instead of waiting for every route to complete.
    """
    results = {}
    semaphore = asyncio.Semaphore(max_concurrent)
    done_count = 0

    async def run_one(origin, destination):
        nonlocal done_count
        async with semaphore:
            try:
                rows = await scrape_pair_with_client(
                    client, origin, destination, date_from, date_to
                )
                result = {"rows": rows}
            except Exception as e:
                # Some exceptions (e.g. httpx.ReadTimeout()) stringify to "" —
                # always keep the type name so a failed-route log entry is
                # actually diagnosable instead of a bare "route: ".
                result = {"error": f"{type(e).__name__}: {e}" if str(e) else type(e).__name__}
            results[(origin, destination)] = result
            if on_route_done:
                try:
                    on_route_done(origin, destination, result)
                except Exception as e:
                    # The callback handles its own persistence failures (they
                    # surface as failed routes in batch_runner); this backstop
                    # only catches unexpected callback bugs. Never let them
                    # abort the other routes — but never hide them either.
                    print(f"[scrape] on_route_done crashed for {origin}-{destination}: "
                          f"{type(e).__name__}: {e}")
            done_count += 1
            if progress_cb:
                progress_cb({
                    "status": "route_done",
                    "route": f"{origin}-{destination}",
                    "done": done_count,
                    "total": len(routes),
                    "ok": "rows" in result,
                })

    await asyncio.gather(*(run_one(o, d) for o, d in routes))
    return results


# ---------------------------------------------------------------------------
# Connecting (transit) itineraries — origin → hub → destination
#
# The same /availability/search response carries connecting journeys: a journey
# whose flightSegments has TWO entries (verified against live dumps: DYU→SVO via
# TAS, SCO→TAS via NCU). get_date_fares() above deliberately skips them; the
# functions below collect them instead. Everything needed is in that one
# response — whole-itinerary price per tier, per-segment fares
# (fareProductPQ.baseFares), leg times, and the site's own transfer-time string
# (flightSegments[1].connectionTimeWithPreviousSegStr, e.g. "14h:25m").
# ---------------------------------------------------------------------------

def _parse_local_dt(s):
    """flightSegments datetime strings are 'dd/mm/YYYY HH:MM:SS' local time."""
    if not s:
        return None
    try:
        return datetime.strptime(s, "%d/%m/%Y %H:%M:%S")
    except ValueError:
        return None


def _parse_segment_fares(fare_product, seg1, seg2):
    """Per-segment tariffs from one fare product, ordered [leg1, leg2].
    Label matches what the site shows: bookingClass|fareClass (e.g. "W|Wbase");
    amount is the fare-only ADT price for that leg (taxes are not per-segment).

    Two pricing models seen live:
      - per-leg fares: one baseFare per segmentCode ("DYU-TAS" 48 + "TAS-SVO" 121)
      - a THROUGH fare: one baseFare whose segmentCode spans the whole path
        ("SCO-NCU-TAS", 65). Represented as the same label on both legs with the
        amount on leg 1 only (so amounts still sum to the true fare total).
    """
    by_code = {}
    for bf in (fare_product.get("fareProductPQ") or {}).get("baseFares") or []:
        code = bf.get("segmentCode")
        if not code or code in by_code:
            continue
        label = "|".join(p for p in (bf.get("bookingClass"), bf.get("fareClass")) if p)
        amount = (bf.get("paxPrice") or {}).get("ADT")
        by_code[code] = {
            "fare_class": label or None,
            "amount": float(amount) if amount is not None else None,
        }
    through = by_code.get(
        f"{seg1.get('departureCode')}-{seg1.get('arrivalCode')}-{seg2.get('arrivalCode')}"
    )
    out = []
    for i, seg in enumerate((seg1, seg2)):
        info = by_code.get(seg.get("segmentCode"))
        if info is None and through is not None:
            info = {
                "fare_class": through["fare_class"],
                "amount": through["amount"] if i == 0 else None,
            }
        info = info or {}
        out.append({
            "code": seg.get("segmentCode"),
            "flight": seg.get("flightDesignator"),
            "fare_class": info.get("fare_class"),
            "amount": info.get("amount"),
        })
    return out


def _parse_connecting_journey(journey, origin, destination, date_str):
    """One journey DTO -> itinerary dict, or None if it isn't a clean 2-leg
    connection departing origin on date_str (dd/mm/yyyy)."""
    segs = journey.get("flightSegments") or []
    if len(segs) != 2:
        return None  # direct (1 leg) or exotic 3-leg — not what we collect
    seg1, seg2 = segs
    if seg1.get("departureCode") != origin or seg2.get("arrivalCode") != destination:
        return None
    via = seg1.get("arrivalCode")
    if not via or seg2.get("departureCode") != via:
        return None

    dep1 = _parse_local_dt(seg1.get("departureDateLocalStr"))
    arr1 = _parse_local_dt(seg1.get("arrivalDateLocalStr"))
    dep2 = _parse_local_dt(seg2.get("departureDateLocalStr"))
    if dep1 is None or dep2 is None:
        return None
    # depDayVariance=PlusMinusThreeDays may bring neighbouring days' journeys —
    # keep only the requested departure date.
    if dep1.strftime("%d/%m/%Y") != date_str:
        return None

    # Transfer happens at one airport (arrive hub / depart hub), so subtracting
    # the two local times is timezone-safe. The site's display string is kept
    # as-is when present; minutes are computed for stats/sorting.
    transfer_minutes = None
    if arr1 is not None:
        minutes = int((dep2 - arr1).total_seconds() // 60)
        if minutes >= 0:
            transfer_minutes = minutes
    transfer_str = seg2.get("connectionTimeWithPreviousSegStr")

    prices = {"base": None, "optimal": None, "comfort": None}
    segments = None
    for fp in journey.get("fareProductDetails") or []:
        tier = FARE_PRODUCT_TIER.get(fp.get("fareProduct"))
        if tier is None:
            continue
        amount = fp.get("amount")
        prices[tier] = float(amount) if amount is not None else None
        # Per-segment tariffs: prefer the Base product's breakdown (that is what
        # the site's "Тарифы" panel shows); fall back to any tier present.
        if segments is None or tier == "base":
            parsed = _parse_segment_fares(fp, seg1, seg2)
            if any(s["fare_class"] or s["amount"] for s in parsed):
                segments = parsed
    if all(v is None for v in prices.values()):
        return None
    if segments is None:
        segments = _parse_segment_fares({}, seg1, seg2)

    return {
        "via": via,
        "leg1_dep": dep1,
        "leg2_dep": dep2,
        "transfer_minutes": transfer_minutes,
        "transfer_str": transfer_str,
        "price_base": prices["base"],
        "price_optimal": prices["optimal"],
        "segments": segments,
    }


async def get_transit_itinerary(client, origin, destination, date_str):
    """
    date_str: dd/mm/yyyy. Returns the best CONNECTING (2-leg) itinerary for that
    departure date, or None when the date offers no connection. When several
    connections exist, picks the cheapest Base fare (earliest departure on tie).

    None strictly means the API answered success without a usable connection;
    a request that keeps failing raises ApiRequestError (so a flaky API can
    never masquerade as "this route has no connections anymore").
    """
    data = await _post_json(client, SEARCH_URL,
                            _search_payload(origin, destination, date_str),
                            f"search {origin}-{destination} {date_str}")

    try:
        journeys = data["result"]["journeySegDTOs"][0]["journeySegDTOs"] or []
    except (KeyError, IndexError, TypeError):
        return None

    def sort_key(it):
        inf = float("inf")
        return (
            it["price_base"] if it["price_base"] is not None else inf,
            it["price_optimal"] if it["price_optimal"] is not None else inf,
            it["leg1_dep"],
        )

    best = None
    for journey in journeys:
        itin = _parse_connecting_journey(journey, origin, destination, date_str)
        if itin and (best is None or sort_key(itin) < sort_key(best)):
            best = itin
    return best


async def _scrape_transit_route_api(client, origin, destination, date_from, date_to,
                                    progress_cb=None, direction_label=""):
    """{date: itinerary} for every departure date in range that offers a
    connection. The availability calendar covers connection-only pairs too
    (verified live), so it prunes the dates to probe just like the direct path."""
    year_months = _year_months_between(date_from, date_to)
    availability = await get_month_availability(client, origin, destination, year_months)

    flight_dates = sorted(d for d in availability if date_from <= d <= date_to)

    results = {}
    semaphore = asyncio.Semaphore(8)

    async def fetch_one(d, idx):
        async with semaphore:
            if progress_cb:
                progress_cb({
                    "status": "expanding",
                    "direction": direction_label,
                    "date": d.strftime("%d.%m.%Y"),
                    "day": idx,
                    "total_days": len(flight_dates),
                })
            itin = await get_transit_itinerary(client, origin, destination, d.strftime("%d/%m/%Y"))
            if itin is not None:
                results[d] = itin
            await asyncio.sleep(0.2)

    await asyncio.gather(*(fetch_one(d, i) for i, d in enumerate(flight_dates, start=1)))
    return results


async def scrape_transit_pair_with_client(client, origin, destination, date_from, date_to,
                                          progress_cb=None):
    """
    Scrape ONE direction of a connecting route (transit routes are directional,
    unlike routes.json pairs). Returns row dicts for dates that offer a
    connection — no filler rows for empty days.
    """
    collection_date = datetime.now().date()

    if progress_cb:
        progress_cb({"status": "start", "message": f"Collecting {origin}→(hub)→{destination}"})
    itineraries = await _scrape_transit_route_api(
        client, origin, destination, date_from, date_to, progress_cb,
        f"{origin}→{destination}",
    )

    rows = []
    for d in sorted(itineraries):
        itin = itineraries[d]
        seg1, seg2 = itin["segments"]
        rows.append({
            "flight_date": d,
            "flight_date_leg2": itin["leg2_dep"].date(),
            "weekday": d.isoweekday(),
            "via": itin["via"],
            "transfer_minutes": itin["transfer_minutes"],
            "transfer_str": itin["transfer_str"],
            # Local departure times (the site's own local-time strings).
            "dep_time_leg1": itin["leg1_dep"].strftime("%H:%M"),
            "dep_time_leg2": itin["leg2_dep"].strftime("%H:%M"),
            "price_base": itin["price_base"],
            "price_optimal": itin["price_optimal"],
            "seg1_code": seg1["code"],
            "seg1_flight": seg1["flight"],
            "seg1_fareclass": seg1["fare_class"],
            "seg1_amount": seg1["amount"],
            "seg2_code": seg2["code"],
            "seg2_flight": seg2["flight"],
            "seg2_fareclass": seg2["fare_class"],
            "seg2_amount": seg2["amount"],
            "days_to_departure": (d - collection_date).days,
            "collection_date": collection_date,
        })
    return rows


async def scrape_many_transit_routes(client, routes, date_from, date_to, progress_cb=None,
                                     max_concurrent=4, on_route_done=None):
    """
    Scrape many DIRECTIONAL transit routes on one shared session.
    routes: [(origin, destination)]. Mirrors scrape_many_routes(): one route's
    failure never aborts the others; on_route_done fires per route for
    incremental persistence.
    """
    results = {}
    semaphore = asyncio.Semaphore(max_concurrent)
    done_count = 0

    async def run_one(origin, destination):
        nonlocal done_count
        async with semaphore:
            try:
                rows = await scrape_transit_pair_with_client(
                    client, origin, destination, date_from, date_to
                )
                result = {"rows": rows}
            except Exception as e:
                # Some exceptions (e.g. httpx.ReadTimeout()) stringify to "" —
                # always keep the type name so a failed-route log entry is
                # actually diagnosable instead of a bare "route: ".
                result = {"error": f"{type(e).__name__}: {e}" if str(e) else type(e).__name__}
            results[(origin, destination)] = result
            if on_route_done:
                try:
                    on_route_done(origin, destination, result)
                except Exception as e:
                    # The callback handles its own persistence failures (they
                    # surface as failed routes in batch_runner); this backstop
                    # only catches unexpected callback bugs. Never let them
                    # abort the other routes — but never hide them either.
                    print(f"[scrape] on_route_done crashed for {origin}-{destination}: "
                          f"{type(e).__name__}: {e}")
            done_count += 1
            if progress_cb:
                progress_cb({
                    "status": "route_done",
                    "route": f"{origin}-{destination}",
                    "done": done_count,
                    "total": len(routes),
                    "ok": "rows" in result,
                })

    await asyncio.gather(*(run_one(o, d) for o, d in routes))
    return results


async def scrape_prices_api(origin, destination, date_from_str, date_to_str, progress_cb=None):
    """
    Same signature/output shape as scraper.scrape_prices(), but backed by the
    site's internal JSON API instead of clicking through the calendar UI.
    Bootstraps its own session — for multi-route runs use bootstrap_session()
    once + scrape_many_routes() instead.
    """
    date_from = datetime.strptime(date_from_str, "%Y-%m-%d").date()
    date_to = datetime.strptime(date_to_str, "%Y-%m-%d").date()

    if progress_cb:
        progress_cb({"status": "start", "message": "Connecting..."})
    client = await bootstrap_session()

    try:
        rows = await scrape_pair_with_client(
            client, origin, destination, date_from, date_to, progress_cb
        )
    finally:
        await client.aclose()

    if progress_cb:
        progress_cb({"status": "done", "rows": len(rows)})

    return rows
