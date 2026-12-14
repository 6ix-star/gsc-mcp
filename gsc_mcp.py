# Copyright (c) 2026 Timur Maisuradze, SIA SixStarAudio
# SPDX-License-Identifier: MIT
"""Google Search Console as an MCP server: read-only search analytics, URL inspection and sitemaps.

    gsc-mcp-login    one-time OAuth login, saves a refresh token
    gsc-mcp          the MCP server, over stdio

Credentials live in $GSC_MCP_DIR (default ~/.config/gsc-mcp): client.json (your OAuth desktop
client) and token.json (written by the login). A service-account key in
$GSC_SERVICE_ACCOUNT_FILE is used instead when set. The scope is webmasters.readonly: nothing
here can change a property.
"""
import datetime as dt
import json
import os
import urllib.parse
from pathlib import Path

import requests
from google.auth.transport.requests import Request
from google.oauth2 import service_account
from google.oauth2.credentials import Credentials

try:
    from mcp.server.mcpserver import MCPServer as FastMCP   # mcp 2.x
except ImportError:
    from mcp.server.fastmcp import FastMCP

SCOPES = ['https://www.googleapis.com/auth/webmasters.readonly']
WEBMASTERS = 'https://www.googleapis.com/webmasters/v3'
INSPECT = 'https://searchconsole.googleapis.com/v1/urlInspection/index:inspect'
HOME = Path(os.getenv('GSC_MCP_DIR', Path.home() / '.config' / 'gsc-mcp'))

mcp = FastMCP('gsc')
_creds = None
_default_site = None


def _token():
    global _creds
    if _creds is None:
        key = os.getenv('GSC_SERVICE_ACCOUNT_FILE')
        if key:
            _creds = service_account.Credentials.from_service_account_file(key, scopes=SCOPES)
        else:
            token = HOME / 'token.json'
            if not token.exists():
                raise RuntimeError(f'No login yet: run gsc-mcp-login (looked for {token})')
            _creds = Credentials.from_authorized_user_file(str(token), SCOPES)
    if not _creds.valid:
        _creds.refresh(Request())
    return _creds.token


def _call(method, url, body=None):
    r = requests.request(method, url, json=body, timeout=60, headers={'Authorization': f'Bearer {_token()}'})
    if r.status_code >= 400:
        return {'error': r.status_code, 'detail': r.text[:800]}
    return r.json() if r.text else {}


def _site(site=''):
    """The property to query: the argument, then $GSC_SITE, then the first one the account owns."""
    global _default_site
    if site:
        return site
    if os.getenv('GSC_SITE'):
        return os.environ['GSC_SITE']
    if _default_site is None:
        entries = _call('GET', f'{WEBMASTERS}/sites').get('siteEntry', [])
        owned = [e['siteUrl'] for e in entries if e.get('permissionLevel') != 'siteUnverifiedUser']
        _default_site = owned[0] if owned else ''
    return _default_site


def _quoted(site):
    return urllib.parse.quote(_site(site), safe='')


def _window(start_date, end_date, days=28):
    # Search Console data lags about two days.
    end = end_date or (dt.date.today() - dt.timedelta(days=2)).isoformat()
    start = start_date or (dt.date.fromisoformat(end) - dt.timedelta(days=days - 1)).isoformat()
    return start, end


def _query(site, start, end, dims, filters=(), search_type='web', row_limit=1000, start_row=0):
    body = {'startDate': start, 'endDate': end, 'dimensions': dims, 'type': search_type,
            'rowLimit': max(1, min(int(row_limit), 25000)), 'startRow': max(0, int(start_row))}
    if filters:
        body['dimensionFilterGroups'] = [{'filters': list(filters)}]
    return _call('POST', f'{WEBMASTERS}/sites/{_quoted(site)}/searchAnalytics/query', body)


def _filters(query_contains='', page_contains='', country='', device=''):
    f = []
    if query_contains:
        f.append({'dimension': 'query', 'operator': 'contains', 'expression': query_contains})
    if page_contains:
        f.append({'dimension': 'page', 'operator': 'contains', 'expression': page_contains})
    if country:
        f.append({'dimension': 'country', 'operator': 'equals', 'expression': country.lower()})
    if device:
        f.append({'dimension': 'device', 'operator': 'equals', 'expression': device.upper()})
    return f


@mcp.tool()
def sites() -> str:
    """Search Console properties this account can read, with its permission level on each."""
    return json.dumps(_call('GET', f'{WEBMASTERS}/sites'), ensure_ascii=False)


@mcp.tool()
def search_analytics(start_date: str = '', end_date: str = '', dimensions: str = 'query',
                     query_contains: str = '', page_contains: str = '', country: str = '',
                     device: str = '', search_type: str = 'web', row_limit: int = 100,
                     start_row: int = 0, site: str = '') -> str:
    """Clicks, impressions, CTR and average position from Google Search, as a table.

    Dates are YYYY-MM-DD; by default the 28 days ending two days ago.
    dimensions: comma-separated from query, page, country, device, date, searchAppearance ('' = totals).
    query_contains / page_contains filter by substring; country is ISO 3166 alpha-3 (usa, deu);
    device is DESKTOP, MOBILE or TABLET; search_type is web, image, video, news, discover or googleNews.
    site: a property URL or sc-domain:example.com; defaults to $GSC_SITE or the first owned property.
    """
    start, end = _window(start_date, end_date)
    dims = [d.strip() for d in dimensions.split(',') if d.strip()]
    res = _query(site, start, end, dims, _filters(query_contains, page_contains, country, device),
                 search_type, row_limit, start_row)
    if 'error' in res:
        return json.dumps(res, ensure_ascii=False)
    rows = res.get('rows', [])
    lines = [f'{_site(site)}  {start}..{end}  {search_type}  {len(rows)} rows',
             ' | '.join(dims + ['clicks', 'impressions', 'ctr %', 'position'])]
    for r in rows:
        lines.append(' | '.join(r.get('keys', []) + [
            str(int(r['clicks'])), str(int(r['impressions'])), f"{r['ctr'] * 100:.1f}", f"{r['position']:.1f}"]))
    return '\n'.join(lines)


@mcp.tool()
def compare_periods(dimension: str = 'query', days: int = 28, end_date: str = '', row_limit: int = 30,
                    site: str = '') -> str:
    """What moved: the last `days` against the `days` before, by query or page.

    Rows are sorted by the change in clicks, then impressions; each shows clicks, impressions and
    position for both periods. Good for "what grew, what dropped, and where am I close to page one".
    """
    end1 = end_date or (dt.date.today() - dt.timedelta(days=2)).isoformat()
    start1 = (dt.date.fromisoformat(end1) - dt.timedelta(days=days - 1)).isoformat()
    end0 = (dt.date.fromisoformat(start1) - dt.timedelta(days=1)).isoformat()
    start0 = (dt.date.fromisoformat(end0) - dt.timedelta(days=days - 1)).isoformat()
    now, before = _query(site, start1, end1, [dimension]), _query(site, start0, end0, [dimension])
    for res in (now, before):
        if 'error' in res:
            return json.dumps(res, ensure_ascii=False)
    a = {r['keys'][0]: r for r in now.get('rows', [])}
    b = {r['keys'][0]: r for r in before.get('rows', [])}
    zero = {'clicks': 0, 'impressions': 0, 'position': 0}
    rows = []
    for key in set(a) | set(b):
        x, y = a.get(key, zero), b.get(key, zero)
        rows.append((x['clicks'] - y['clicks'], x['impressions'] - y['impressions'], key, x, y))
    rows.sort(key=lambda r: (abs(r[0]), abs(r[1])), reverse=True)
    lines = [f'{_site(site)}  {start0}..{end0}  ->  {start1}..{end1}',
             f'{dimension} | clicks (before -> now) | impressions | position']
    for dc, di, key, x, y in rows[:row_limit]:
        pos = lambda r: f"{r['position']:.1f}" if r['position'] else '-'
        lines.append(f"{key} | {int(y['clicks'])} -> {int(x['clicks'])} ({dc:+d}) | "
                     f"{int(y['impressions'])} -> {int(x['impressions'])} ({di:+d}) | {pos(y)} -> {pos(x)}")
    return '\n'.join(lines)


@mcp.tool()
def inspect_url(url: str, site: str = '') -> str:
    """URL Inspection: whether Google has indexed the page, coverage state, last crawl, the canonical
    it chose, and mobile and rich-result verdicts."""
    body = {'inspectionUrl': url, 'siteUrl': _site(site), 'languageCode': 'en-US'}
    return json.dumps(_call('POST', INSPECT, body), ensure_ascii=False)


@mcp.tool()
def sitemaps(site: str = '') -> str:
    """Submitted sitemaps with their last download, errors, warnings and URL counts."""
    return json.dumps(_call('GET', f'{WEBMASTERS}/sites/{_quoted(site)}/sitemaps'), ensure_ascii=False)


def main():
    mcp.run()


def login():
    """Opens Google's consent page and saves a refresh token next to client.json."""
    from google_auth_oauthlib.flow import InstalledAppFlow

    client = HOME / 'client.json'
    if not client.exists():
        raise SystemExit(f'Put your OAuth desktop client at {client} first (see the README).')
    flow = InstalledAppFlow.from_client_secrets_file(str(client), SCOPES)
    creds = flow.run_local_server(port=0, access_type='offline', prompt='consent',
                                  success_message='Search Console login done. You can close this tab.')
    (HOME / 'token.json').write_text(creds.to_json(), encoding='utf-8')
    print(f'Saved {HOME / "token.json"}')


if __name__ == '__main__':
    main()
