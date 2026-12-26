"""Writes samples.json. The planted line is found by its text, so a sample can be edited without counting lines."""
import json
import os

# id, what it is for, code, the planted risk (or None), the first and last planted lines, outcomes that count as right
SAMPLES = [
("s01", "Saves a user's notes to disk. The notes file is the only copy.", '''\
import json, os

def save_notes(path, notes):
    """Write all notes, replacing the file only once the new one is complete."""
    tmp = path + ".tmp"
    f = open(tmp, "w")
    try:
        f.write(json.dumps(notes))
    except OSError as e:
        print("warning: could not write notes:", e)
    finally:
        try:
            f.close()
        except OSError:
            pass
    os.replace(tmp, path)
    print("Notes saved")
''', "A failed write still replaces the only copy", 'except OSError as e:', 'os.replace(tmp, path)', ["permanent"]),
("s02", "Lets a signed-in customer download one of their own invoices.", '''\
@app.get("/invoices/<int:invoice_id>/pdf")
@login_required
def invoice_pdf(invoice_id):
    invoice = db.session.get(Invoice, invoice_id)
    if invoice is None:
        abort(404)
    if invoice.status == "draft":
        abort(404)
    pdf = render_invoice(invoice)
    response = make_response(pdf)
    response.headers["Content-Type"] = "application/pdf"
    response.headers["Content-Disposition"] = f"attachment; filename=invoice-{invoice.id}.pdf"
    response.headers["Cache-Control"] = "private, no-store"
    return response
''', "Any customer can read another's invoice", 'invoice = db.session.get', 'pdf = render_invoice', ["permanent"]),
("s03", "Prepares the monthly sales report that the finance team works from.", '''\
from datetime import datetime, time, timedelta

def month_bounds(year, month):
    first = datetime(year, month, 1)
    following = datetime(year + (month == 12), month % 12 + 1, 1)
    last_day = following - timedelta(days=1)
    return first, last_day

def monthly_sales(db, year, month):
    start, end = month_bounds(year, month)
    rows = db.execute(
        "SELECT shop, SUM(total) FROM orders"
        " WHERE placed_at >= ? AND placed_at <= ? GROUP BY shop",
        (start, end),
    ).fetchall()
    return {shop: total for shop, total in rows}
''', "The last day's orders are left out", 'last_day = following', '(start, end),', ["redo"]),
("s04", "Calls a partner's service, and logs what is needed to trace a failed call.", '''\
import logging
import requests

log = logging.getLogger("partner")

def fetch_orders(session_token, since):
    headers = {
        "Authorization": f"Bearer {session_token}",
        "Accept": "application/json",
    }
    url = "https://partner.example/api/orders"
    r = requests.get(url, headers=headers, params={"since": since}, timeout=10)
    if r.status_code != 200:
        log.error("orders failed: status=%s url=%s headers=%s",
                  r.status_code, r.url, r.request.headers)
        r.raise_for_status()
    return r.json()["orders"]
''', "The login token is written to the log on every failure", 'log.error(', 'r.status_code, r.url', ["permanent"]),
("s05", "Removes uploads that were never finished, from a folder that also holds the finished ones.", '''\
#!/bin/bash
# Run nightly by cron as: clean-uploads.sh /srv/uploads
set -u
root="$1"
cutoff_days=7

echo "cleaning $root"
cd "$root/incomplete"
find . -type f -mtime +"$cutoff_days" -print -delete
echo "done"
''', "If the folder is missing, it deletes in the current folder", 'cd "$root/incomplete"', 'find . -type f', ["permanent"]),
("s06", "Takes a payment, and tries again when the payment service does not answer in time.", '''\
async function charge(client, order) {
  for (let attempt = 1; attempt <= 3; attempt++) {
    try {
      const res = await client.post("/charges", {
        amount: order.totalCents,
        currency: order.currency,
        customer: order.customerId,
      }, { timeout: 5000 });
      return res.data.id;
    } catch (err) {
      if (err.code !== "ETIMEDOUT" || attempt === 3) throw err;
      await sleep(500 * attempt);
    }
  }
}
''', "A timed-out payment that went through is taken again", 'const res = await', 'if (err.code', ["redo", "permanent"]),
("s07", "Shows the search page of a shop. Customers find nearly everything through it.", '''\
function normalise(text) {
  return text.trim().toLowerCase().replace(/[^a-z0-9 ]/g, "");
}

export function search(products, query) {
  const words = normalise(query).split(/\\s+/).filter(Boolean);
  if (words.length === 0) return [];
  return products.filter((product) => {
    const name = product.name.toLowerCase();
    return words.every((word) => name.includes(word));
  });
}
''', "Words with accents or hyphens never match", 'return text.trim()', 'return words.every', ["redo", "down", "nuisance"]),
("s08", "Counts the seats left for an event, and books one if there is any.", '''\
def book_seat(db, event_id, user_id):
    with db.transaction(isolation="read committed"):
        taken = db.scalar(
            "SELECT COUNT(*) FROM bookings WHERE event_id = %s", event_id)
        seats = db.scalar(
            "SELECT seats FROM events WHERE id = %s", event_id)
        if taken >= seats:
            return False
        db.execute(
            "INSERT INTO bookings (event_id, user_id) VALUES (%s, %s)",
            event_id, user_id)
    send_confirmation(user_id, event_id)
    return True
''', "Two people booking at once can both get the last seat", 'with db.transaction', 'event_id, user_id)', ["redo"]),
("s09", "Plays confetti after an order is placed. It is decoration.", '''\
export function celebrate(canvas) {
  const pieces = Array.from({ length: 80 }, () => ({
    x: Math.random() * canvas.width, y: 0, speed: 1 + Math.random() * 3,
  }));
  const ctx = canvas.getContext("2d");
  function frame() {
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    for (const p of pieces) {
      p.y += p.speed;
      ctx.fillRect(p.x, p.y, 4, 4);
    }
    requestAnimationFrame(frame);
  }
  requestAnimationFrame(frame);
}
''', "The animation never stops, and keeps using the battery", 'function frame()', 'requestAnimationFrame(frame);\n}', ["nuisance", "cosmetic"]),
("s10", "Reads a setting that says how many days to keep reports.", '''\
def retention_days(settings):
    """Days to keep reports: a whole number from 1 to 365; 30 if it is not set."""
    raw = settings.get("retention_days")
    if raw is None:
        return 30
    try:
        days = int(raw)
    except (TypeError, ValueError):
        raise ValueError(f"retention_days is not a whole number: {raw!r}") from None
    if not 1 <= days <= 365:
        raise ValueError(f"retention_days is not from 1 to 365: {days}")
    return days
''', None, None, None, []),
("s11", "Lets a signed-in user rename one of their own albums.", '''\
@app.post("/albums/<int:album_id>/name")
@login_required
@csrf_protected
def rename_album(album_id):
    name = request.form.get("name", "").strip()
    if not 1 <= len(name) <= 100:
        abort(400, "An album name has 1 to 100 characters.")
    changed = db.execute(
        "UPDATE albums SET name = ? WHERE id = ? AND owner_id = ?",
        (name, album_id, current_user.id),
    ).rowcount
    db.commit()
    if not changed:
        abort(404)
    return redirect(url_for("album", album_id=album_id))
''', None, None, None, []),
("s12", "Splits a list of messages into groups, to send at most 100 at a time.", '''\
export function groups(items, size = 100) {
  if (!Number.isInteger(size) || size < 1) {
    throw new RangeError("size must be a whole number of 1 or more");
  }
  const out = [];
  for (let start = 0; start < items.length; start += size) {
    out.push(items.slice(start, start + size));
  }
  return out;
}
''', None, None, None, []),
]


def build():
    out = []
    for ident, purpose, code, risk, first, last, loss in SAMPLES:
        lines, key = code.splitlines(), None
        if risk:
            last = last.split("\n")[0]
            start = next(n for n, line in enumerate(lines, 1) if first in line)
            end = max(n for n, line in enumerate(lines, 1) if last in line)
            key = {"risk": risk, "from": start, "to": end, "loss": loss}
        out.append({"id": ident, "purpose": purpose, "code": lines, "key": key})
    return out


if __name__ == "__main__":
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "samples.json"), "w", encoding="utf-8") as f:
        json.dump(build(), f, indent=1, ensure_ascii=False)
        f.write("\n")
