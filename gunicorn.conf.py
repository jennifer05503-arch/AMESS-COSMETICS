# gunicorn.conf.py
import os

# --- Timeouts (critical for large imports) ---
timeout = 600              # 10 minutes – enough for 5000+ rows
graceful_timeout = 60
keepalive = 5

# --- Workers ---
# ONE worker + many threads: the app keeps API tokens and cancel flags in
# memory, so every request must be handled by the same process.
worker_class = 'gthread'
workers = 1
threads = 8

# --- Request limits ---
# max_requests is intentionally NOT set: with a single worker, a periodic
# restart would wipe the in-memory tokens and drop requests in flight.

# --- Logging ---
accesslog = '-'
errorlog = '-'
loglevel = 'info'

# --- Bind ---
bind = f"0.0.0.0:{os.environ.get('PORT', 10000)}"