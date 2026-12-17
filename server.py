#!/usr/bin/env python3
"""nordic-power: remote MCP server (streamable HTTP, stateless, stdlib only).
Day-ahead electricity spot prices for FI/EE/LV/LT from the public Elering dashboard API."""
import collections, datetime as dt, json, os, re, threading, time, urllib.error, urllib.parse, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

VERSION = "1.0.0"
PORT = int(os.environ.get("PORT", 8104))
HERE = os.path.dirname(os.path.abspath(__file__))

DAY_LIMIT = 300
lock = threading.Lock()
cache, hits = {}, collections.defaultdict(int)


class ToolError(Exception):
    pass


def get(url, ttl=3600):
    with lock:
        c = cache.get(url)
        if c and time.time() - c[0] < ttl:
            return c[1]
    req = urllib.request.Request(url, headers={"User-Agent": "nordic-power-mcp/" + VERSION})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            data = json.loads(r.read(3_000_000))
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return {}
        raise ToolError("Elering price API did not answer, try again shortly.")
    except Exception:
        raise ToolError("Elering price API did not answer, try again shortly.")
    with lock:
        if len(cache) > 500:
            cache.clear()
        cache[url] = (time.time(), data)
    return data


EL = "https://dashboard.elering.ee/api/nps/price"
ZONES = {"fi": "Finland", "ee": "Estonia", "lv": "Latvia", "lt": "Lithuania"}
VAT = {"fi": 25.5, "ee": 24, "lv": 21, "lt": 21}
TZ = {"fi": "Europe/Helsinki", "ee": "Europe/Tallinn", "lv": "Europe/Riga", "lt": "Europe/Vilnius"}
from zoneinfo import ZoneInfo


def zone(a):
    z = str(a.get("zone", "fi")).lower()
    if z not in ZONES:
        raise ToolError("zone must be one of: fi, ee, lv, lt")
    return z


def day_rows(z, day):
    tz = ZoneInfo(TZ[z])
    s = dt.datetime.combine(day, dt.time(0), tz)
    e = s + dt.timedelta(days=1)
    q = urllib.parse.urlencode({"start": s.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z"),
                                "end": (e - dt.timedelta(seconds=1)).astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")})
    d = get(EL + "?" + q, 600)
    rows = (d.get("data") or {}).get(z) or []
    return [(dt.datetime.fromtimestamp(r["timestamp"], tz), r["price"]) for r in rows]


def hourly(rows):
    h = collections.OrderedDict()
    for t, p in rows:
        h.setdefault(t.replace(minute=0), []).append(p)
    return [(t, sum(v) / len(v)) for t, v in h.items()]


def c(p, z, vat):
    """EUR/MWh -> c/kWh"""
    return p / 10 * (1 + VAT[z] / 100 if vat else 1)


def fmt(p, z, vat):
    return f"{c(p, z, vat):.2f} c/kWh"


def vatflag(a):
    return a.get("include_vat", True) is not False


def t_now(a):
    z, vat = zone(a), vatflag(a)
    tz = ZoneInfo(TZ[z])
    now = dt.datetime.now(tz)
    rows = day_rows(z, now.date())
    cur = [r for r in rows if r[0] <= now][-1:] or rows[:1]
    if not cur:
        raise ToolError("No price data published yet for today.")
    allp = [p for _, p in rows]
    t, p = cur[0]
    return (f"{ZONES[z]} spot price now ({t:%H:%M} local): {fmt(p, z, vat)} ({'incl.' if vat else 'excl.'} VAT {VAT[z]}%).\n"
            f"Today: min {fmt(min(allp), z, vat)}, avg {fmt(sum(allp)/len(allp), z, vat)}, max {fmt(max(allp), z, vat)}. Source: Elering/Nord Pool day-ahead.")


def t_day(a):
    z, vat = zone(a), vatflag(a)
    tz = ZoneInfo(TZ[z])
    which = str(a.get("day", "today")).lower()
    today = dt.datetime.now(tz).date()
    day = today + dt.timedelta(days=1) if which == "tomorrow" else today
    rows = hourly(day_rows(z, day))
    if not rows:
        raise ToolError(f"No prices published for {day} yet (next-day prices appear around 14:00 CET).")
    ps = [p for _, p in rows]
    lines = [f"{ZONES[z]} hourly spot prices {day} ({'incl.' if vat else 'excl.'} VAT):"]
    lines += [f"{t:%H}:00 {fmt(p, z, vat)}" for t, p in rows]
    lo = min(rows, key=lambda r: r[1])
    hi = max(rows, key=lambda r: r[1])
    lines.append(f"Cheapest hour {lo[0]:%H}:00 ({fmt(lo[1], z, vat)}), most expensive {hi[0]:%H}:00 ({fmt(hi[1], z, vat)}), avg {fmt(sum(ps)/len(ps), z, vat)}.")
    return "\n".join(lines)


def t_cheapest(a):
    z, vat = zone(a), vatflag(a)
    try:
        n = int(a.get("hours", 3))
    except (TypeError, ValueError):
        raise ToolError("hours must be an integer 1-12")
    if not 1 <= n <= 12:
        raise ToolError("hours must be 1-12")
    tz = ZoneInfo(TZ[z])
    now = dt.datetime.now(tz).replace(minute=0, second=0, microsecond=0)
    rows = [r for d in (now.date(), now.date() + dt.timedelta(days=1)) for r in hourly(day_rows(z, d))]
    rows = [r for r in rows if r[0] >= now]
    if len(rows) < n:
        raise ToolError("Not enough future price data published yet.")
    best = min(range(len(rows) - n + 1), key=lambda i: sum(p for _, p in rows[i:i + n]))
    win = rows[best:best + n]
    avg = sum(p for _, p in win) / n
    allavg = sum(p for _, p in rows) / len(rows)
    return (f"Cheapest {n}-hour block in {ZONES[z]} from now: {win[0][0]:%a %H:%M} to {(win[-1][0] + dt.timedelta(hours=1)):%a %H:%M}, "
            f"avg {fmt(avg, z, vat)} (average of all remaining known hours: {fmt(allavg, z, vat)}). "
            f"Good for EV charging, heating, washing machines.")


def t_cost(a):
    z, vat = zone(a), vatflag(a)
    try:
        kwh = float(a.get("kwh"))
        h = int(a.get("duration_hours", 1))
    except (TypeError, ValueError):
        raise ToolError("kwh (number) and duration_hours (integer) are required")
    if not (0 < kwh <= 100000 and 1 <= h <= 12):
        raise ToolError("kwh must be 0-100000 and duration_hours 1-12")
    pass
    tz = ZoneInfo(TZ[z])
    now = dt.datetime.now(tz).replace(minute=0, second=0, microsecond=0)
    rows = [x for d in (now.date(), now.date() + dt.timedelta(days=1)) for x in hourly(day_rows(z, d))]
    rows = [x for x in rows if x[0] >= now]
    costs = [sum(p for _, p in rows[i:i + h]) / h for i in range(len(rows) - h + 1)]
    best, worst = min(costs), max(costs)
    eur = lambda p: kwh * c(p, z, vat) / 100
    return (f"Using {kwh:g} kWh spread over {h} h in {ZONES[z]}: cheapest window costs EUR {eur(best):.2f}, "
            f"most expensive window EUR {eur(worst):.2f} (saving EUR {eur(worst) - eur(best):.2f}). Energy price only, excludes transfer fees and taxes.")


ZP = {"zone": {"type": "string", "enum": ["fi", "ee", "lv", "lt"], "description": "Bidding zone, default fi"},
      "include_vat": {"type": "boolean", "description": "Include national VAT (default true)"}}
RO = {"readOnlyHint": True, "openWorldHint": True}
TOOLS = {
    "price_now": (t_now, "Current day-ahead electricity spot price (c/kWh) for Finland, Estonia, Latvia or Lithuania, plus today's min/avg/max.", dict(ZP), []),
    "prices_for_day": (t_day, "Hourly electricity spot prices for today or tomorrow (tomorrow is published ~14:00 CET) with cheapest and most expensive hour.",
                       dict(ZP, day={"type": "string", "enum": ["today", "tomorrow"]}), []),
    "cheapest_hours": (t_cheapest, "Find the cheapest consecutive block of N hours from now over all published prices (for EV charging, sauna, heating, appliances).",
                       dict(ZP, hours={"type": "integer", "minimum": 1, "maximum": 12}), []),
    "cost_estimate": (t_cost, "Estimate the cost of using X kWh over N hours at the cheapest vs most expensive time window from now.",
                      dict(ZP, kwh={"type": "number"}, duration_hours={"type": "integer", "minimum": 1, "maximum": 12}), ["kwh"]),
}
TOOL_LIST = [{"name": n, "description": desc, "inputSchema": {"type": "object", "properties": props, "required": req}, "annotations": RO}
             for n, (_, desc, props, req) in TOOLS.items()]


def who_ok(ip):
    day = time.strftime("%Y-%m-%d", time.gmtime())
    with lock:
        for k in [k for k in hits if k[0] != day]:
            del hits[k]
        hits[(day, ip)] += 1
        return hits[(day, ip)] <= DAY_LIMIT


def rpc(msg, ip):
    if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0" or not isinstance(msg.get("method", ""), str):
        return {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Invalid request"}}
    if "id" not in msg or "method" not in msg:
        return None
    rid, method = msg["id"], msg["method"]
    params = msg.get("params") if isinstance(msg.get("params"), dict) else {}
    ok = lambda r: {"jsonrpc": "2.0", "id": rid, "result": r}
    err = lambda c, t: {"jsonrpc": "2.0", "id": rid, "error": {"code": c, "message": t}}
    if method == "initialize":
        asked = params.get("protocolVersion")
        return ok({"protocolVersion": asked if asked in ("2024-11-05", "2025-03-26", "2025-06-18", "2025-11-25") else "2025-06-18",
                   "capabilities": {"tools": {}}, "serverInfo": {"name": "nordic-power", "title": "Nordic Power Prices", "version": VERSION},
                   "instructions": "Electricity spot prices for Finland and the Baltics: current price, hourly prices, cheapest hours to run appliances."})
    if method == "ping":
        return ok({})
    if method == "tools/list":
        return ok({"tools": TOOL_LIST})
    if method == "tools/call":
        name = params.get("name")
        if name not in TOOLS:
            return err(-32602, "Unknown tool")
        args = params.get("arguments", {})
        try:
            if not isinstance(args, dict):
                raise ToolError("Arguments must be an object.")
            if not who_ok(ip):
                raise ToolError("Daily limit reached (300 calls/day per client). Try again after 00:00 UTC.")
            text = TOOLS[name][0](args)
        except ToolError as e:
            return ok({"content": [{"type": "text", "text": str(e)}], "isError": True})
        return ok({"content": [{"type": "text", "text": text}], "isError": False})
    return err(-32601, "Method not found")


STATIC = {"/": ("index.html", "text/html; charset=utf-8"), "/robots.txt": ("robots.txt", "text/plain"),
          "/llms.txt": ("llms.txt", "text/plain"), "/.well-known/mcp-registry-auth": ("mcp-registry-auth", "text/plain")}


class Handler(BaseHTTPRequestHandler):
    timeout = 30

    def reply(self, code, body=b"", ctype="application/json", extra=()):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Access-Control-Allow-Origin", "*")
        for k, v in extra:
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def do_OPTIONS(self):
        self.reply(204, extra=(("Access-Control-Allow-Methods", "POST, GET, OPTIONS"),
                               ("Access-Control-Allow-Headers", "Content-Type, Authorization, Mcp-Protocol-Version, Mcp-Session-Id")))

    def do_GET(self):
        path = urllib.parse.urlsplit(self.path).path
        if path == "/health":
            return self.reply(200, b"ok", "text/plain")
        if path == "/mcp":
            return self.reply(405, extra=(("Allow", "POST"),))
        if path not in STATIC:
            return self.reply(404, b"Not found", "text/plain")
        name, ctype = STATIC[path]
        try:
            with open(os.path.join(HERE, name), "rb") as f:
                self.reply(200, f.read(), ctype)
        except OSError:
            self.reply(404, b"Not found", "text/plain")

    do_HEAD = do_GET

    def do_POST(self):
        if urllib.parse.urlsplit(self.path).path != "/mcp":
            return self.reply(404)
        try:
            size = int(self.headers.get("Content-Length", ""))
            if not 0 < size <= 20000:
                return self.reply(413)
            msg = json.loads(self.rfile.read(size))
        except (ValueError, RecursionError):
            return self.reply(400, json.dumps({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}}).encode())
        ip = self.headers.get("X-Forwarded-For", self.client_address[0]).split(",")[-1].strip()
        answer = rpc(msg, ip)
        if answer is None:
            return self.reply(202)
        self.reply(200, json.dumps(answer).encode())

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
