import os
import sys
import html
import time
import json
import logging
import traceback
from datetime import datetime, timedelta

import requests
import redis

# ------------------------------------------------------------------
# Logging
# ------------------------------------------------------------------
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
log = logging.getLogger("divar-bot")


# ==================================================================
# SEND MODE
# ------------------------------------------------------------------
# False -> "seed" run : traverses every matching ad, writes all
#          discovered tokens to Redis, does NOT enrich and does NOT
#          call the Telegram API.
# True  -> "normal"   : enrich newly discovered tokens and deliver.
# ==================================================================
SEND_TELEGRAM_MESSAGES = True


# ==================================================================
# SEARCH FILTERS
# ==================================================================
SEARCH_MIN_PRICE_TOMAN     = 500_000_000
SEARCH_MAX_PRICE_TOMAN     = 2_000_000_000
SEARCH_MIN_PRODUCTION_YEAR = "1390"

SERVER_CATEGORY       = "light"
SERVER_CHASSIS_STATUS = "both-healthy"
SERVER_MOTOR_STATUS   = "healthy"
SERVER_FUEL_TYPE      = ["benzine"]
SERVER_BODY_STATUS    = ["intact", "some-scratches"]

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

TARGET_CITY_IDS = ["889"]


# ==================================================================
# SESSION-BOUND PAYLOAD VALUES
# ==================================================================
REQUEST_TRIGGER     = "REQUEST_TRIGGER_NORMAL"
DIVAR_SEARCH_UID    = "f884d2d1-3137-4413-a489-d2ae62a63686"
DIVAR_VIEWED_TOKENS = (
    "H4sIAAAAAAAE/wDXACj/d2FOWUxKeFMsZ2F5Zk84clMsZ2E0ZllZQ3Usd2FQVWlZaU0s"
    "d2FQSVNFbFIsd2FOY0tkUkgsd2FQOEIxT3Asd2FLa1d0TWcsd2FGRTI3TTUsd2FQ"
    "WXhJRmosd2FQTVJPZlosd2FQTWdGNGcsd2FKSV8ydV8sd2FPd19VMHEsZ2F5X3Vw"
    "cEwsd2FPTVBfQkgsd2FPY1AzMWksd2FPRVA5ZjAsd2FPRWZqNVEsZ2E3cmd3bHMs"
    "d2E0RFhKd3Isd2FPMC0xZlUsd2FPb09QN04sd2FPVS0wMVoDAAMIf2zXAAAA"
)
DIVAR_SEARCH_HASH   = "9cb600072dee89bce098e8fdd36a176e"
DIVAR_FILTERS_HASH  = "nLYABy3uibzgmOj902oXbg=="


# ==================================================================
# ENVIRONMENT / ENDPOINTS
# ==================================================================
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
TELEGRAM_CHAT_ID   = os.getenv("TELEGRAM_CHAT_ID")
REDIS_HOST         = os.getenv("REDIS_HOST")
REDIS_PORT         = int(os.getenv("REDIS_PORT") or 6379)
REDIS_USERNAME     = os.getenv("REDIS_USERNAME") or "default"
REDIS_PASSWORD     = os.getenv("REDIS_PASSWORD")

DIVAR_API_URL          = "https://api.divar.ir/v8/postlist/w/search"
DIVAR_POST_DETAILS_URL = "https://api.divar.ir/v8/posts-v2/web/{token}"
TELEGRAM_URL           = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
DIVAR_AD_BASE_URL      = "https://divar.ir/v/"

MIN_POOL_SIZE_FOR_PRUNE = 20

ENRICH_TIMEOUT      = 15
ENRICH_MAX_ATTEMPTS = 3
ENRICH_SLEEP_BEFORE = 0.5
ENRICH_SLEEP_AFTER  = 0.5

HTTP_ATTEMPTS        = 3
HTTP_BACKOFF_BASE    = 2
RESPONSE_SNIPPET_LEN = 300   # max chars of a failed response body to log


# ==================================================================
# Generic helpers
# ==================================================================
PERSIAN_DIGITS = "۰۱۲۳۴۵۶۷۸۹"


def to_persian_digits(value):
    if value is None:
        return ""
    return str(value).translate(str.maketrans("0123456789", PERSIAN_DIGITS))


def mask_secret(value, visible=4):
    """Mask a secret for safe logging without leaking the full value."""
    if not value:
        return "<empty>"
    s = str(value)
    if len(s) <= visible * 2:
        return "*" * len(s)
    return f"{s[:visible]}...{s[-visible:]} (len={len(s)})"


def utc_now_iso():
    """UTC timestamp with microsecond precision and a trailing Z."""
    now = datetime.utcnow()
    return now.strftime("%Y-%m-%dT%H:%M:%S.") + f"{now.microsecond:06d}000Z"


# ==================================================================
# Redis
# ==================================================================
redis_client = None  # initialised in main()


def connect_redis():
    try:
        client = redis.Redis(
            host=REDIS_HOST, port=REDIS_PORT,
            username=REDIS_USERNAME, password=REDIS_PASSWORD,
            decode_responses=True,
            socket_connect_timeout=10, socket_timeout=10,
        )
        client.ping()
        log.info("Redis connected at %s:%d (user=%s)", REDIS_HOST, REDIS_PORT, REDIS_USERNAME)
        return client
    except Exception as e:
        log.error("Redis connection failed: %s: %s", type(e).__name__, e)
        return None


def load_tokens():
    try:
        data = redis_client.get("divar_tokens")
        if not data:
            log.info("Redis key 'divar_tokens' is absent or empty")
            return []
        parsed = json.loads(data)
        if not isinstance(parsed, list):
            log.error("Redis key 'divar_tokens' is %s, expected JSON list", type(parsed).__name__)
            return []
        return parsed
    except json.JSONDecodeError as e:
        log.error("Redis key 'divar_tokens' contains invalid JSON: %s", e)
        return []
    except Exception as e:
        log.error("Failed to load tokens from Redis: %s: %s", type(e).__name__, e)
        return []


def save_tokens(tokens_list):
    try:
        redis_client.set("divar_tokens", json.dumps(list(tokens_list)))
        log.info("Persisted %d tokens to Redis", len(tokens_list))
        return True
    except Exception as e:
        log.error("Failed to persist tokens to Redis: %s: %s", type(e).__name__, e)
        return False


# ==================================================================
# HTTP layer with diagnostics
# ==================================================================
def _log_failed_response(url, attempt, resp):
    body  = (resp.text or "")[:RESPONSE_SNIPPET_LEN]
    ctype = resp.headers.get("Content-Type", "?")
    log.error(
        "HTTP %s on attempt %d/%d | url=%s | content-type=%s | body=%r",
        resp.status_code, attempt, HTTP_ATTEMPTS, url, ctype, body,
    )


def request_with_retry(url, timeout=20, **kwargs):
    """POST with retries. On total failure the raised RuntimeError embeds
    the last status code and response body so the caller can decide what
    went wrong (auth vs. filters vs. transport)."""
    last_response = None
    last_exc      = None

    for attempt in range(1, HTTP_ATTEMPTS + 1):
        try:
            resp = requests.post(url, timeout=timeout, **kwargs)
            if resp.status_code == 200:
                if attempt > 1:
                    log.info("Request succeeded on attempt %d", attempt)
                return resp
            _log_failed_response(url, attempt, resp)
            last_response = resp
        except requests.RequestException as e:
            last_exc = e
            log.warning(
                "Transport error on attempt %d/%d: %s: %s",
                attempt, HTTP_ATTEMPTS, type(e).__name__, e,
            )
        time.sleep(HTTP_BACKOFF_BASE ** attempt)

    if last_response is not None:
        body = (last_response.text or "")[:RESPONSE_SNIPPET_LEN]
        raise RuntimeError(
            f"Request to {url} failed after {HTTP_ATTEMPTS} attempts. "
            f"Last status={last_response.status_code}, body={body!r}"
        )
    if last_exc is not None:
        raise last_exc
    raise RuntimeError(f"Request to {url} failed after {HTTP_ATTEMPTS} attempts")


# ==================================================================
# Diagnostics
# ==================================================================
def run_diagnostics():
    """Log environment, configuration, and Redis state before the run.
    Never raises - failures here are reported but not fatal."""
    log.info("=" * 70)
    log.info("DIAGNOSTICS")
    log.info("=" * 70)
    log.info("Python: %s", sys.version.replace("\n", " "))
    log.info("Send mode: %s", "NORMAL" if SEND_TELEGRAM_MESSAGES else "SEED")
    log.info("API URL: %s", DIVAR_API_URL)
    log.info("City IDs: %s", TARGET_CITY_IDS)

    log.info("TELEGRAM_BOT_TOKEN set: %s (mask=%s)",
             bool(TELEGRAM_BOT_TOKEN), mask_secret(TELEGRAM_BOT_TOKEN))
    log.info("TELEGRAM_CHAT_ID set: %s", bool(TELEGRAM_CHAT_ID))
    log.info("REDIS_HOST: %s", REDIS_HOST)
    log.info("REDIS_PORT: %s", REDIS_PORT)
    log.info("REDIS_PASSWORD set: %s", bool(REDIS_PASSWORD))

    log.info("DIVAR_SEARCH_UID: %s", DIVAR_SEARCH_UID)
    log.info("DIVAR_SEARCH_HASH: %s", DIVAR_SEARCH_HASH)
    log.info("DIVAR_FILTERS_HASH: %s", DIVAR_FILTERS_HASH)
    log.info("DIVAR_VIEWED_TOKENS: %s", mask_secret(DIVAR_VIEWED_TOKENS, visible=8))
    log.info("Brand count: %d", len(SERVER_BRAND_MODELS))
    log.info("Price range: %d..%d Toman",
             SEARCH_MIN_PRICE_TOMAN, SEARCH_MAX_PRICE_TOMAN)

    if redis_client is not None:
        try:
            log.info("Redis DBSIZE: %d", redis_client.dbsize())
        except Exception as e:
            log.error("Redis DBSIZE failed: %s: %s", type(e).__name__, e)
    log.info("=" * 70)


def summarise_payload(req):
    """Produce a log-safe summary of a search payload for comparison
    against a captured browser request."""
    pd = req.get("pagination_data", {})
    fd = (((req.get("search_data") or {}).get("form_data") or {}).get("data") or {})
    return {
        "search_uid":     pd.get("search_uid"),
        "filters_hash":   pd.get("filters_hash"),
        "search_hash":    (pd.get("search_bookmark_info") or {}).get("search_hash"),
        "last_post_date": pd.get("last_post_date"),
        "page":           pd.get("page"),
        "filter_keys":    sorted(fd.keys()),
        "brand_count":    len(((fd.get("brand_model") or {}).get("repeated_string") or {}).get("value") or []),
    }


def validate_search_response(data):
    """Return (ok, reason). Detects responses that reached the server but
    lack the fields the bot relies on, so pagination does not silently
    stop."""
    if not isinstance(data, dict):
        return False, f"top-level type is {type(data).__name__}, expected dict"

    keys = set(data.keys())
    if not (keys & {"list_widgets", "action_log", "pagination"}):
        return False, (
            "response has none of 'list_widgets', 'action_log', 'pagination' "
            f"(keys={sorted(keys)[:8]})"
        )

    pag = data.get("pagination") or {}
    if pag and "data" not in pag:
        return False, f"'pagination' has no 'data' (keys={sorted(pag.keys())})"

    return True, "ok"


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
            log.warning("Details HTTP %s on attempt %d/%d for %s",
                        r.status_code, attempt, ENRICH_MAX_ATTEMPTS, token)
            if r.status_code == 404:
                return None
        except requests.RequestException as e:
            log.warning("Details transport error on attempt %d/%d for %s: %s",
                        attempt, ENRICH_MAX_ATTEMPTS, token, e)
        time.sleep(2 ** attempt)
    log.warning("Details exhausted retries for %s", token)
    return None


def extract_details(raw):
    result = {
        "brand_model": "", "year": "", "price": "", "color": "",
        "mileage": "", "insurance": "", "description": "",
        "image_url": "", "image_count": 0,
    }
    if not raw:
        return result

    seo    = raw.get("seo") or {}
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
# Telegram + formatting
# ==================================================================
def send_telegram(text):
    payload = {"chat_id": TELEGRAM_CHAT_ID, "text": text, "parse_mode": "HTML"}
    try:
        r = requests.post(TELEGRAM_URL, data=payload, timeout=15)
        if r.status_code != 200:
            log.error("Telegram HTTP %s: %s",
                      r.status_code, (r.text or "")[:RESPONSE_SNIPPET_LEN])
            return False
        return True
    except requests.RequestException as e:
        log.error("Telegram transport error: %s: %s", type(e).__name__, e)
        return False


def get_city(widget):
    d = widget.get("data", {}) or {}
    web_info = (d.get("action") or {}).get("payload", {}).get("web_info", {}) or {}
    return web_info.get("city_persian") or ""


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
    line = []
    if brand_model: line.append(brand_model)
    if year:        line.append(f"مدل {to_persian_digits(year)}")
    if line:        parts.append(f"<b>{' - '.join(line)}</b>")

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
# Payload builder
# ==================================================================
def _range_with_value(min_v=None, max_v=None):
    inner = {}
    if min_v is not None: inner["minimum"] = str(min_v)
    if max_v is not None: inner["maximum"] = str(max_v)
    inner["value"] = dict(inner)
    return {"number_range": inner}


def build_search_request():
    data_filters = {
        "brand_model":     {"repeated_string": {"value": SERVER_BRAND_MODELS}},
        "chassis_status":  {"str": {"value": SERVER_CHASSIS_STATUS}},
        "motor_status":    {"str": {"value": SERVER_MOTOR_STATUS}},
        "category":        {"str": {"value": SERVER_CATEGORY}},
        "price":           _range_with_value(SEARCH_MIN_PRICE_TOMAN, SEARCH_MAX_PRICE_TOMAN),
        "fuel_type":       {"repeated_string": {"value": SERVER_FUEL_TYPE}},
        "body_status":     {"repeated_string": {"value": SERVER_BODY_STATUS}},
        "production-year": _range_with_value(SEARCH_MIN_PRODUCTION_YEAR, None),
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
            "first_page_viewed_at": utc_now_iso(),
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


def advance_pagination(req, new_last, widgets_count):
    req["pagination_data"]["last_post_date"]            = new_last
    req["pagination_data"]["page"]                     += 1
    req["pagination_data"]["layer_page"]               += 1
    req["pagination_data"]["cumulative_widgets_count"] += widgets_count


# ==================================================================
# Bootstrap (populates Redis when the pool is empty)
# ==================================================================
def bootstrap_tokens():
    log.info("Bootstrap: token pool empty, collecting up to 50 days")
    req = build_search_request()
    log.info("Bootstrap payload summary: %s", summarise_payload(req))

    try:
        resp = request_with_retry(DIVAR_API_URL, json=req)
    except Exception as e:
        log.error("Bootstrap initial request failed: %s", e)
        return []

    try:
        data = resp.json()
    except json.JSONDecodeError as e:
        log.error("Bootstrap: response is not JSON: %s | snippet=%r",
                  e, (resp.text or "")[:RESPONSE_SNIPPET_LEN])
        return []

    ok, reason = validate_search_response(data)
    if not ok:
        log.error("Bootstrap: unexpected response shape: %s", reason)
        return []

    last_date = (data.get("pagination") or {}).get("data", {}).get("last_post_date")
    if not last_date:
        log.error("Bootstrap: no last_post_date on first page: pagination=%r",
                  data.get("pagination"))
        return []

    try:
        last_dt = datetime.strptime(last_date, "%Y-%m-%dT%H:%M:%S.%fZ")
    except ValueError as e:
        log.error("Bootstrap: cannot parse last_post_date %r: %s", last_date, e)
        return []

    date_limit = (last_dt - timedelta(days=50)).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
    log.info("Bootstrap date floor: %s", date_limit)

    tokens = set()
    page   = 0

    while True:
        page += 1
        log.info("Bootstrap page %d (last_post_date=%s, page=%s)",
                 page, req["pagination_data"]["last_post_date"], req["pagination_data"]["page"])
        try:
            resp = request_with_retry(DIVAR_API_URL, json=req)
        except Exception as e:
            log.error("Bootstrap page %d failed: %s", page, e)
            break

        try:
            data = resp.json()
        except json.JSONDecodeError as e:
            log.error("Bootstrap page %d non-JSON response: %s", page, e)
            break

        widgets = data.get("list_widgets") or []
        added   = (((data.get("action_log") or {})
                        .get("server_side_info") or {})
                        .get("info") or {}).get("tokens") or []
        before  = len(tokens)
        tokens.update(added)
        log.info("Bootstrap page %d: widgets=%d tokens_added=%d pool=%d",
                 page, len(widgets), len(tokens) - before, len(tokens))

        new_last = (data.get("pagination") or {}).get("data", {}).get("last_post_date")
        has_next = (data.get("pagination") or {}).get("has_next_page", False)

        if new_last and new_last < date_limit:
            log.info("Bootstrap: reached date floor (%s < %s)", new_last, date_limit)
            break
        if not has_next or not new_last:
            log.info("Bootstrap: no more pages (has_next=%s, last=%s)", has_next, new_last)
            break

        advance_pagination(req, new_last, len(widgets))

    log.info("Bootstrap finished: %d unique tokens across %d page(s)",
             len(tokens), page)
    return list(tokens)


# ==================================================================
# Main run
# ==================================================================
def run():
    old_pool = set(load_tokens())
    log.info("Loaded %d tokens from Redis", len(old_pool))

    # First-ever execution: only populate Redis.
    if not old_pool:
        boot = bootstrap_tokens()
        if boot:
            save_tokens(boot)
        else:
            log.error("Bootstrap produced 0 tokens - nothing written to Redis")
        log.info("Bootstrap run complete. Exiting without Telegram delivery.")
        return

    req = build_search_request()
    log.info("Run payload summary: %s", summarise_payload(req))

    # ---- initial request ----
    try:
        resp = request_with_retry(DIVAR_API_URL, json=req)
    except Exception as e:
        log.error("Initial search request failed: %s", e)
        return

    try:
        first_data = resp.json()
    except json.JSONDecodeError as e:
        log.error("Initial response is not JSON: %s | snippet=%r",
                  e, (resp.text or "")[:RESPONSE_SNIPPET_LEN])
        return

    ok, reason = validate_search_response(first_data)
    if not ok:
        log.error("Initial response shape invalid: %s", reason)
        return

    first_date = (first_data.get("pagination") or {}).get("data", {}).get("last_post_date")
    if not first_date:
        log.error("Initial response has no last_post_date: pagination=%r",
                  first_data.get("pagination"))
        return

    try:
        first_dt = datetime.strptime(first_date, "%Y-%m-%dT%H:%M:%S.%fZ")
    except ValueError as e:
        log.error("Cannot parse first_post_date %r: %s", first_date, e)
        return

    date_limit = (first_dt - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
    log.info("Search date floor: %s", date_limit)
    log.info("Send mode: %s", "NORMAL" if SEND_TELEGRAM_MESSAGES else "SEED")

    current_pool     = set()
    new_tokens       = []
    sent_count       = 0
    enriched_count   = 0
    page             = 0
    search_completed = False

    while True:
        page += 1
        try:
            resp = request_with_retry(DIVAR_API_URL, json=req)
        except Exception as e:
            log.error("Page %d request failed: %s", page, e)
            break

        try:
            data = resp.json()
        except json.JSONDecodeError as e:
            log.error("Page %d response is not JSON: %s", page, e)
            break

        widgets = data.get("list_widgets") or []
        log.info("Page %d: widgets=%d total_new_tokens_so_far=%d",
                 page, len(widgets), len(new_tokens))

        for widget in widgets:
            token = (widget.get("data") or {}).get("token", "")
            if not token:
                log.debug("Widget without token skipped: title=%r",
                          (widget.get("data") or {}).get("title"))
                continue

            current_pool.add(token)

            if token in old_pool:
                continue

            new_tokens.append(token)

            # ---- Telegram send block ----
            if SEND_TELEGRAM_MESSAGES:
                title_raw = (widget.get("data") or {}).get("title") or ""
                if "حواله" in title_raw:
                    log.info("Skip send (title contains 'حواله'): %s", token)
                else:
                    time.sleep(ENRICH_SLEEP_BEFORE)
                    raw_details = fetch_ad_details(token)
                    details = extract_details(raw_details) if raw_details else None
                    if details:
                        enriched_count += 1
                    else:
                        log.warning("Enrichment unavailable; using basic message: %s", token)

                    if send_telegram(format_message(widget, details)):
                        sent_count += 1
                    time.sleep(1)
            # ---- end Telegram block ----

            if len(new_tokens) % 10 == 0:
                union = old_pool | set(new_tokens)
                save_tokens(list(union))
                log.info("Checkpoint: %d tokens persisted", len(union))

        new_last = (data.get("pagination") or {}).get("data", {}).get("last_post_date")
        has_next = (data.get("pagination") or {}).get("has_next_page", False)

        if new_last and new_last < date_limit:
            log.info("Reached date floor (%s < %s) - stopping pagination",
                     new_last, date_limit)
            search_completed = True
            break
        if has_next and new_last:
            advance_pagination(req, new_last, len(widgets))
        else:
            log.info("Pagination end (has_next=%s, last=%s)", has_next, new_last)
            search_completed = True
            break

    # ---- persist ----
    if search_completed and len(current_pool) >= MIN_POOL_SIZE_FOR_PRUNE:
        intersection = old_pool & current_pool
        final_pool   = current_pool
        log.info(
            "Prune accepted: old=%d current=%d kept=%d removed=%d final=%d",
            len(old_pool), len(current_pool), len(intersection),
            len(old_pool) - len(intersection), len(final_pool),
        )
    else:
        final_pool = old_pool | set(new_tokens)
        log.warning(
            "Prune skipped (completed=%s current_pool=%d) - using union: %d",
            search_completed, len(current_pool), len(final_pool),
        )

    save_tokens(list(final_pool))
    log.info(
        "Run finished: mode=%s pages=%d new_tokens=%d sent=%d enriched=%d pool=%d",
        "NORMAL" if SEND_TELEGRAM_MESSAGES else "SEED",
        page, len(new_tokens), sent_count, enriched_count, len(final_pool),
    )


# ==================================================================
# Entry point
# ==================================================================
def main():
    missing = [k for k, v in {
        "TELEGRAM_BOT_TOKEN": TELEGRAM_BOT_TOKEN,
        "TELEGRAM_CHAT_ID":   TELEGRAM_CHAT_ID,
        "REDIS_HOST":         REDIS_HOST,
        "REDIS_PASSWORD":     REDIS_PASSWORD,
    }.items() if not v]
    if missing:
        log.error("Missing required environment variables: %s", ", ".join(missing))
        sys.exit(2)

    global redis_client
    redis_client = connect_redis()
    if redis_client is None:
        sys.exit(3)

    run_diagnostics()

    try:
        run()
    except Exception:
        log.exception("Unhandled exception in run():")
        log.error("Traceback:\n%s", traceback.format_exc())
        sys.exit(1)


if __name__ == "__main__":
    main()
