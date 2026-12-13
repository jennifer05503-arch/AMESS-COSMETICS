"""OxSmart upgrade, part 2. Run from the project root:  python ox_upgrade_2.py
Changes nothing unless every anchor is found exactly once. Makes .bak2 copies."""
import re, sys, shutil

SW, SS, RS, A = "static/sw.js", "services/sales_service.py", "services/receipt_service.py", "app.py"
files, newline, errors = {}, {}, []
for p in (SW, SS, RS, A):
    raw = open(p, encoding="utf-8", newline="").read()
    newline[p] = "\r\n" if "\r\n" in raw else "\n"
    files[p] = raw.replace("\r\n", "\n")
if "FONT_CACHE" in files[SW]:
    sys.exit("Already applied.")

def sub(p, old, new, mode="replace", regex=False):
    pat = old if regex else re.escape(old)
    found = list(re.finditer(pat, files[p], flags=re.DOTALL))
    if len(found) != 1:
        errors.append(f"{p}: found {len(found)}x -> {old[:70]}")
        return
    start, end = found[0].span()
    if mode == "before": end = start
    if mode == "after":  start = end
    files[p] = files[p][:start] + new + files[p][end:]

# ---------- service worker: new version + offline fonts ----------
sub(SW, "const CACHE_NAME = 'oxsmart-v9.1.0';",
    "const CACHE_NAME = 'oxsmart-v9.2.0';\nconst FONT_CACHE = 'oxsmart-fonts-v1';")
sub(SW, "names.filter(n => n !== CACHE_NAME)", "names.filter(n => n !== CACHE_NAME && n !== FONT_CACHE)")
sub(SW, "// Only handle same-origin GETs", """// Google Fonts: keep a copy so the chosen font still works offline
  if (req.method === 'GET' && /^fonts\\.(googleapis|gstatic)\\.com$/.test(url.hostname)) {
    event.respondWith(
      caches.open(FONT_CACHE).then(async cache => {
        const hit = await cache.match(req);
        if (hit) return hit;
        const res = await fetch(req);
        if (res.ok || res.type === 'opaque') cache.put(req, res.clone()).catch(() => {});
        return res;
      })
    );
    return;
  }

  """, "before")

# ---------- sales service: one query instead of one per batch ----------
sub(SS, r"        result = \{\}\n        for batch_id in batch_ids:.*?return result\n", '''        ids = list(dict.fromkeys(batch_ids))
        marks = ",".join(["%s"] * len(ids))
        cursor.execute(f"""
            SELECT pb.id, pb.product_id, pb.remaining_quantity, pb.cost_price,
                   pb.selling_price, pb.is_faulty, pb.claimed_quantity,
                   COALESCE((SELECT SUM(quantity) FROM claims
                             WHERE batch_id = pb.id AND status = 'active'), 0)
            FROM purchase_batches pb
            WHERE pb.id IN ({marks})
        """, ids)
        return {
            r[0]: {
                "batch_id": r[0],
                "product_id": r[1],
                "remaining_quantity": int(r[2] or 0),
                "cost_price": float(r[3] or 0),
                "selling_price": float(r[4] or 0),
                "is_faulty": r[5] or False,
                "claimed_quantity": r[6] or 0,
                "active_claims": r[7],
            }
            for r in cursor.fetchall()
        }
''', regex=True)

sub(SS, r"def update_product_stock\(cursor, product_id\):\n.*?\(int\(new_stock\), product_id\)\)\n",
    '''def update_product_stock(cursor, product_id):
    cursor.execute("""
        UPDATE products SET stock = (
            SELECT COALESCE(SUM(remaining_quantity), 0)
            FROM purchase_batches WHERE product_id = %s
        ) WHERE id = %s
    """, (product_id, product_id))
''', regex=True)

# ---------- receipt: write the PDF after replying ----------
sub(RS, "import os\n", "import os\nimport threading\n")
sub(RS, "c.save()", "threading.Thread(target=c.save).start()")

# ---------- app.py: fetch receipt batches once ----------
sub(A, "for idx, item in enumerate(cart_items):", """from services.sales_service import get_batches_by_ids
        _receipt_batches = get_batches_by_ids([sb['batch_id'] for sb in selected_batches])

        """, "before")
sub(A, "batch_info = get_batch_by_id(sb['batch_id'])", "batch_info = _receipt_batches.get(int(sb['batch_id']))")

if errors:
    sys.exit("Nothing changed. Send me these lines:\n" + "\n".join(errors))
for p, text in files.items():
    compile(text, p, "exec") if p.endswith(".py") else None
for p, text in files.items():
    shutil.copy(p, p + ".bak2")
    open(p, "w", encoding="utf-8", newline="").write(text.replace("\n", newline[p]))
    print("updated", p)