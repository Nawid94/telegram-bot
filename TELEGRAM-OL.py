import os
import sys
import html
import time
import json
import logging
from datetime import datetime, timedelta

import requests
import redis

# ------------------------------------------------------------------
# Logging
# ------------------------------------------------------------------
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("divar-bot")

# ==================================================================
# TELEGRAM SEND CONTROL
# ------------------------------------------------------------------
# Two-step workflow (as requested):
#
#   STEP 1 (seed run):   SEND_TELEGRAM_MESSAGES = False
#       Runs the full search with the new broader filters, populates
#       the Redis token DB with all newly-matched ads, but sends NO
#       Telegram messages. Run this ONCE manually.
#
#   STEP 2 (normal run): SEND_TELEGRAM_MESSAGES = True
#       Restores normal daily operation. Because the seed run already
#       inserted every currently-matching ad into the pool, only ads
#       posted after the seed run will trigger Telegram messages.
# ==================================================================
SEND_TELEGRAM_MESSAGES = False  # <-- Set to True after the seed run

# ==================================================================
# FILTER SETTINGS — matched to the provided JSON search request
# ==================================================================
SEARCH_MAX_PRICE_TOMAN     = 2_000_000_000
SEARCH_MIN_PRICE_TOMAN     = 500_000_000
SEARCH_MIN_PRODUCTION_YEAR = "1390"

# Server-side filters
SERVER_CATEGORY       = "light"
SERVER_CHASSIS_STATUS = "both-healthy"
SERVER_MOTOR_STATUS   = "healthy"
SERVER_FUEL_TYPE      = ["benzine"]
SERVER_BODY_STATUS    = ["intact", "some-scratches"]

# Brand / model list (exactly as in the provided JSON)
SERVER_BRAND_MODELS = [
    "Audi", "Amg", "Arisan", "Ario", "Alfa Romeo", "Amico", "Avatr", "IM",
    "Opel", "Eres", "SWM", "SKYWELL", "Smart", "Škoda", "Oldsmobile", "MG",
    "MVM", "Oshan", "AVENTRA", "Iran Khodro", "Isuzu", "XPENG", "XTRIM",
    "inroads", "infiniti", "Envoy", "Iveco", "BAIC", "Brilliance", "Besturn",
    "Bestune", "Mercedes-Benz", "Borgward", "BAW", "BAC", "BMW", "BISU",
    "BYD", "Buick", "PARS KHODRO", "Pazhan", "Proton", "Peugeot", "Porsche",
    "Pontiac", "Paykan", "Tara", "Toyota", "Tigard", "Jetour", "JAC",
    "Jaguar", "Joylong", "Gac", "JMC", "GAC Gonow", "Jeep", "Geely",
    "Changan", "Changhe", "Chery", "Datsun", "Dacia", "Domy", "Dongfeng",
    "Dayun", "Daihatsu", "Delica", "Dena", "Dodge", "Daewoo", "DS",
    "Dignity", "Deer", "Runna", "Rayen", "Renault", "Rollsroyce", "Rover",
    "Roewe", "Reera", "Rich", "Respect", "Rigan", "Zamyad", "ZX_AUTO",
    "Zotye", "SsangYong", "Saipa", "Seat", "Samand", "Soueast", "Subaru",
    "Suzuki", "Citroen", "Sinad", "Sinogold", "Shahin", "Cheval", "Chevrolet",
    "Farda", "Foton", "Ford", "Volkswagen", "Fownix", "Fiat", "Fidelity",
    "Capra", "Chrysler", "KG Mobility", "Kia", "KMC", "Gaz", "Great-Wall",
    "Qingling", "Lada", "Lamari", "LAMACO", "Lamborghini", "Lexus",
    "Land Rover", "Landmark", "Lotus", "LUCANO", "Luxgen", "Luna",
    "Leapmotor", "Lifan", "Mars", "Maserati", "Mazda", "Maxmotor", "Maxus",
    "Mitsubishi", "MINI", "Nammi", "NETA", "Nissan", "Volvo",
    "IranKhodro Van", "Faw", "Narvan", "Venucia", "Voyah", "VGV",
    "Hafei Lobo", "Hummer", "Haval", "Haima", "Hanteng", "Honda", "Hongqi",
    "Hillman", "Hyosow", "Hyundai", "Uaz", "other",
]

# Active city IDs
TARGET_CITY_IDS = ["889"]

# ------------------------------------------------------------------
# Payload-specific parameters — matched to the provided JSON
# ------------------------------------------------------------------
REQUEST_TRIGGER     = "REQUEST_TRIGGER_NORMAL"
DIVAR_SEARCH_UID    = "cac534ae-b21f-4bb2-9702-c292bf476c62"
DIVAR_VIEWED_TOKENS = (
    "H4sIAAAAAAAE/wDXACj/Z2E0ZllZQ3Usd2FQVWlZaU0sd2FQSVNFbFIsd2FOY0tkUkgs"
    "d2FQOEIxT3Asd2FLa1d0TWcsd2FGRTI3TTUsd2FQWXhJRmosd2FQTVJPZlosd2FQ"
    "TWdGNGcsd2FKSV8ydV8sd2FPd19VMHEsZ2F5X3VwcEwsd2FPTVBfQkgsd2FPY1Az"
    "MWksd2FPRVA5ZjAsd2FPRWZqNVEsZ2E3cmd3bHMsd2E0RFhKd3Isd2FPMC0xZlUs"
    "d2FPb09QN04sd2FPVS0wMVosd2FPSXU0Mzcsd2FPa05hQi0DAOx4E9TXAAAA"
)
DIVAR_SEARCH_HASH   = "9cb600072dee89bce098e8fdd36a176e"
DIVAR_FILTERS_HASH  = "nLYABy3uibzgmOj902oXbg=="

# ------------------------------------------------------------------
# Config (env)
# ------------------------------------------------------------------
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
TELEGRAM_CHAT_ID   = os.getenv("TELEGRAM_CHAT_ID")
REDIS_HOST         = os.getenv("REDIS_HOST")
REDIS_PORT         = int(os.getenv("REDIS_PORT") or 6379)
REDIS_USERNAME     = os.getenv("REDIS_USERNAME") or "default"
REDIS_PASSWORD     = os.getenv("REDIS_PASSWORD")

missing = [k for k, v in {
    "TELEGRAM_BOT_TOKEN": TELEGRAM_BOT_TOKEN,
    "TELEGRAM_CHAT_ID":   TELEGRAM_CHAT_ID,
    "REDIS_HOST":         REDIS_HOST,
    "REDIS_PASSWORD":     REDIS_PASSWORD,
}.items() if not v]
if missing:
    log.error("Missing required env vars: %s", ", ".join(missing))
    sys.exit(1)

DIVAR_API_URL          = "https://api.divar.ir/v8/postlist/w/search"
DIVAR_POST_DETAILS_URL = "https://api.divar.ir/v8/posts-v2/web/{token}"
TELEGRAM_URL           = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
MIN_POOL_SIZE_FOR_PRUNE = 20

DIVAR_AD_BASE_URL = "https://divar.ir/v/"

ENRICH_TIMEOUT      = 15
ENRICH_MAX_ATTEMPTS = 3
ENRICH_SLEEP_BEFORE = 0.5
ENRICH_SLEEP_AFTER  = 0.5

# ------------------------------------------------------------------
# Redis
# ------------------------------------------------------------------
try:
    redis_client = redis.Redis(
        host=REDIS_HOST, port=REDIS_PORT,
        username=REDIS_USERNAME, password=REDIS_PASSWORD,
        decode_responses=True,
        socket_connect_timeout=10, socket_timeout=10,
    )
    redis_client.ping()
except Exception as e:
    log.error("Cannot connect to Redis: %s", e)
    sys.exit(1)

# ------------------------------------------------------------------
# Helpers
# ------------------------------------------------------------------
PERSIAN_DIGITS = "۰۱۲۳۴۵۶۷۸۹"
ARABIC_DIGITS  = "٠١٢٣٤٥٦٧٨٩"


def to_persian_digits(value):
    if value is None:
        return ""
    return str(value).translate(str.maketrans("0123456789", PERSIAN_DIGITS))


def request_with_retry(url, timeout=20, **kwargs):
    last_exc = None
    for attempt in range(1, 4):
        try:
            resp = requests.post(url, timeout=timeout, **kwargs)
            if resp.status_code == 200:
                return resp
            log.warning("HTTP %s on attempt %d from %s", resp.status_code, attempt, url)
        except requests.RequestException as e:
            last_exc = e
            log.warning("Request error on attempt %d: %s", attempt, e)
        time.sleep(2 ** attempt)
    if last_exc:
        raise last_exc
    raise RuntimeError(f"Request to {url} failed after 3 attempts")


def load_tokens():
    try:
        data = redis_client.get("divar_tokens")
        return json.loads(data) if data else []
    except Exception as e:
        log.warning("Failed to load tokens from Redis: %s", e)
        return []


def save_tokens(tokens_list):
    try:
        redis_client.set("divar_tokens", json.dumps(tokens_list))
    except Exception as e:
        log.error("Failed to save tokens to Redis: %s", e)


def send_telegram(text):
    payload = {"chat_id": TELEGRAM_CHAT_ID, "text": text, "parse_mode": "HTML"}
    try:
        r = requests.post(TELEGRAM_URL, data=payload, timeout=15)
        if r.status_code != 200:
            log.error("Telegram error %s: %s", r.status_code, r.text[:200])
            return False
        return True
    except requests.RequestException as e:
        log.error("Telegram request failed: %s", e)
        return False


def get_city(widget):
    d = widget.get("data", {}) or {}
    web_info = (d.get("action") or {}).get("payload", {}).get("web_info", {}) or {}
    return web_info.get("city_persian") or ""


# ==================================================================
# Enrichment
# ==================================================================
def fetch_ad_details(token):
    url = DIVAR_POST_DETAILS_URL.format(token=token)
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "Accept": "application/json",
        "Referer": "https://divar.ir/",
    }
    for attempt in range(1, ENRICH_MAX_ATTEMPTS + 1):
        try:
            r = requests.get(url, headers=headers, timeout=ENRICH_TIMEOUT)
            if r.status_code == 200:
                return r.json()
            log.warning("Details HTTP %s on attempt %d for %s", r.status_code, attempt, token)
            if r.status_code == 404:
                return None
        except requests.RequestException as e:
            log.warning("Details error on attempt %d for %s: %s", attempt, token, e)
        time.sleep(2 ** attempt)
    log.warning("Details fetch failed after retries for %s", token)
    return None


def extract_details(raw):
    result = {
        "brand_model": "", "year": "", "price": "", "color": "",
        "mileage": "", "insurance": "", "description": "",
        "image_url": "", "image_count": 0,
    }
    if not raw:
        return result

    seo = raw.get("seo") or {}
    schema = seo.get("post_seo_schema") or {}

    result["color"]       = schema.get("color") or ""
    result["price"]       = str((schema.get("offers") or {}).get("price") or "")
    result["mileage"]     = str((schema.get("mileageFromOdometer") or {}).get("value") or "")
    result["description"] = schema.get("description") or ""
    result["image_url"]   = schema.get("image") or ""

    brand_obj = schema.get("brand")
    if isinstance(brand_obj, dict):
        result["brand_model"] = brand_obj.get("name") or ""
    elif isinstance(brand_obj, str):
        result["brand_model"] = brand_obj

    for sec in raw.get("sections") or []:
        for w in sec.get("widgets") or []:
            wt = w.get("widget_type")
            d  = w.get("data") or {}
            if wt == "GROUP_INFO_ROW":
                for item in d.get("items") or []:
                    t = (item.get("title") or "").strip()
                    v = item.get("value")
                    if "سال تولید" in t:
                        v_str = str(v) if v is not None else ""
                        result["year"] = v_str.split(" - ")[0].strip() if " - " in v_str else v_str.strip()
            elif wt == "UNEXPANDABLE_ROW":
                t = (d.get("title") or "").strip()
                v = str(d.get("value") or "")
                if "برند و مدل" in t and v:
                    result["brand_model"] = v
                elif "بیمه" in t and v:
                    result["insurance"] = v
            elif wt == "IMAGE_CAROUSEL":
                result["image_count"] = len(d.get("items") or [])

    return result


# ==================================================================
# Message formatting
# ==================================================================
def format_message(widget, details=None):
    d        = widget.get("data", {}) or {}
    title    = html.escape(d.get("title") or "")
    red_text = html.escape(d.get("red_text") or "")
    city     = html.escape(get_city(widget))
    token    = d.get("token", "")
    ad_url   = f"{DIVAR_AD_BASE_URL}{token}" if token else ""

    if not details:
        middle      = html.escape(d.get("middle_description_text") or "")
        top         = html.escape(d.get("top_description_text") or "")
        image_url   = d.get("image_url", "")
        image_count = d.get("image_count", "0")

        parts = [f"<b>{title}</b>"]
        if middle: parts.append(f"<b>{middle}</b>")
        parts.append("")
        if top:  parts.append(f"کارکرد {top}")
        if city: parts.append(f"شهر {city}")
        parts.append("")
        if ad_url:    parts.append(f'<a href="{ad_url}">لینک مشاهده آگهی</a>')
        if image_url: parts.append(f'<a href="{image_url}">   </a>')
        parts.append(f"تعداد تصاویر {image_count} عدد")
        return "\n".join(parts)

    brand_model = html.escape(details.get("brand_model") or "")
    year        = details.get("year") or ""
    price       = details.get("price") or ""
    color       = html.escape(details.get("color") or "")
    mileage     = details.get("mileage") or ""
    insurance   = html.escape(details.get("insurance") or "")
    description = html.escape(details.get("description") or "")
    image_url   = details.get("image_url") or ""
    image_count = details.get("image_count") or 0

    parts = [f"<b>{title}</b>", ""]
    brand_line_parts = []
    if brand_model: brand_line_parts.append(brand_model)
    if year:        brand_line_parts.append(f"مدل {to_persian_digits(year)}")
    if brand_line_parts: parts.append(f"<b>{' - '.join(brand_line_parts)}</b>")

    if price:
        try:    parts.append(f"قیمت {to_persian_digits(f'{int(price):,}')} تومان")
        except ValueError: parts.append(f"قیمت {price}")

    if color: parts.append(f"رنگ {color}")
    if mileage:
        try:    parts.append(f"کارکرد {to_persian_digits(f'{int(mileage):,}')} کیلومتر")
        except ValueError: parts.append(f"کارکرد {mileage}")
    if insurance: parts.append(f"بیمه {insurance}")
    if red_text:  parts.append(red_text)
    if city:      parts.append(f"شهر {city}")

    parts.append("")
    if description:
        parts.append(description)
        parts.append("")

    if ad_url:    parts.append(f'<a href="{ad_url}">لینک مشاهده آگهی</a>')
    if image_url: parts.append(f'<a href="{image_url}">   </a>')
    if image_count: parts.append(f"تعداد تصاویر {to_persian_digits(image_count)} عدد")
    return "\n".join(parts)


# ==================================================================
# Payload building
# ==================================================================
def _utc_iso_now_ns():
    now = datetime.utcnow()
    return now.strftime("%Y-%m-%dT%H:%M:%S.") + f"{now.microsecond:06d}000Z"


def _range_with_value(min_v=None, max_v=None):
    inner = {}
    if min_v is not None: inner["minimum"] = str(min_v)
    if max_v is not None: inner["maximum"] = str(max_v)
    inner["value"] = dict(inner)
    return {"number_range": inner}


def build_search_request():
    data_filters = {
        "category":        {"str": {"value": SERVER_CATEGORY}},
        "production-year": _range_with_value(SEARCH_MIN_PRODUCTION_YEAR, None),
        "brand_model":     {"repeated_string": {"value": SERVER_BRAND_MODELS}},
        "fuel_type":       {"repeated_string": {"value": SERVER_FUEL_TYPE}},
        "price":           _range_with_value(SEARCH_MIN_PRICE_TOMAN, SEARCH_MAX_PRICE_TOMAN),
        "body_status":     {"repeated_string": {"value": SERVER_BODY_STATUS}},
        "chassis_status":  {"str": {"value": SERVER_CHASSIS_STATUS}},
        "motor_status":    {"str": {"value": SERVER_MOTOR_STATUS}},
    }

    return {
        "request_trigger": REQUEST_TRIGGER,
        "source_view": "FILTER",
        "pagination_data": {
            "@type": "type.googleapis.com/post_list.PaginationData",
            "last_post_date": None,
            "page": 1,
            "layer_page": 1,
            "search_uid": DIVAR_SEARCH_UID,
            "cumulative_widgets_count": 0,
            "viewed_tokens": DIVAR_VIEWED_TOKENS,
            "search_bookmark_info": {
                "search_hash":   DIVAR_SEARCH_HASH,
                "bookmark_state": {},
                "alert_state":    {},
            },
            "first_page_viewed_at": _utc_iso_now_ns(),
            "filters_hash": DIVAR_FILTERS_HASH,
        },
        "disable_recommendation": False,
        "map_state": {"camera_info": {"bbox": {}}},
        "search_data": {
            "form_data": {"data": data_filters},
            "server_payload": {
                "@type": "type.googleapis.com/widgets.SearchData.ServerPayload",
                "additional_form_data": {
                    "data": {"sort": {"str": {"value": "sort_date"}}}
                },
            },
        },
        "city_ids": TARGET_CITY_IDS,
        "user_selected_location": {
            "places": [{"place_id": cid} for cid in TARGET_CITY_IDS]
        },
        "previous_user_selected_location": {"places": []},
    }


def _advance_pagination(req, new_last, widgets_count):
    req["pagination_data"]["last_post_date"]            = new_last
    req["pagination_data"]["page"]                     += 1
    req["pagination_data"]["layer_page"]               += 1
    req["pagination_data"]["cumulative_widgets_count"] += widgets_count


# ==================================================================
# Bootstrap (only runs when Redis token pool is empty)
# ==================================================================
def bootstrap_tokens():
    log.info("Redis empty — bootstrapping tokens for last 50 days")
    req = build_search_request()

    try:
        resp = request_with_retry(DIVAR_API_URL, json=req)
    except Exception as e:
        log.error("Bootstrap initial request failed: %s", e)
        return []

    last_date = resp.json().get("pagination", {}).get("data", {}).get("last_post_date")
    if not last_date:
        log.error("No initial last_post_date — aborting bootstrap")
        return []

    last_dt   = datetime.strptime(last_date, "%Y-%m-%dT%H:%M:%S.%fZ")
    date_limit = (last_dt - timedelta(days=50)).strftime("%Y-%m-%dT%H:%M:%S.%fZ")

    tokens = set()
    while True:
        try:
            resp = request_with_retry(DIVAR_API_URL, json=req)
        except Exception as e:
            log.error("Bootstrap page request failed: %s", e)
            break
        data = resp.json()
        widgets = data.get("list_widgets") or []
        tokens.update(
            data.get("action_log", {})
                .get("server_side_info", {})
                .get("info", {})
                .get("tokens", [])
        )
        new_last = data.get("pagination", {}).get("data", {}).get("last_post_date")
        has_next = data.get("pagination", {}).get("has_next_page", False)
        if new_last and new_last < date_limit:
            break
        if has_next and new_last:
            _advance_pagination(req, new_last, len(widgets))
        else:
            break

    log.info("Bootstrap collected %d unique tokens", len(tokens))
    return list(tokens)


# ==================================================================
# Main run
# ==================================================================
def run():
    old_pool = set(load_tokens())

    if not old_pool:
        boot = bootstrap_tokens()
        save_tokens(boot)
        log.info("Bootstrap complete (%d tokens). Exiting without sending messages.", len(boot))
        return

    run_mode = "NORMAL (Telegram enabled)" if SEND_TELEGRAM_MESSAGES else "SEED (no Telegram, DB update only)"
    log.info("Run mode: %s", run_mode)
    log.info("Old pool size: %d tokens", len(old_pool))

    req = build_search_request()

    try:
        resp = request_with_retry(DIVAR_API_URL, json=req)
    except Exception as e:
        log.error("Initial fetch failed: %s", e)
        return

    first_date = resp.json().get("pagination", {}).get("data", {}).get("last_post_date")
    if not first_date:
        log.error("No first_post_date — aborting")
        return
    first_dt   = datetime.strptime(first_date, "%Y-%m-%dT%H:%M:%S.%fZ")
    date_limit = (first_dt - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%S.%fZ")

    current_pool   = set()
    new_tokens     = []
    sent_count     = 0
    enriched_count = 0
    page           = 0
    search_completed = False

    while True:
        page += 1
        try:
            resp = request_with_retry(DIVAR_API_URL, json=req)
        except Exception as e:
            log.error("Page %d request failed: %s", page, e)
            break

        data    = resp.json()
        widgets = data.get("list_widgets") or []

        for widget in widgets:
            token = (widget.get("data") or {}).get("token", "")
            if not token:
                continue

            current_pool.add(token)

            if token in old_pool:
                continue

            new_tokens.append(token)

            # ═══════════════════════════════════════════════════════════════
            # TELEGRAM SEND SECTION — controlled by SEND_TELEGRAM_MESSAGES
            # ───────────────────────────────────────────────────────────────
            # When SEND_TELEGRAM_MESSAGES = False (seed run):
            #   - tokens are still collected into new_tokens and saved to Redis
            #   - enrichment and Telegram sending are BOTH skipped
            #   - sent_count and enriched_count stay at 0
            #
            # When SEND_TELEGRAM_MESSAGES = True (normal run):
            #   - full enrichment + Telegram delivery is executed
            # ═══════════════════════════════════════════════════════════════
            if SEND_TELEGRAM_MESSAGES:
                title_raw = (widget.get("data") or {}).get("title") or ""
                if "حواله" in title_raw:
                    log.info("Skipped Telegram send (title contains 'حواله'): %s", token)
                else:
                    time.sleep(ENRICH_SLEEP_BEFORE)
                    raw_details = fetch_ad_details(token)
                    details = None
                    if raw_details:
                        details = extract_details(raw_details)
                        enriched_count += 1
                    else:
                        log.warning("Enrichment failed, sending basic message: %s", token)

                    if send_telegram(format_message(widget, details)):
                        sent_count += 1
                    time.sleep(1)
            # ═══════════════════════════════════════════════════════════════

            if len(new_tokens) % 10 == 0:
                save_tokens(list(old_pool | set(new_tokens)))
                log.info("Checkpoint (safe): %d tokens", len(old_pool | set(new_tokens)))

        new_last = (data.get("pagination") or {}).get("data", {}).get("last_post_date")
        has_next = (data.get("pagination") or {}).get("has_next_page", False)
        if new_last and new_last < date_limit:
            search_completed = True
            break
        if has_next and new_last:
            _advance_pagination(req, new_last, len(widgets))
        else:
            search_completed = True
            break

    if search_completed and len(current_pool) >= MIN_POOL_SIZE_FOR_PRUNE:
        pruned_intersection = old_pool & current_pool
        final_pool = current_pool
        log.info(
            "Prune OK — old=%d, current=%d, intersection=%d, removed=%d, final=%d",
            len(old_pool), len(current_pool), len(pruned_intersection),
            len(old_pool) - len(pruned_intersection), len(final_pool),
        )
    else:
        final_pool = old_pool | set(new_tokens)
        log.warning(
            "Prune skipped (completed=%s, current_pool=%d). Safe union: %d tokens",
            search_completed, len(current_pool), len(final_pool),
        )

    save_tokens(list(final_pool))
    log.info(
        "Run complete. Mode=%s. Newly discovered: %d tokens. Sent: %d ads (%d enriched). Pool: %d tokens.",
        "NORMAL" if SEND_TELEGRAM_MESSAGES else "SEED",
        len(new_tokens), sent_count, enriched_count, len(final_pool),
    )


if __name__ == "__main__":
    run()
