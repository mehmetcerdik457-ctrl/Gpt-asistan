"""Explicit read-only KRAL subscription catalogue probe; never writes to Play."""
import argparse
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request

PACKAGE = "com.example.gptasistan.genesis"
BASE = "https://androidpublisher.googleapis.com/androidpublisher/v3/applications/" + PACKAGE + "/subscriptions"
MAX_BYTES = 2 * 1024 * 1024
MAX_REQUESTS = 100
ID = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,99}\Z")
STATES = {"ACTIVE", "DRAFT", "INACTIVE", "STATE_UNSPECIFIED"}


class Denied(Exception):
    def __init__(self, code, status=None):
        self.code, self.status = code, status


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError()
        result[key] = value
    return result


def valid_id(value):
    if not isinstance(value, str) or not ID.fullmatch(value):
        raise Denied("CATALOG_INVALID_RESPONSE")
    return value


def objects(value):
    if not isinstance(value, list) or any(not isinstance(row, dict) for row in value):
        raise Denied("CATALOG_INVALID_RESPONSE")
    return value


def state(row):
    value = row.get("state", "STATE_UNSPECIFIED")
    if not isinstance(value, str) or value not in STATES:
        raise Denied("CATALOG_INVALID_RESPONSE")
    return value


def region(row):
    code = row.get("regionCode")
    availability = row.get("newSubscriberAvailability", False)
    if not isinstance(code, str) or not re.fullmatch(r"[A-Z]{2}", code) or type(availability) is not bool:
        raise Denied("CATALOG_INVALID_RESPONSE")
    price = row.get("price")
    safe_price = None
    if price is not None:
        if not isinstance(price, dict):
            raise Denied("CATALOG_INVALID_RESPONSE")
        currency, units, nanos = price.get("currencyCode"), price.get("units", "0"), price.get("nanos", 0)
        if (not isinstance(currency, str) or not re.fullmatch(r"[A-Z]{3}", currency)
                or not isinstance(units, str) or not re.fullmatch(r"[0-9]{1,19}", units)
                or type(nanos) is not int or not 0 <= nanos < 10**9):
            raise Denied("CATALOG_INVALID_RESPONSE")
        safe_price = {"currency_code": currency, "units": units, "nanos": nanos}
    return {"region": code, "new_subscribers": availability, "price": safe_price}


def base_report():
    return {"package": PACKAGE, "status": "BLOCKED", "code": "NOT_CHECKED",
            "http_status": None, "products": [], "missing_configured_products": [],
            "catalogue_ready": False, "catalogue_readiness": "NOT_CHECKED",
            "unavailable_configured_products": [],
            "production_accepted": False, "console_role_verified": False,
            "payments_changed": False, "live_purchase_verified": False}


def probe(access_token, *, opener=None, expected_products=()):
    result = base_report()
    try:
        if (not isinstance(access_token, str) or not 1 <= len(access_token) <= 8192
                or not access_token.isascii() or any(not 33 <= ord(c) <= 126 for c in access_token)):
            raise Denied("INVALID_SERVER_CREDENTIAL")
        expected = {valid_id(value) for value in expected_products}
        open_request = opener or urllib.request.build_opener(NoRedirect()).open
        remaining = MAX_REQUESTS

        def pages(path, field):
            nonlocal remaining
            seen = set()
            token = None
            for _ in range(20):
                if remaining <= 0:
                    raise Denied("CATALOG_REQUEST_LIMIT")
                remaining -= 1
                params = {"pageSize": 100}
                if token:
                    params["pageToken"] = token
                req = urllib.request.Request(path + "?" + urllib.parse.urlencode(params),
                      headers={"Authorization": "Bearer " + access_token, "Accept": "application/json"}, method="GET")
                try:
                    with open_request(req, timeout=8) as resp:
                        if resp.status != 200:
                            raise Denied("PLAY_HTTP_ERROR", resp.status if type(resp.status) is int else None)
                        raw = resp.read(MAX_BYTES + 1)
                except urllib.error.HTTPError as exc:
                    status = exc.code if type(exc.code) is int and 100 <= exc.code <= 599 else None
                    exc.close()
                    raise Denied(f"PLAY_HTTP_{status}" if status else "PLAY_HTTP_ERROR", status) from None
                except (OSError, TimeoutError, urllib.error.URLError):
                    raise Denied("PLAY_UNAVAILABLE") from None
                if not isinstance(raw, bytes) or len(raw) > MAX_BYTES:
                    raise Denied("CATALOG_RESPONSE_TOO_LARGE")
                data = json.loads(raw.decode("utf-8"), object_pairs_hook=unique)
                if not isinstance(data, dict):
                    raise Denied("CATALOG_INVALID_RESPONSE")
                yield from objects(data.get(field, []))
                token = data.get("nextPageToken")
                if token is None or token == "":
                    return
                if not isinstance(token, str) or len(token) > 4096 or token in seen:
                    raise Denied("CATALOG_PAGINATION_DENIED")
                seen.add(token)
            raise Denied("CATALOG_PAGINATION_DENIED")

        products, seen_products = [], set()
        for row in pages(BASE, "subscriptions"):
            if row.get("packageName") != PACKAGE:
                raise Denied("CATALOG_INVALID_RESPONSE")
            pid = valid_id(row.get("productId"))
            if pid in seen_products:
                raise Denied("CATALOG_INVALID_RESPONSE")
            seen_products.add(pid)
            plans, seen_plans = [], set()
            for plan in objects(row.get("basePlans", [])):
                bid = valid_id(plan.get("basePlanId"))
                if bid in seen_plans:
                    raise Denied("CATALOG_INVALID_RESPONSE")
                seen_plans.add(bid)
                types = [t for t in ("autoRenewingBasePlanType", "prepaidBasePlanType", "installmentsBasePlanType") if t in plan]
                duration = None
                if len(types) == 1 and isinstance(plan[types[0]], dict):
                    duration = plan[types[0]].get("billingPeriodDuration")
                if duration is not None and (not isinstance(duration, str) or not re.fullmatch(r"P[0-9]{1,4}[DWMY]", duration)):
                    raise Denied("CATALOG_INVALID_RESPONSE")
                offers, seen_offers = [], set()
                path = BASE + "/" + urllib.parse.quote(pid, safe="") + "/basePlans/" + urllib.parse.quote(bid, safe="") + "/offers"
                for offer in pages(path, "subscriptionOffers"):
                    if (offer.get("packageName"), offer.get("productId"), offer.get("basePlanId")) != (PACKAGE, pid, bid):
                        raise Denied("CATALOG_INVALID_RESPONSE")
                    oid = valid_id(offer.get("offerId"))
                    if oid in seen_offers:
                        raise Denied("CATALOG_INVALID_RESPONSE")
                    seen_offers.add(oid)
                    offers.append({"offer_id": oid, "state": state(offer)})
                plans.append({"base_plan_id": bid, "state": state(plan), "billing_period": duration,
                              "regions": [region(r) for r in objects(plan.get("regionalConfigs", []))], "offers": offers})
            products.append({"product_id": pid, "plans": plans})
        missing = sorted(expected - seen_products)
        active_priced = {p["product_id"] for p in products if any(
            plan["state"] == "ACTIVE" and any(
                r["new_subscribers"] and r["price"] is not None for r in plan["regions"]
            ) for plan in p["plans"]
        )}
        unavailable = sorted((expected & seen_products) - active_priced)
        readiness = ("PRODUCTS_NOT_CONFIGURED" if not expected else
                     "MISSING_CONFIGURED_PRODUCTS" if missing else
                     "NO_ACTIVE_PRICED_PLAN" if unavailable else
                     "CONFIGURED_PRODUCTS_HAVE_ACTIVE_PRICED_PLAN")
        result.update(status="CATALOG_READ" if products else "CATALOG_EMPTY", code="OK",
                      products=products, missing_configured_products=missing,
                      unavailable_configured_products=unavailable,
                      catalogue_readiness=readiness,
                      catalogue_ready=bool(expected) and not missing and not unavailable)
    except Denied as exc:
        result.update(code=exc.code, http_status=exc.status)
    except (ValueError, TypeError, UnicodeError, RecursionError):
        result.update(code="CATALOG_INVALID_RESPONSE")
    except Exception:
        result.update(code="CATALOG_UNAVAILABLE")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="Authorize only live GET catalogue requests")
    args = parser.parse_args()
    report = base_report()
    if not args.live:
        report["code"] = "LIVE_OPT_IN_REQUIRED"
    elif os.getenv("ORBA_PLAY_OAUTH_ENABLED") != "YES":
        report["code"] = "PUBLISHER_OAUTH_DISABLED"
    elif not os.getenv("ORBA_PLAY_PUBLISHER_SERVICE_ACCOUNT"):
        report["code"] = "PUBLISHER_SERVICE_ACCOUNT_NOT_CONFIGURED"
    else:
        try:
            from server.play_google_oauth import PlayPublisherOAuth
            token = PlayPublisherOAuth(service_account_email=os.environ["ORBA_PLAY_PUBLISHER_SERVICE_ACCOUNT"])()
            configured = os.getenv("ORBA_PLAY_PRODUCTS", "")
            report = probe(token, expected_products=configured.split(",") if configured else ())
        except Exception:
            report["code"] = "PUBLISHER_OAUTH_UNAVAILABLE"
    # Run on an authorized private operator terminal, never public CI logs.
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["status"] in {"CATALOG_READ", "CATALOG_EMPTY"} else 2


if __name__ == "__main__":
    raise SystemExit(main())
