#!/usr/bin/env python3
"""Builds the static "AI Jobs Radar" site: open jobs at AI companies, read from their public career pages
with the Career Site Jobs Monitor Actor on Apify.

Usage: APIFY_TOKEN=... python3 build.py   -> writes docs/ (served by GitHub Pages)
"""
from __future__ import annotations

import html
import json
import os
import re
import urllib.error
import urllib.request
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

BASE = 'https://eladlydev.github.io/ai-jobs-radar'
ACTOR = 'https://apify.com/eladlydev/career-site-jobs-monitor'
INDEXNOW_KEY = '90876dc02b645b2a15e58546d76dc453'  # public by design: IndexNow verifies it from the site
COMPANIES: dict[str, str] = json.loads((Path(__file__).parent / 'companies.json').read_text())  # careers page link -> display name
ROLES = [  # (slug, label, title pattern)
    ('machine-learning-engineer', 'Machine Learning Engineer', r'machine learning|\bml\b|\bmle\b|deep learning'),
    ('ai-research', 'AI Research', r'research (scientist|engineer)|researcher|applied scientist|member of technical staff'),
    ('software-engineer', 'Software Engineer', r'software engineer|software developer|\bswe\b|full.?stack|backend engineer|frontend engineer|front.end engineer|back.end engineer'),
    ('data-scientist', 'Data Scientist', r'data scien'),
    ('data-engineer', 'Data Engineer', r'data engineer|analytics engineer'),
    ('product-manager', 'Product Manager', r'product manager|product lead|head of product'),
    ('product-designer', 'Product Designer', r'product design|ux design|designer'),
    ('solutions-engineer', 'Solutions Engineer', r'solutions? (engineer|architect)|sales engineer|forward deployed'),
    ('account-executive', 'Account Executive', r'account executive'),
    ('customer-success', 'Customer Success', r'customer success'),
    ('security-engineer', 'Security Engineer', r'security engineer|security analyst|appsec|infosec'),
    ('devops-sre', 'DevOps and SRE', r'devops|site reliability|\bsre\b|platform engineer|infrastructure engineer'),
    ('engineering-manager', 'Engineering Manager', r'engineering manager|manager, engineering|director of engineering|head of engineering'),
    ('recruiter', 'Recruiter', r'recruiter|talent acquisition|sourcer'),
    ('marketing', 'Marketing', r'marketing'),
    ('internships', 'Internships', r'\bintern\b|internship|working student|new grad'),
]
CHUNK = 40  # companies per Actor run
OUT = Path(__file__).parent / 'docs'
CSS = """
:root{--bg:#f8faf9;--card:#fff;--ink:#17201c;--mut:#5f6b66;--line:#e1e8e4;--acc:#0b8566;--tag:#e6f5f0}
@media(prefers-color-scheme:dark){:root{--bg:#101513;--card:#18201d;--ink:#e9f1ed;--mut:#9aa8a2;--line:#27322e;--acc:#4fd1a9;--tag:#17322a}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.5 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
main{max-width:900px;margin:0 auto;padding:28px 18px 60px}a{color:var(--acc)}h1{font-size:1.9rem;line-height:1.2;margin:.2em 0 .3em}
h2{font-size:1.1rem;margin:2em 0 .6em;color:var(--mut);font-weight:600;border-bottom:1px solid var(--line);padding-bottom:.3em}
.lead{color:var(--mut);margin:0 0 1em}.nav{font-size:.9rem;margin-bottom:1.2em}.nav a{text-decoration:none;margin-right:14px}
.job{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:11px 14px;margin:8px 0}
.job h3{margin:0;font-size:1rem;font-weight:600}.job h3 a{color:var(--ink);text-decoration:none}.job h3 a:hover{color:var(--acc)}
.m{color:var(--mut);font-size:.9rem;margin-top:2px}.tag{display:inline-block;background:var(--tag);color:var(--acc);border-radius:99px;padding:0 8px;font-size:.78rem;margin-right:6px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(190px,1fr));gap:10px;padding:0;list-style:none}
.grid a{display:block;background:var(--card);border:1px solid var(--line);border-radius:12px;padding:12px 14px;text-decoration:none;color:var(--ink);font-weight:600}
.grid span{display:block;color:var(--mut);font-weight:400;font-size:.88rem}
.cta{background:var(--tag);border-radius:12px;padding:14px 16px;margin:2em 0 1em}.cta p{margin:.2em 0}
footer{color:var(--mut);font-size:.85rem;margin-top:2.5em;border-top:1px solid var(--line);padding-top:1em}
"""


def fetch() -> list[dict]:
    """Runs the Actor in chunks of companies: one run cannot return more than the account's remaining monthly limit allows."""
    hdr = {'Content-Type': 'application/json', 'Authorization': f"Bearer {os.environ['APIFY_TOKEN']}"}
    api = 'https://api.apify.com/v2'

    def call(url: str, data: bytes | None = None) -> dict | list:
        try:
            with urllib.request.urlopen(urllib.request.Request(url, data=data, headers=hdr), timeout=120) as r:
                return json.load(r)
        except urllib.error.HTTPError as err:
            if err.code != 401 or data is not None:
                raise
            # The Apify CLI login is an hourly token: let the CLI renew it, then retry this read once.
            import subprocess
            subprocess.run(['/home/ubuntu/.local/bin/apify', 'api', 'users/me'], capture_output=True)
            auth = json.loads(Path('/home/ubuntu/.apify/auth.json').read_text())
            hdr['Authorization'] = f"Bearer {auth['profiles'][auth['activeProfile']]['token']}"
            with urllib.request.urlopen(urllib.request.Request(url, headers=hdr), timeout=120) as r:
                return json.load(r)

    links, rows = list(COMPANIES), []
    for i in range(0, len(links), CHUNK):
        body = {'companies': links[i:i + CHUNK], 'includeDescription': False, 'maxJobsPerCompany': 1500, 'monitorName': f'ai-jobs-radar-site-{i // CHUNK}', 'maxConcurrency': 10}
        run = call(f'{api}/acts/eladlydev~career-site-jobs-monitor/runs?waitForFinish=60', json.dumps(body).encode())['data']
        for _ in range(40):
            if run['status'] not in ('READY', 'RUNNING'):
                break
            run = call(f"{api}/actor-runs/{run['id']}?waitForFinish=60")['data']
        if run['status'] != 'SUCCEEDED':
            raise SystemExit(f"run {run['id']} ended {run['status']}")
        if 'spending limit' in (run.get('statusMessage') or ''):
            print(f'WARNING chunk {i // CHUNK}: {run["statusMessage"]}')
        off = 0
        while True:
            part = call(f"{api}/datasets/{run['defaultDatasetId']}/items?clean=1&limit=5000&offset={off}")
            rows += part
            off += 5000
            if len(part) < 5000:
                break
    return rows


def e(s) -> str:
    return html.escape(str(s or ''), quote=True)


def slug(name: str) -> str:
    return re.sub(r'[^a-z0-9]+', '-', name.lower()).strip('-')


def page(path: str, title: str, desc: str, body: str, feed: bool = False) -> None:
    url = f'{BASE}/{path}'
    doc = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{e(title)}</title><meta name="description" content="{e(desc)}"><link rel="canonical" href="{url}">
<meta property="og:title" content="{e(title)}"><meta property="og:description" content="{e(desc)}"><meta property="og:type" content="website"><meta property="og:url" content="{url}">
{f'<link rel="alternate" type="application/rss+xml" title="{e(title)}" href="{url}feed.xml">' if feed else ''}<style>{CSS}</style>
</head><body><main>{body}
<footer>Independent listing, not affiliated with the companies shown. Jobs come from each company's public careers page and link straight to it; always apply on the company's own page.
Updated daily with <a href="{ACTOR}">Career Site Jobs Monitor</a> on Apify, by <a href="https://apify.com/eladlydev">EladlyDev</a>. See also: <a href="https://eladlydev.github.io/events-radar/">AI &amp; Tech Events Radar</a>, meetups and hackathons in 24 cities, and <a href="https://eladlydev.github.io/b2b-ads-radar/">B2B Ads Radar</a>, LinkedIn ads from 50 software brands. Also: <a href="https://eladlydev.github.io/shopify-app-radar/">Shopify App Radar</a>, ratings and complaints of popular Shopify apps.</footer></main></body></html>"""
    f = OUT / path / 'index.html'
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(doc, encoding='utf-8')


def cta() -> str:
    return f"""<div class="cta"><p><strong>Want this for your own list of companies, or an alert the moment a job is posted?</strong></p>
<p>This site is built with <a href="{ACTOR}">Career Site Jobs Monitor</a>. Give it any company careers page (Greenhouse, Lever, Ashby, Workday, Workable and more) and get every open job as JSON, CSV or Excel, with salary and full description. Schedule it and send only newly posted jobs to Slack, email or Google Sheets. No login needed.</p></div>"""


def salary(r: dict) -> str:
    if r.get('salaryText'):
        return r['salaryText'].split('•')[0].strip()
    if r.get('salaryMin') and r.get('salaryMax'):
        return f"{r['salaryMin']:,.0f} – {r['salaryMax']:,.0f} {r.get('salaryCurrency') or ''}".strip()
    return ''


def job_html(r: dict, show_company: bool, today: datetime) -> str:
    age = (today - r['_posted']).days if r.get('_posted') else None
    when = '' if age is None else 'today' if age <= 0 else 'yesterday' if age == 1 else f'{age} days ago' if age < 60 else r['_posted'].strftime('%b %Y')
    bits = [x for x in ((r['_company'] if show_company else ''), r.get('location') or '', r.get('department') or '') if x]
    tags = ''.join(f'<span class="tag">{e(t)}</span>' for t in (salary(r), {'OnSite': 'On-site'}.get(r.get('workplaceType'), r.get('workplaceType') or ''), f'Posted {when}' if when else '') if t)
    return f"""<div class="job"><h3><a href="{e(r['url'])}" rel="nofollow noopener">{e(r['title'])}</a></h3><div class="m">{e(' · '.join(bits))}</div><div class="m">{tags}</div></div>"""


def rss(path: str, title: str, rows: list[dict]) -> None:
    its = ''.join(f"<item><title>{e(r['_company'])}: {e(r['title'])}</title><link>{e(r['url'])}</link><guid isPermaLink=\"false\">{e(r['id'])}</guid>"
                  f"<description>{e(' · '.join(x for x in (r.get('location'), r.get('department'), salary(r)) if x))}</description>"
                  + (f"<pubDate>{r['_posted'].strftime('%a, %d %b %Y %H:%M:%S +0000')}</pubDate>" if r.get('_posted') else '') + '</item>' for r in rows[:100])
    (OUT / path / 'feed.xml').write_text(f'<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel><title>{e(title)}</title>'
                                         f'<link>{BASE}/{path}</link><description>{e(title)}</description>{its}</channel></rss>', encoding='utf-8')


def main() -> None:
    rows = fetch()
    today = datetime.now(timezone.utc)
    stamp = today.strftime('%B %-d, %Y')
    by_co: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        name = COMPANIES.get((r.get('source') or '').rstrip('/'))
        if not name or not r.get('title') or not r.get('url'):
            continue
        r['_company'] = name
        try:
            r['_posted'] = datetime.fromisoformat(r['postedAt']).astimezone(timezone.utc) if r.get('postedAt') else None
        except ValueError:
            r['_posted'] = None
        by_co[name].append(r)
    newest = lambda rs: sorted(rs, key=lambda r: r['_posted'] or datetime(2000, 1, 1, tzinfo=timezone.utc), reverse=True)  # noqa: E731
    allj = newest([r for rs in by_co.values() for r in rs])
    week = [r for r in allj if r['_posted'] and r['_posted'] > today - timedelta(days=7)]
    remote = [r for r in allj if r.get('workplaceType') == 'Remote']
    OUT.mkdir(exist_ok=True)
    (OUT / '.nojekyll').write_text('')
    nav = '<div class="nav"><a href="{0}">All companies</a><a href="{0}new/">New this week</a><a href="{0}remote/">Remote</a></div>'
    urls, cards = [f'{BASE}/', f'{BASE}/new/', f'{BASE}/remote/'], []
    for name in sorted(by_co, key=lambda n: -len(by_co[n])):
        rs, s = newest(by_co[name]), slug(name)
        fresh = sum(1 for r in rs if r['_posted'] and r['_posted'] > today - timedelta(days=7))
        paid = sum(1 for r in rs if salary(r))
        depts: dict[str, list[dict]] = defaultdict(list)
        for r in rs:
            depts[r.get('department') or 'Other'].append(r)
        body = nav.format('../') + f"""<h1>{e(name)} Jobs</h1>
<p class="lead">{len(rs)} open jobs at {e(name)}, {fresh} posted in the last 7 days{f', {paid} with a published salary range' if paid else ''}. Updated {stamp}. <a href="feed.xml">RSS feed</a></p>"""
        body += ''.join(f'<h2>{e(d)} ({len(js)})</h2>' + ''.join(job_html(r, False, today) for r in js) for d, js in sorted(depts.items(), key=lambda x: -len(x[1]))) + cta()
        page(f'{s}/', f'{name} Jobs: {len(rs)} Open Roles, Salaries and New Postings', f'All {len(rs)} open jobs at {name} with location, team and salary range where published. {fresh} new this week. Updated daily.', body, feed=True)
        rss(f'{s}/', f'New jobs at {name}', rs)
        cards.append(f'<li><a href="{s}/">{e(name)}<span>{len(rs)} jobs · {fresh} new this week</span></a></li>')
        urls.append(f'{BASE}/{s}/')
    body = nav.format('../') + f"""<h1>New AI Company Jobs This Week</h1><p class="lead">{len(week)} jobs posted in the last 7 days at {len(by_co)} AI and tech companies, newest first. Updated {stamp}. <a href="feed.xml">RSS feed</a></p>""" + \
        ''.join(job_html(r, True, today) for r in week[:400]) + cta()
    page('new/', f'New AI Jobs This Week: {len(week)} Fresh Roles at OpenAI, Anthropic, Stripe and More', f'{len(week)} jobs posted in the last 7 days at {len(by_co)} AI and tech companies including OpenAI, Anthropic, Perplexity and ElevenLabs. Updated daily.', body, feed=True)
    rss('new/', 'New jobs at AI companies', week)
    body = nav.format('../') + f"""<h1>Remote Jobs at AI Companies</h1><p class="lead">{len(remote)} fully remote roles at {len({r['_company'] for r in remote})} AI companies, newest first. Updated {stamp}. <a href="feed.xml">RSS feed</a></p>""" + \
        ''.join(job_html(r, True, today) for r in remote[:400]) + cta()
    page('remote/', f'Remote AI Jobs: {len(remote)} Remote Roles at AI Companies', f'{len(remote)} fully remote jobs at AI companies with location, team and salary range where published. Updated daily.', body, feed=True)
    rss('remote/', 'Remote jobs at AI companies', remote)
    role_links = []
    for rslug, label, pat in ROLES:
        rx = re.compile(pat, re.I)
        rs = [r for r in allj if rx.search(r['title'])]
        if len(rs) < 20:
            continue
        fresh = sum(1 for r in rs if r['_posted'] and r['_posted'] > today - timedelta(days=7))
        cos = len({r['_company'] for r in rs})
        top = [c for c, _ in Counter(r['_company'] for r in rs).most_common(3)]
        noun = label if label.endswith('s') or label in ('Marketing', 'AI Research', 'Customer Success', 'DevOps and SRE') else label + ' Jobs'
        body = nav.format('../../') + f"""<h1>{e(noun)} at AI and Tech Companies</h1><p class="lead">{len(rs):,} open {e(label.lower())} roles at {cos} companies, {fresh} posted in the last 7 days, newest first. Updated {stamp}. <a href="feed.xml">RSS feed</a></p>""" + \
            ''.join(job_html(r, True, today) for r in rs[:400]) + cta()
        page(f'roles/{rslug}/', f'{noun}: {len(rs):,} Open Roles at {top[0]}, {top[1]}, {top[2]} and {cos - 3} More Companies', f'{len(rs):,} open {label.lower()} jobs at {cos} AI and tech companies with location and salary range where published. {fresh} new this week. Updated daily.', body, feed=True)
        rss(f'roles/{rslug}/', f'New {label.lower()} jobs at AI and tech companies', rs)
        role_links.append(f'<li><a href="roles/{rslug}/">{e(label)}<span>{len(rs):,} jobs · {fresh} new this week</span></a></li>')
        urls.append(f'{BASE}/roles/{rslug}/')
    body = nav.format('') + f"""<h1>AI Jobs Radar</h1><p class="lead">{len(allj):,} open jobs at {len(by_co)} AI and tech companies, read every day from their own careers pages. {len(week)} were posted in the last 7 days; {sum(1 for r in allj if salary(r)):,} show a salary range. Updated {stamp}.</p>
<h2>Browse by role</h2><ul class="grid">{''.join(role_links)}</ul><h2>Browse by company</h2><ul class="grid">{''.join(cards)}</ul><h2>Newest jobs</h2>{''.join(job_html(r, True, today) for r in allj[:40])}<p><a href="new/">All jobs posted this week →</a></p>{cta()}"""
    page('', f'AI Jobs Radar: {len(allj):,} Open Jobs at OpenAI, Anthropic and {len(by_co) - 2} More AI and Tech Companies', f'{len(allj):,} open jobs at {len(by_co)} AI and tech companies, with salary ranges and new postings every day. OpenAI, Anthropic, Perplexity, ElevenLabs, Cohere and more.', body)
    (OUT / 'sitemap.xml').write_text('<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">' +
                                     ''.join(f'<url><loc>{u}</loc><lastmod>{today:%Y-%m-%d}</lastmod><changefreq>daily</changefreq></url>' for u in urls) + '</urlset>')
    (OUT / f'{INDEXNOW_KEY}.txt').write_text(INDEXNOW_KEY)
    (OUT / 'urls.json').write_text(json.dumps(urls))
    (OUT / 'robots.txt').write_text(f'User-agent: *\nAllow: /\nSitemap: {BASE}/sitemap.xml\n')
    print(f'{len(allj)} jobs, {len(by_co)} companies, {len(week)} new this week, {len(remote)} remote')


if __name__ == '__main__':
    main()
