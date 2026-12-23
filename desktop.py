"""YRadar desktop search and live inventory monitor."""
import json
import os
from contextlib import closing
from datetime import datetime, timedelta, timezone
from time import monotonic
from pathlib import Path
import queue
import sqlite3
import subprocess
import sys
import threading
import webbrowser
from urllib.parse import urlsplit

from deal_analyzer import annotate
from buyer_search import BuyerSearch, NEW_INVENTORY

ROOT = Path(__file__).resolve().parent
LOCAL = ROOT / '.yradar-local'
PROFILE = LOCAL / 'search.json'


def worker():
    from config import BUYER_SEARCH, STATE_DIR
    from monitor import run_loop
    if not BUYER_SEARCH:
        raise SystemExit('Open the desktop app to start a search.')
    Path(STATE_DIR).mkdir(parents=True, exist_ok=True)
    stopped = threading.Event()

    def listen():
        sys.stdin.readline()  # A stop request or a closed desktop window.
        stopped.set()

    threading.Thread(target=listen, daemon=True).start()
    run_loop(stopped)


def history_summary(search, now):
    """Summarize this desktop search only, without retaining a reader during scans."""
    path = LOCAL / search.state_key() / 'vehicles.db'
    if not path.is_file():
        return ('No local history for these criteria. Start live monitoring to collect observations. '
                'Sample previews do not create history.')
    scope = 'new' if search.watches_new else 'used'
    start = (now - timedelta(days=30)).isoformat(timespec='microseconds')
    end = now.isoformat(timespec='microseconds')
    lines = [f"{search.inventory} · ${search.budget:,} budget · Last 30 days",
             f"Updated {now:%Y-%m-%d %H:%M} UTC"]
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True,timeout=0.15)) as db:
        deadline = monotonic() + 1.0
        db.set_progress_handler(lambda: int(monotonic()>deadline),2000)
        db.execute('BEGIN')
        for code, name in [('my','Model Y'),('m3','Model 3')]:
            if search.model not in ('Both models',name):
                continue
            scans, complete, limited, failed, last = db.execute("""
                SELECT count(*),
                  count(CASE WHEN status='success' AND coverage IN ('complete','confirmed empty') THEN 1 END),
                  count(CASE WHEN status='success' AND coverage LIKE 'budget-limited%' THEN 1 END),
                  count(CASE WHEN status!='success' THEN 1 END),
                  max(CASE WHEN status='success' THEN finished_utc END)
                FROM scan_runs WHERE scope=? AND model=? AND finished_utc BETWEEN ? AND ?
            """,(scope,code,start,end)).fetchone()
            lines.extend(['',name])
            if not scans:
                lines.append('No finished scans in this window.')
                continue
            lines.append(f'{complete:,} of {scans:,} scans complete · {failed:,} failed or interrupted')
            lines.append(f'{limited:,} budget-limited ({limited/scans:.1%}) · '
                         f'{scans-complete-limited-failed:,} other incomplete')
            if last:
                lines.append(f'Last successful fetch including partial results · {last[:16].replace("T"," ")} UTC')
            vehicles, days, rows, missing = db.execute("""
                SELECT count(DISTINCT o.listing_key), count(DISTINCT substr(o.observed_utc,1,10)),
                       count(*),count(*)-count(v.transport_cents)
                FROM observations o JOIN listing_versions v ON o.version_id=v.version_id
                JOIN scan_runs s ON s.run_id=o.run_id AND s.model=? AND s.scope=?
                WHERE o.listing_key GLOB ? AND o.observed_utc BETWEEN ? AND ?
                  AND s.finished_utc BETWEEN ? AND ? AND s.status='success'
                  AND s.coverage='complete' AND v.active=1 AND v.sticker_cents>0
            """,(code,scope,f'{scope}:{code}:*',start,end,start,end)).fetchone()
            unit = 'listing' if search.watches_new else 'vehicle'
            if vehicles != 1:
                unit += 's'
            dates = 'date' if days == 1 else 'dates'
            lines.append(f'Complete scans · {vehicles:,} distinct {unit} over {days} UTC {dates}')
            if rows and not search.watches_new:
                lines.append(f'Transport unknown on {missing:,} of {rows:,} observations ({missing/rows:.1%})')
            if limited:
                lines.append('The budget cap can hide higher prices and bias comparisons.')
    lines.extend(['','Includes vehicles seen before buyer filters. A complete empty scan adds no vehicles.',
                  'Older observations may include vehicles that have since left inventory.'])
    return '\n'.join(lines)


def freshness(search, now):
    path = LOCAL / search.state_key() / 'vehicles.db'
    models = {'Both models': ['my', 'm3'], 'Model Y': ['my'], 'Model 3': ['m3']}[search.model]
    scope = 'new' if search.watches_new else 'used'
    if not path.is_file():
        return 'Waiting for scan history'
    try:
        with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True, timeout=0.05)) as db:
            rows = db.execute("""SELECT model,
                MAX(CASE WHEN coverage IN ('complete','confirmed empty') THEN finished_utc END),
                MAX(CASE WHEN coverage LIKE 'budget-limited%' THEN finished_utc END) FROM scan_runs
                WHERE scope=? AND status='success'
                GROUP BY model""", (scope,))
            stamps = {code:(complete, limited) for code,complete,limited in rows}
        labels = []
        for code in models:
            name = 'Model Y' if code == 'my' else 'Model 3'
            complete, limited = stamps.get(code, (None, None))
            if limited and (not complete or limited > complete):
                name += ' (budget limited)'
            if not complete:
                labels.append(f'{name} awaiting complete scan')
                continue
            age = (now - datetime.fromisoformat(complete)).total_seconds()
            if age < 0:
                labels.append(f'{name} check clock')
                continue
            stale = 'STALE ' if age > 120 * search.interval else ''
            labels.append(f'{name} {stale}{int(age // 60)}m ago')
        return 'Last complete scan · ' + ' · '.join(labels)
    except (sqlite3.Error, ValueError, TypeError):
        return 'Scan history unavailable'


def read_listings(search):
    db = LOCAL / search.state_key() / 'vehicles.db'
    if not db.is_file():
        return []
    conn = sqlite3.connect(db.as_uri() + '?mode=ro', uri=True, timeout=0.25)
    try:
        conn.row_factory = sqlite3.Row
        rows = [dict(row) for row in conn.execute(
            'SELECT * FROM vehicles WHERE is_active = 1 ORDER BY price')]
    finally:
        conn.close()
    if rows and not search.watches_new:
        annotate(rows, db)
    return rows


def app():
    import tkinter as tk
    from tkinter import ttk, messagebox
    from config import TELEGRAM_TOKEN, TELEGRAM_CHAT_ID
    from demo import DEMO_VEHICLES

    window = tk.Tk()
    window.title('YRadar | Inventory watch')
    window.geometry('1100x760')
    window.minsize(940, 720)
    style = ttk.Style(window)
    style.theme_use('clam')
    style.configure('.', font=('Segoe UI', 10), background='#f3f6fa', foreground='#20334b')
    style.configure('TNotebook', background='#f3f6fa', borderwidth=0)
    style.configure('TNotebook.Tab', padding=(12, 6))
    style.map('TNotebook.Tab', background=[('selected', '#ffffff')], foreground=[('selected', '#165e57')])
    style.configure('TButton', padding=(8, 5))
    style.configure('Treeview.Heading', background='#e8eef5', foreground='#283e59')
    style.map('Treeview', background=[('selected', '#d7ebe8')], foreground=[('selected', '#103c38')])
    style.configure('Treeview', rowheight=32, background='white', fieldbackground='white')
    style.configure('Treeview.Heading', font=('Segoe UI', 10, 'bold'))
    style.configure('Accent.TButton', foreground='white', background='#17665e', padding=(10, 8))
    style.map('Accent.TButton', background=[('active', '#0f514b'), ('disabled', '#617a78')])
    style.configure('Section.TLabel', font=('Segoe UI', 13, 'bold'))
    hdr = tk.Frame(window, bg='#122441', padx=20, pady=13)
    hdr.pack(fill='x')
    tk.Label(hdr, text='YRadar', bg='#122441', fg='#6be5cd',
             font=('Segoe UI', 23, 'bold')).pack(side='left')
    tk.Label(hdr, text='Official Tesla inventory   /   Model Y + Model 3',
             bg='#122441', fg='white', padx=15).pack(side='left')
    phase = tk.StringVar(value='Offline preview')
    tk.Label(hdr, textvariable=phase, bg='#122441', fg='#bfece6').pack(side='right')

    body = ttk.Frame(window, padding=12)
    body.pack(fill='both', expand=True)
    body.columnconfigure(1, weight=1)
    body.rowconfigure(0, weight=1)
    left = ttk.Frame(body, padding=(0, 0, 12, 0))
    left.grid(row=0, column=0, sticky='nsew')
    ttk.Label(left, text='Your search', style='Section.TLabel').pack(anchor='w', pady=(0, 8))
    tabs = ttk.Notebook(left)
    tabs.pack(fill='x')
    filters, setup = (ttk.Frame(tabs, padding=10) for _ in range(2))
    tabs.add(filters, text='Criteria')
    tabs.add(setup, text='Location & alerts')

    try:
        saved = BuyerSearch(**json.loads(PROFILE.read_text(encoding='utf-8')))
    except (OSError, TypeError, ValueError):
        saved = BuyerSearch()
    form = {}
    def field(frame, key, label, choices=None, width=22):
        ttk.Label(frame, text=label).pack(anchor='w', pady=(4, 0))
        v = tk.StringVar(value=str(getattr(saved, key)))
        form[key] = v
        widget = (ttk.Combobox(frame, textvariable=v, values=choices, state='readonly', width=width)
                  if choices else ttk.Entry(frame, textvariable=v, width=width))
        widget.pack(fill='x', pady=(0, 2))

    def toggle(frame, key, label):
        form[key] = tk.BooleanVar(value=getattr(saved, key))
        ttk.Checkbutton(frame, text=label, variable=form[key]).pack(anchor='w')

    field(filters, 'inventory', 'Inventory', ('Used', NEW_INVENTORY), width=27)
    field(filters, 'model', 'Model', ('Both models', 'Model Y', 'Model 3'))
    field(filters, 'budget', 'Maximum price (USD)')
    field(filters, 'mileage', 'Maximum mileage (mi)')
    field(filters, 'year', 'Earliest model year')
    field(filters, 'interior', 'Interior', ('Any', 'Black', 'White'))
    toggle(filters, 'awd', 'Require all-wheel drive')
    toggle(filters, 'clean', 'Require reported clean history')
    toggle(filters, 'include_fee', 'Count transport toward budget')
    toggle(filters, 'allow_unknown', 'Include unquoted transport in total mode')
    for pair in [(('zip_code', 'Search ZIP'), ('region', 'US state')),
                 (('lat', 'Latitude (optional)'), ('lng', 'Longitude (optional)'))]:
        pair_row = ttk.Frame(setup)
        pair_row.pack(fill='x')
        for key, label in pair:
            cell = ttk.Frame(pair_row, padding=(0, 0, 4, 0))
            cell.pack(side='left', fill='x', expand=True)
            field(cell, key, label, width=12)
    field(setup, 'interval', 'Scan interval (minutes)')
    delivery = tk.StringVar(value='Telegram + window' if TELEGRAM_TOKEN and TELEGRAM_CHAT_ID else 'Window only')
    ttk.Label(setup, text='Live alerts').pack(anchor='w', pady=(8, 0))
    ttk.Combobox(setup, textvariable=delivery, state='readonly',
                 values=('Window only', 'Telegram + window')).pack(fill='x')
    token, chat = tk.StringVar(value=TELEGRAM_TOKEN), tk.StringVar(value=TELEGRAM_CHAT_ID)
    for label, var in [('Bot token', token), ('Chat ID', chat)]:
        ttk.Label(setup, text=label).pack(anchor='w')
        ttk.Entry(setup, textvariable=var, show='*').pack(fill='x')

    right = ttk.Frame(body)
    right.grid(row=0, column=1, sticky='nsew')
    output_tabs = ttk.Notebook(right)
    output_tabs.pack(fill='both', expand=True)
    listings, activity = ttk.Frame(output_tabs, padding=10), ttk.Frame(output_tabs, padding=8)
    output_tabs.add(listings, text='Matches')
    output_tabs.add(activity, text='Live activity')
    summary = tk.StringVar()
    ttk.Label(listings, textvariable=summary, style='Section.TLabel').pack(anchor='w', pady=(2, 8))
    columns = ('Vehicle', 'Sticker', 'Transport', 'Mileage', 'HW4')
    table_frame = ttk.Frame(listings)
    table_frame.pack(fill='both', expand=True)
    table = ttk.Treeview(table_frame, columns=columns, show='headings', height=7, selectmode='browse')
    for key, width in zip(columns, (166, 88, 109, 90, 85)):
        table.heading(key, text=key)
        table.column(key, width=width, minwidth=66, stretch=True)
    scrollbar = ttk.Scrollbar(table_frame, command=table.yview)
    table.configure(yscrollcommand=scrollbar.set)
    scrollbar.pack(side='right', fill='y')
    table.pack(fill='both', expand=True)
    details = tk.StringVar()
    ttk.Label(listings, text='Listing details', style='Section.TLabel').pack(anchor='w', pady=(12, 4))
    info = ttk.Label(listings, textvariable=details, justify='left', wraplength=595)
    info.pack(fill='x', anchor='w')
    info.bind('<Configure>', lambda event: info.configure(wraplength=max(160, event.width - 6)))
    log = tk.Text(activity, wrap='word', bg='#14243b', fg='#e2ecfa', state='disabled', width=1)
    log.pack(fill='both', expand=True)
    status = tk.StringVar(value='Preview uses fictional listings. Start monitoring for live alerts.')
    ttk.Label(window, textvariable=status, padding=(14, 5), anchor='w').pack(side='bottom', fill='x', before=body)
    events = queue.Queue()
    proc = None
    active = saved
    preview = True
    prep_process = None
    coverage = tk.StringVar()
    ttk.Label(listings, textvariable=coverage, foreground='#364b62', wraplength=560).pack(anchor='w', before=table_frame)
    latest = tk.StringVar()
    ttk.Label(listings, textvariable=latest, foreground='#17665e').pack(anchor='w')
    closing = False
    rows = {}

    def criteria():
        kw = {key: value.get() for key, value in form.items()}
        for key in ('budget', 'mileage', 'year', 'interval'):
            try:
                kw[key] = int(kw[key])
            except ValueError:
                raise ValueError(f'Enter a whole number for {key}.') from None
        kw['region'] = kw['region'].strip().upper()
        return BuyerSearch(**kw)

    health = ttk.Frame(output_tabs, padding=12)
    output_tabs.add(health, text='Search history')
    ttk.Label(health, text='Local scan coverage', style='Section.TLabel').pack(anchor='w')
    ttk.Label(health, text='Refresh to check the criteria on the left. This does not start a scan.').pack(anchor='w')
    history_text = tk.Text(health, wrap='word', state='disabled', width=1, height=1,
                           padx=10, pady=10, relief='flat', background='white', foreground='#20334b')
    reports = queue.Queue()

    def show_history(message):
        history_text.configure(state='normal')
        history_text.delete('1.0', 'end')
        history_text.insert('end', message)
        history_text.configure(state='disabled')

    def load_history():
        try:
            search = criteria()
        except ValueError as error:
            show_history(str(error))
            return
        history_btn.configure(state='disabled')
        show_history('Reading local scan history...')

        def read():
            try:
                result = history_summary(search, datetime.now(timezone.utc))
            except (sqlite3.Error, OSError):
                result = 'History unavailable or busy. Try again after the next scan.'
            reports.put((search, result))

        def collect_report():
            try:
                previous, message = reports.get_nowait()
            except queue.Empty:
                window.after(100, collect_report)
                return
            history_btn.configure(state='normal')
            try:
                current = criteria()
            except ValueError:
                current = None
            show_history(message if current==previous else 'Criteria changed. Refresh to check this search.')

        threading.Thread(target=read,daemon=True).start()
        window.after(100, collect_report)

    history_btn = ttk.Button(health, text='Refresh history', command=load_history)
    history_btn.pack(anchor='w',pady=10)
    history_text.pack(fill='both',expand=True)
    show_history('Select Refresh history to read the current search database.')

    def reset_history(*_):
        show_history('Criteria changed. Refresh to check this search.')

    for variable in form.values():
        variable.trace_add('write',reset_history)

    def selected(event=None):
        ids = table.selection()
        if not ids or ids[0] not in rows:
            details.set('Select a matching listing for configuration evidence.')
            link.configure(state='disabled')
            return
        v = rows[ids[0]]
        fee = v.get('transport_fee')
        total = 'pending quote' if fee is None else f"${v['price'] + fee:,.0f}"
        dist = v.get('distance_miles')
        if dist is None:
            dist = v.get('distance')
        miles = f'{dist:.0f} mi straight-line' if dist is not None else 'distance unknown'
        if active.watches_new:
            year = v.get('year') or 'Year unknown'
            details.set(
                f"{year} {v['model']}  |  {v.get('trim') or 'Trim unknown'}\n"
                f"{v.get('inventory_kind')}  |  {v.get('dealer_address') or 'Location unknown'}\n"
                "Listed cash price excludes fees not shown in the inventory response."
            )
            link.configure(state='disabled' if preview else 'normal')
            return
        details.set('\n'.join([
            f"{v['year']} {v['model']}  ·  {v.get('trim') or 'Trim unknown'}",
            *([v['comparison']] if v.get('comparison') else []),
            f"Sticker + transport: {total}  ·  {v.get('transport_fee_source') or 'unknown source'}",
            f"{v.get('dealer_address') or 'Location unknown'}  ·  {miles}",
            f"Interior: {v.get('color_int') or 'unknown'}  ·  Wheels: {v.get('wheel_inches') or '?'} in  ·  Seats: {v.get('seat_count') or '?'}",
            f"HW4: {v.get('hw4_status') or 'unknown'}  ({v.get('hw4_source') or 'unknown source'})  ·  {v.get('hw4_reason') or 'No supporting evidence'}",
            f"Matrix lights: {v.get('matrix_status') or 'unknown'}  ({v.get('matrix_source') or 'unknown source'})  ·  {v.get('matrix_reason') or 'No supporting evidence'}",
        ]))
        link.configure(state='disabled' if preview else 'normal')

    def open_listing():
        v = rows.get(next(iter(table.selection()), ''), {})
        url = v.get('url', '')
        dest = urlsplit(url)
        if not preview and dest.scheme == 'https' and dest.hostname == 'www.tesla.com':
            webbrowser.open(url)

    link = ttk.Button(listings, text='Open Tesla listing', command=open_listing)
    link.pack(anchor='w', pady=7)
    table.bind('<<TreeviewSelect>>', selected)

    scan_age = tk.StringVar()
    ttk.Label(listings, textvariable=scan_age, foreground='#364b62', wraplength=560).pack(
        anchor='w', before=table_frame)

    def update_age():
        scan_age.set('' if preview else freshness(active, datetime.now(timezone.utc)))

    def age_timer():
        update_age()
        window.after(30000, age_timer)

    def refresh():
        nonlocal rows
        update_age()
        try:
            if preview:
                source = DEMO_VEHICLES
                if active.watches_new:
                    from demo import DEMO_NEW_VEHICLES
                    source = DEMO_NEW_VEHICLES
            else:
                source = read_listings(active)
        except sqlite3.OperationalError as error:
            status.set(f'Waiting for inventory database: {error}')
            return
        table.heading('Sticker', text='Cash price' if active.watches_new else 'Sticker')
        table.heading('Transport', text='Listing type' if active.watches_new else 'Transport')
        previous = table.selection()
        rows = {v['vin']: v for v in source if active.match(v)}
        table.delete(*table.get_children())
        for key, v in sorted(rows.items(), key=lambda item: item[1]['price'] + (
                (item[1]['transport_fee'] if item[1].get('transport_fee') is not None else float('inf'))
                if active.include_fee else 0)):
            fee = v.get('transport_fee')
            fee_text = 'Unknown' if fee is None else f'${fee:,.0f}'
            if fee is not None and v.get('transport_fee_status') == 'estimated':
                fee_text = '~' + fee_text
            year = v.get('year') or '?'
            mileage = f"{v['mileage']:,}" if v.get('mileage') is not None else 'Unknown'
            listing_type = v.get('inventory_kind') if active.watches_new else fee_text
            table.insert('', 'end', iid=key, values=(f"{year} {v['model']}",
                         f"${v['price']:,.0f}", listing_type, mileage, v.get('hw4_status') or 'unknown'))
        summary.set(f"{'Sample' if preview else 'Last observed'} matches   ·   {len(rows)}")
        if rows:
            table.selection_set(previous[0] if previous and previous[0] in rows else table.get_children()[0])
        selected()

    def demo():
        nonlocal active, preview
        try:
            active = criteria()
        except ValueError as error:
            return messagebox.showerror('Search settings', str(error))
        preview = True
        coverage.set('')
        phase.set('Offline preview')
        status.set('Fictional inventory. Change your criteria and preview again.')
        output_tabs.select(listings)
        refresh()

    def start():
        nonlocal proc, active, preview
        if proc is not None or prep_process is not None:
            return
        try:
            search = criteria()
            use_telegram = delivery.get() == 'Telegram + window'
            if use_telegram and not (token.get().strip() and chat.get().strip()):
                raise ValueError('Enter your Telegram bot token and chat ID under Location & alerts.')
            LOCAL.mkdir(exist_ok=True)
            import tempfile
            with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=LOCAL, delete=False) as f:
                f.write(search.encoded())
            os.replace(f.name, PROFILE)
            env = {**os.environ, **search.environment(), 'PYTHONIOENCODING': 'utf-8',
                   'TELEGRAM_TOKEN': token.get().strip() if use_telegram else '',
                   'TELEGRAM_CHAT_ID': chat.get().strip() if use_telegram else ''}
            proc = subprocess.Popen([sys.executable, '-u', str(ROOT/'desktop.py'), '--worker'],
                                    cwd=ROOT, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                    stderr=subprocess.STDOUT, text=True, encoding='utf-8', errors='replace',
                                    creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        except (ValueError, OSError) as error:
            return messagebox.showerror('Cannot start monitoring', str(error))
        active, preview = search, False
        coverage.set('Waiting for first scan')
        def collect(child):
            with child.stdout:
                for line in child.stdout:
                    events.put(line.rstrip())
            events.put(child.wait())
        threading.Thread(target=collect, args=(proc,), daemon=True).start()
        set_running(True)
        phase.set('Monitoring')
        status.set('Monitoring started. Keep this window open to receive live alerts.')
        refresh()

    def prepare_browser():
        nonlocal prep_process
        if proc is not None or prep_process is not None:
            return
        try:
            search = criteria()
            if search.watches_new:
                from fetchers.new_inventory import inventory_url
                model = search.environment()['TESLA_MODELS'].split(',')[0]
                webbrowser.open(inventory_url(model, search.zip_code))
                return
            env = {**os.environ, **search.environment()}
            prep_process = subprocess.Popen([sys.executable, str(ROOT/'warmup_tesla.py')], cwd=ROOT,
                                            env=env, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        except (ValueError, OSError) as error:
            return messagebox.showerror('Browser setup', str(error))
        prep_btn.configure(state='disabled')
        start_btn.configure(state='disabled')
        status.set('Check inventory in the setup browser, then close that Chrome window.')

    def stop():
        if proc is not None and not proc.stdin.closed:
            try:
                proc.stdin.close()
            except OSError:
                pass
            phase.set('Stopping after current scan')
            stop_btn.configure(state='disabled')

    def descendants(widget):
        for child in widget.winfo_children():
            yield child
            yield from descendants(child)

    def set_running(running):
        for button in (start_btn, demo_btn, prep_btn):
            button.configure(state='disabled' if running else 'normal')
        stop_btn.configure(state='normal' if running else 'disabled')
        for tab in (filters, setup):
            for widget in descendants(tab):
                if isinstance(widget, (ttk.Combobox, ttk.Entry, ttk.Checkbutton)):
                    widget.state(['disabled'] if running else ['!disabled'])

    def poll():
        nonlocal proc, prep_process
        if prep_process is not None and prep_process.poll() is not None:
            status.set('Browser setup finished.' if prep_process.returncode == 0 else 'Browser setup failed. Check your Chrome installation.')
            prep_process = None
            set_running(False)
        for _ in range(160):
            try:
                item = events.get_nowait()
            except queue.Empty:
                break
            if isinstance(item, int):
                if proc and not proc.stdin.closed:
                    proc.stdin.close()
                proc = None
                if closing:
                    window.destroy()
                    return
                set_running(False)
                phase.set('Stopped' if not item else 'Monitor exited')
                status.set('Monitoring stopped.' if not item else 'Monitor exited. Check Live activity.')
                refresh()
                continue
            log.configure(state='normal')
            log.insert('end', item + '\n')
            if int(log.index('end-1c').split('.')[0]) > 500:
                log.delete('1.0', '51.0')
            log.see('end')
            log.configure(state='disabled')
            if 'scan start...' in item:
                coverage.set('Scanning inventory...')
            if 'fetch error:' in item or 'process error:' in item:
                coverage.set('Scan incomplete. Showing last observations.')
            if item.startswith('[coverage] '):
                coverage.set(item.removeprefix('[coverage] ').replace('my: ', 'Model Y: ').replace('m3: ', 'Model 3: '))
            if '[notify]' in item:
                latest.set('Latest alert  ·  ' + item.partition('[notify]')[2].strip())
            if ('[notify]' in item or '[alert]' in item or item.startswith('[new inventory]')
                    or (' done in ' in item and not active.watches_new)):
                status.set(item[:145])
            if ' done in ' in item:
                refresh()
        window.after(250, poll)

    def close():
        nonlocal closing
        if prep_process is not None:
            messagebox.showinfo('Browser setup', 'Close the setup Chrome window before exiting.')
        elif proc is None:
            window.destroy()
        elif messagebox.askyesno('Stop monitoring?', 'Finish the current scan and close YRadar?'):
            closing = True
            stop()

    prep_btn = ttk.Button(setup, text='Open setup browser', command=prepare_browser)
    prep_btn.pack(fill='x', pady=(6, 0))
    demo_btn = ttk.Button(left, text='Preview with sample cars', command=demo)
    demo_btn.pack(fill='x', pady=(10, 3))
    start_btn = ttk.Button(left, text='Start live monitoring', command=start, style='Accent.TButton')
    start_btn.pack(fill='x', pady=2)
    stop_btn = ttk.Button(left, text='Stop monitoring', command=stop, state='disabled')
    stop_btn.pack(fill='x', pady=2)
    window.protocol('WM_DELETE_WINDOW', close)
    refresh()
    age_timer()
    poll()
    return window


if __name__ == '__main__':
    if sys.argv[1:] == ['--worker']:
        worker()
    else:
        app().mainloop()
