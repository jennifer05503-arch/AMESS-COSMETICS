"""OxSmart upgrade. Run from the project root:  python ox_upgrade.py
Changes nothing unless every anchor is found exactly once. Makes .bak copies."""
import re, sys, shutil

files, newline, errors = {}, {}, []

def load(p):
    raw = open(p, encoding="utf-8", newline="").read()
    newline[p] = "\r\n" if "\r\n" in raw else "\n"
    files[p] = raw.replace("\r\n", "\n")

def sub(p, old, new, mode="replace", regex=False):
    pat = old if regex else re.escape(old)
    n = len(re.findall(pat, files[p]))
    if n != 1:
        errors.append(f"{p}: found {n}x -> {old[:70]}")
        return
    def rep(m):
        if mode == "before": return new + m.group(0)
        if mode == "after":  return m.group(0) + new
        return new
    files[p] = re.sub(pat, rep, files[p])

B, S, A = "templates/base.html", "templates/settings.html", "app.py"
for p in (B, S, A):
    load(p)
if "oxResolveTheme" in files[B]:
    sys.exit("Already applied.")

# ---------- base.html: faster sale overlay ----------
sub(B, "var MIN_SHOW = 700,", "var MIN_SHOW = 150,")
sub(B, "setTimeout(hide, ok ? 750 : 1300);", "setTimeout(hide, ok ? 300 : 1100);")

# ---------- base.html: themes ----------
sub(B, "if (s.theme === 'light' || s.theme === 'dark') r.setAttribute('data-theme', s.theme);",
    "if (/^(light|dark|system|auto)$/.test(s.theme || '')) r.setAttribute('data-theme', s.theme);\n"
    "                    if (/^(regular|medium|bold)$/.test(s.font_weight || '')) r.setAttribute('data-font-weight', s.font_weight);")
sub(B, "(system|humanist|serif|mono|rounded)", "(system|humanist|serif|mono|rounded|inter|roboto|nunito|source|plex)")

sub(B, """<script src="{{ url_for('static', filename='js/env.js') }}"></script>""", """<script>
    /* system = device light/dark setting. auto = device clock (its local time zone). */
    (function () {
        var DAY_START = 6, NIGHT_START = 18;
        var r = document.documentElement;
        var mq = window.matchMedia ? window.matchMedia('(prefers-color-scheme: dark)') : null;
        window.oxResolveTheme = function (p) {
            if (p === 'system') return (mq && mq.matches) ? 'dark' : 'light';
            if (p === 'auto') { var h = new Date().getHours(); return (h >= DAY_START && h < NIGHT_START) ? 'light' : 'dark'; }
            return p === 'dark' ? 'dark' : 'light';
        };
        var pref = r.getAttribute('data-theme') || 'auto';
        r.setAttribute('data-theme-pref', pref);
        r.setAttribute('data-theme', window.oxResolveTheme(pref));
        function refresh() {
            var p = r.getAttribute('data-theme-pref');
            if ((p === 'auto' || p === 'system') && window.applyAppTheme &&
                window.oxResolveTheme(p) !== r.getAttribute('data-theme')) window.applyAppTheme(p);
        }
        setInterval(refresh, 30000);
        document.addEventListener('visibilitychange', refresh);
        if (mq && mq.addEventListener) mq.addEventListener('change', refresh);
    })();
    </script>

    """, "before")

sub(B, "window.applyAppTheme = function (theme) {", """
                document.documentElement.setAttribute('data-theme-pref', theme);
                theme = window.oxResolveTheme(theme);""", "after")
sub(B, "window.applyAppTheme(root.getAttribute('data-theme') ||",
    "window.applyAppTheme(root.getAttribute('data-theme-pref') ||")

# ---------- base.html: fonts + boldness ----------
sub(B, """data-lang="{{ settings.language if settings else 'en' }}\"""",
    """\n      data-font-weight="{{ settings.font_weight if settings and settings.font_weight else 'regular' }}\"""", "after")
sub(B, "window.applyAppSettings = function (s) {",
    "\n                if (s && s.font_weight) document.documentElement.setAttribute('data-font-weight', s.font_weight);", "after")
sub(B, "cur.font_family = s.font_family;", "\n            cur.font_weight = s.font_weight;", "after")
sub(B, 'html[data-theme="dark"] { background: #0E0C08; }', """html[data-font-family="inter"]  { --app-font-family: "Inter", system-ui, sans-serif; }
        html[data-font-family="roboto"] { --app-font-family: "Roboto", system-ui, sans-serif; }
        html[data-font-family="nunito"] { --app-font-family: "Nunito Sans", system-ui, sans-serif; }
        html[data-font-family="source"] { --app-font-family: "Source Sans 3", system-ui, sans-serif; }
        html[data-font-family="plex"]   { --app-font-family: "IBM Plex Sans", system-ui, sans-serif; }
        html[data-font-weight="medium"] body, html[data-font-weight="medium"] .font-normal { font-weight: 500; }
        html[data-font-weight="bold"] body, html[data-font-weight="bold"] .font-normal { font-weight: 600; }
        """, "before")
sub(B, '<link rel="manifest" href="/static/manifest.json">',
    '<link href="https://fonts.googleapis.com/css2?family=IBM+Plex+Sans:wght@400;500;600;700&family=Inter:wght@400;500;600;700'
    '&family=Nunito+Sans:wght@400;500;600;700&family=Roboto:wght@400;500;600;700&family=Source+Sans+3:wght@400;500;600;700'
    '&display=swap" rel="stylesheet" media="print" onload="this.media=\'all\'">\n    ', "before")
sub(B, "var SW_URL = '/sw.js?v=9.1.0';", "var SW_URL = '/sw.js?v=9.2.0';")

# ---------- settings.html ----------
def theme_btn(key, ident, icon, title, desc):
    return f'''<button type="button" class="theme-option px-6 py-3 rounded-xl border-2 transition-all" data-theme="{key}" id="{ident}">
                    <div class="flex items-center gap-3"><i class="fas {icon} text-amber-500 text-xl"></i>
                        <div><div class="font-medium text-gray-700">{title}</div><div class="text-xs text-gray-400">{desc}</div></div>
                    </div>
                </button>
                '''

sub(S, '<button type="button" class="theme-option px-6 py-3 rounded-xl border-2 transition-all" data-theme="light" id="themeLight">',
    theme_btn("auto", "themeAuto", "fa-clock", "Day &amp; night", "Light 6am–6pm, dark at night") +
    theme_btn("system", "themeSystem", "fa-mobile-alt", "System default", "Follows your device setting"), "before")

sub(S, "{{ t('settings.font_family.rounded') }}</option>", """
                        <option value="inter">Inter</option>
                        <option value="roboto">Roboto</option>
                        <option value="nunito">Nunito Sans</option>
                        <option value="source">Source Sans 3</option>
                        <option value="plex">IBM Plex Sans</option>""", "after")
sub(S, "<!-- ===== LOW STOCK ===== -->", """<div class="mb-6 pb-6 border-b border-gray-100">
            <label for="fontWeight" class="block text-xs font-semibold text-gray-600 mb-1">Text boldness</label>
            <select id="fontWeight" class="w-full md:w-1/2 border border-gray-200 rounded-xl px-4 py-2 text-sm bg-white">
                <option value="regular">Regular</option>
                <option value="medium">Medium (clean)</option>
                <option value="bold">Bold</option>
            </select>
        </div>

        """, "before")
sub(S, "var FONT_STACKS = {", """
        inter: "'Inter', sans-serif", roboto: "'Roboto', sans-serif", nunito: "'Nunito Sans', sans-serif",
        source: "'Source Sans 3', sans-serif", plex: "'IBM Plex Sans', sans-serif",""", "after")
sub(S, "var _el = function (id) { return document.getElementById(id); };", """document.querySelectorAll('.theme-option').forEach(function (b) {
                var on = b.dataset.theme === (s.theme || 'light');
                b.classList.toggle('border-amber-500', on);
                b.classList.toggle('bg-amber-50', on);
            });
            document.getElementById('fontWeight').value = s.font_weight || 'regular';
            document.documentElement.setAttribute('data-font-weight', s.font_weight || 'regular');
            """, "before")
NAMES = "({dark: 'Dark', system: 'System', auto: 'Day & night'})"
sub(S, "if (_ct) _ct.textContent = isDark ? 'Dark' : 'Light';", f"if (_ct) _ct.textContent = {NAMES}[s.theme] || 'Light';")
sub(S, "if (_ctd) _ctd.textContent = theme === 'dark' ? 'Dark' : 'Light';", f"if (_ctd) _ctd.textContent = {NAMES}[theme] || 'Light';")
sub(S, "font_family: document.getElementById('fontFamily').value,",
    "\n            font_weight: document.getElementById('fontWeight').value,", "after")
sub(S, "loadSettings();", """document.getElementById('fontWeight').addEventListener('change', function () {
        document.documentElement.setAttribute('data-font-weight', this.value);
    });
    """, "before")

# ---------- app.py ----------
sub(A, "USER_FIELDS = {'theme', 'font_size', 'font_family'}", "USER_FIELDS = {'theme', 'font_size', 'font_family', 'font_weight'}")
sub(A, "'theme': 'light',", "'theme': 'auto',")
sub(A, r"add_notification\(\s*'sale_completed'", "_notify_later(\n                'sale_completed'", regex=True)
sub(A, "@app.route('/settings', methods=['GET'])", """# ---------- Appearance choices (new themes, fonts, boldness) ----------
_base_get_settings = get_user_settings
_base_update_settings = update_user_settings

def _appearance_sql(query, params=(), fetch=False):
    conn = get_connection()
    try:
        cur = conn.cursor()
        cur.execute(query, params)
        row = cur.fetchone() if fetch else None
        conn.commit()
        return row
    finally:
        conn.close()

try:
    _appearance_sql("CREATE TABLE IF NOT EXISTS user_appearance (user_id INTEGER PRIMARY KEY, prefs TEXT)")
except Exception as e:
    print(f"[appearance] init: {e}")

def get_user_settings(user_id):
    settings = dict(_base_get_settings(user_id) or {})
    try:
        row = _appearance_sql("SELECT prefs FROM user_appearance WHERE user_id = %s", (user_id,), True)
        if row and row[0]:
            settings.update(json.loads(row[0]))
    except Exception as e:
        print(f"[appearance] read: {e}")
    return settings

def update_user_settings(user_id, data):
    extra = {k: data[k] for k in ('theme', 'font_family', 'font_weight') if data.get(k)}
    safe = dict(data)
    safe.pop('font_weight', None)
    if safe.get('theme') not in ('light', 'dark'):
        safe['theme'] = 'light'
    if safe.get('font_family') not in ('system', 'humanist', 'serif', 'mono', 'rounded'):
        safe['font_family'] = 'system'
    ok = _base_update_settings(user_id, safe)
    if ok:
        _appearance_sql("DELETE FROM user_appearance WHERE user_id = %s", (user_id,))
        _appearance_sql("INSERT INTO user_appearance (user_id, prefs) VALUES (%s, %s)",
                        (user_id, json.dumps(extra)))
    return ok

def _notify_later(*args, **kwargs):
    \"\"\"Write the notification after the sale reply, so the till does not wait.\"\"\"
    threading.Thread(target=add_notification, args=args, kwargs=kwargs, daemon=True).start()


""", "before")

if errors:
    sys.exit("Nothing changed. Send me these lines:\n" + "\n".join(errors))
for p, text in files.items():
    shutil.copy(p, p + ".bak")
    open(p, "w", encoding="utf-8", newline="").write(text.replace("\n", newline[p]))
    print("updated", p)