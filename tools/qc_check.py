#!/usr/bin/env python3
"""Automatic QC gate for the account pulse data files.

Run from the repo root:  python3 tools/qc_check.py [slug ...]
Exit code 1 if any ERROR is found (do not publish). WARN lines are for the
account manager's report and do not block publishing.

This checks everything that can be checked without calling Superside:
schema, maths, internal consistency, dates and customer-facing wording.
Figures are verified against Superside by the refresh/QC tasks themselves.
"""
import json, math, os, re, sys, datetime

ROOT = os.path.dirname(os.path.abspath(__file__))
SITE = os.path.dirname(ROOT)
SLUGS = ['global-talent', 'global-events', 'click', 'regional-events', 'brand-studio', 'connectivity', 'l-and-d']
TOP = {'account', 'client', 'asOf', 'budget', 'counts', 'actions', 'projectUrlTemplate', 'projects'}
PROJ = {'id', 'title', 'stage', 'statusLabel', 'estimateLow', 'estimateHigh', 'logged', 'pct', 'hours',
        'deadline', 'doing', 'action', 'next', 'latest', 'assets'}
STAGES = {'prep', 'hold', 'revisions', 'feedback', 'delivered'}
TEXT = ['title', 'statusLabel', 'doing', 'action', 'latest', 'assets']
DATE = re.compile(r'^\d{4}-\d\d-\d\d$')
# Customer-facing wording rules
BANNED = [
    (re.compile('—'), 'em dash'),
    (re.compile('!'), 'exclamation mark'),
    (re.compile(r'\b(overdue|past due|late|behind schedule|missed)\b', re.I), 'late/overdue wording'),
    (re.compile(r'\b(IR|CL|PM|CD|QA|AM|GAD|CDS)\b'), 'internal role/jargon abbreviation'),
    (re.compile(r'\b(internal|burn|burned|margin|rate card|hourly rate|2x|overage|escalat\w*|Asana|Slack)\b', re.I), 'internal-only wording'),
    (re.compile(r'\b\d+(\.\d+)?\s?h(ours?)?\b', re.I), 'hours figure in text (client sees dollars only)'),
]
AMERICAN = re.compile(r'\b(color|colors|finalize\w*|organiz\w*|prioritiz\w*|optimiz\w*|customiz\w*|center|centers|program)\b', re.I)

def num(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)

def check(slug, today):
    E, W = [], []
    path = os.path.join(SITE, 'data', slug + '.json')
    try:
        d = json.load(open(path))
    except Exception as e:
        return [f'cannot load JSON: {e}'], W
    if set(d) != TOP:
        E.append(f'top-level keys differ: {sorted(set(d) ^ TOP)}')
    if d.get('asOf') != today:
        W.append(f"asOf is {d.get('asOf')}, not today ({today}): data not refreshed")
    b = d.get('budget', {})
    for k in ('used', 'inProgress', 'available', 'remaining', 'total'):
        if not num(b.get(k)):
            E.append(f'budget.{k} is not a number: {b.get(k)!r}')
    if all(num(b.get(k)) for k in ('used', 'inProgress', 'available', 'remaining', 'total')):
        if abs(b['total'] - b['used'] - b['remaining']) > 2:
            E.append(f"budget: total {b['total']} - used {b['used']} != remaining {b['remaining']}")
        if abs(b['remaining'] - b['inProgress'] - b['available']) > 2:
            E.append(f"budget: remaining {b['remaining']} - inProgress {b['inProgress']} != available {b['available']}")
        if b['remaining'] < 0: W.append(f"over budget: remaining {b['remaining']}")
        elif b['available'] < 0: W.append(f"fully committed: available {b['available']}")
    ex = b.get('expires')
    if ex:
        if not (DATE.match(str(ex.get('date', ''))) and num(ex.get('amount'))):
            E.append(f'budget.expires malformed: {ex}')
        else:
            if ex['date'] < today: E.append(f"budget.expires date {ex['date']} is in the past")
            if num(b.get('remaining')) and ex['amount'] > max(b['remaining'], 0) + 2:
                E.append(f"budget.expires amount {ex['amount']} exceeds remaining {b['remaining']}")
    ps = d.get('projects') or []
    if not ps: E.append('projects list is empty')
    ids = [p.get('id') for p in ps]
    if len(ids) != len(set(ids)): E.append('duplicate project ids')
    for p in ps:
        pid = p.get('id')
        tag = f'#{pid}'
        if set(p) != PROJ:
            E.append(f'{tag} keys differ: {sorted(set(p) ^ PROJ)}')
            continue
        if p['stage'] not in STAGES: E.append(f"{tag} invalid stage {p['stage']!r}")
        for k in ('estimateLow', 'estimateHigh', 'logged'):
            if not num(p[k]): E.append(f'{tag} {k} is not a number: {p[k]!r}')
        if num(p['estimateHigh']) and num(p['logged']):
            if p['estimateHigh'] > 0:
                exp = round(p['logged'] / p['estimateHigh'] * 100, 1)
                if not num(p['pct']) or abs(p['pct'] - exp) > 0.11:
                    E.append(f"{tag} pct {p['pct']} should be {exp} (logged/estimateHigh)")
                if num(p['estimateLow']) and p['estimateLow'] > p['estimateHigh']:
                    E.append(f'{tag} estimateLow > estimateHigh')
                if exp > 100: W.append(f'{tag} over estimate: {exp}% used')
            elif p['pct'] is not None:
                E.append(f'{tag} pct must be null when there is no estimate')
        for k in TEXT:
            v = p[k]
            if v is None and k == 'action': continue
            if not isinstance(v, str) or not v.strip():
                E.append(f'{tag} {k} is empty'); continue
            for rx, why in BANNED:
                m = rx.search(v)
                if m: E.append(f'{tag} {k}: {why} ("{m.group(0)}") in: {v}')
            m = AMERICAN.search(v)
            if m: W.append(f'{tag} {k}: check British spelling ("{m.group(0)}")')
            if k != 'title' and len(v) > 140: W.append(f'{tag} {k} is long ({len(v)} chars), may not fit the card')
        n = p['next'] or {}
        if not isinstance(n, dict) or set(n) != {'asset', 'date'}:
            E.append(f'{tag} next malformed: {n}')
        else:
            if n['date'] is not None:
                if not DATE.match(n['date']): E.append(f"{tag} next.date not YYYY-MM-DD: {n['date']}")
                elif n['date'] < today and p['stage'] != 'delivered':
                    E.append(f"{tag} next.date {n['date']} is in the past (would show a stale date)")
                if p['deadline'] and DATE.match(str(p['deadline'])) and n['date'] > p['deadline']:
                    W.append(f"{tag} next date {n['date']} is after the deadline {p['deadline']}")
            elif p['stage'] != 'delivered':
                W.append(f'{tag} no next date ("date to be confirmed")')
            for rx, why in BANNED:
                m = rx.search(n.get('asset') or '')
                if m: E.append(f'{tag} next.asset: {why} ("{m.group(0)}")')
        if p['deadline'] is not None and not DATE.match(str(p['deadline'])):
            E.append(f"{tag} deadline not YYYY-MM-DD: {p['deadline']}")
        elif p['deadline'] and p['deadline'] < today and p['stage'] != 'delivered':
            W.append(f"{tag} deadline {p['deadline']} has passed with work open (deadline line is hidden on the page)")
        if p['action'] and p['stage'] == 'delivered':
            W.append(f'{tag} has an action but is delivered, so the action is hidden')
        if p['stage'] == 'feedback' and not p['action']:
            W.append(f'{tag} is waiting on feedback but has no client action')
    tile = sum(1 for p in ps if p.get('action') and p.get('stage') != 'delivered')
    c = d.get('counts', {})
    for k in ('inProgress', 'waitingApproval', 'drafts'):
        if not isinstance(c.get(k), int) or c[k] < 0: E.append(f'counts.{k} invalid: {c.get(k)!r}')
    if c.get('waitingApproval') != tile:
        E.append(f"counts.waitingApproval {c.get('waitingApproval')} != 'Need your action' tile {tile}")
    acts = d.get('actions') or []
    if sorted(str(a.get('project')) for a in acts) != sorted(str(p['id']) for p in ps if p.get('action') and p.get('stage') != 'delivered'):
        W.append('top-level actions[] does not match the project actions (not shown on the page, keep in sync)')
    return E, W

def main():
    today = datetime.date.today().isoformat()
    slugs = sys.argv[1:] or SLUGS
    tpl = open(os.path.join(SITE, 'template.html')).read()
    errors = 0
    if 'h of ${' in tpl:
        print('ERROR template: internal hours line is back on the cards'); errors += 1
    for s in slugs:
        E, W = check(s, today)
        errors += len(E)
        print(f'== {s}: {"OK" if not E else str(len(E)) + " ERROR(S)"}, {len(W)} warning(s)')
        for e in E: print('  ERROR', e)
        for w in W: print('  WARN ', w)
    print(f'\nQC gate: {"FAIL" if errors else "PASS"} ({errors} error(s))')
    sys.exit(1 if errors else 0)

if __name__ == '__main__':
    main()
