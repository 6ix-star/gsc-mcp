# gsc-mcp

**Google Search Console for Claude and any other MCP client.** Ask about your search traffic in plain words:
which queries bring clicks, which pages are stuck on page two, what dropped this month, whether a URL is indexed.

Read-only (`webmasters.readonly`), one Python file, MIT-licensed.

```
> what grew and what dropped on sixstaraudio.com this month?
> which queries have lots of impressions but sit between positions 8 and 20?
> is https://example.com/new-page indexed, and which canonical did Google pick?
```

## Tools

| tool | what it answers |
|---|---|
| `sites` | the properties the account can read |
| `search_analytics` | clicks, impressions, CTR and position by query, page, country, device, date or search appearance, with filters |
| `compare_periods` | the last N days against the N before: what grew, what dropped, how positions moved |
| `inspect_url` | index status, coverage, last crawl, chosen canonical, mobile and rich-result verdicts |
| `sitemaps` | submitted sitemaps, their errors, warnings and URL counts |

## Setup

**1. A Google Cloud OAuth client** (once, about five minutes):

1. In the [Google Cloud console](https://console.cloud.google.com/) create a project and enable the
   **Google Search Console API**.
2. *Google Auth Platform → Branding*: an app name, your email, and your site's home and privacy-policy URLs.
   *Audience*: External, then **Publish app** — in "Testing" Google expires the login after seven days.
3. *Clients → Create client → Desktop app*. Download the JSON and save it as `~/.config/gsc-mcp/client.json`.

**2. Install and log in** as a user who has access to the properties in Search Console:

```sh
pip install git+https://github.com/6ix-star/gsc-mcp.git
gsc-mcp-login          # opens Google's consent page, saves ~/.config/gsc-mcp/token.json
```

**3. Add it to your client.** Claude Code:

```sh
claude mcp add --scope user gsc -- gsc-mcp
```

Claude Desktop (`claude_desktop_config.json`):

```json
{
  "mcpServers": {
    "gsc": { "command": "gsc-mcp", "env": { "GSC_SITE": "sc-domain:example.com" } }
  }
}
```

## Configuration

| variable | default | |
|---|---|---|
| `GSC_SITE` | the first property you own | default property: `https://example.com/` or `sc-domain:example.com` |
| `GSC_MCP_DIR` | `~/.config/gsc-mcp` | where `client.json` and `token.json` live |
| `GSC_SERVICE_ACCOUNT_FILE` | unset | use a service-account key instead of the OAuth login |

Why OAuth by default: in 2026 Search Console often refuses to add newly created service accounts as users
("email not found"), so a service account may never get access. Logging in as yourself always works. The token
and client file are secrets: keep them out of repositories.

## License

MIT © 2026 Timur Maisuradze, SIA SixStarAudio. See [LICENSE](LICENSE). Made by [SixStarAudio](https://sixstaraudio.com), which uses it to watch the search traffic of its
[free audio tools](https://sixstaraudio.com/tools), [free VST3 plugins](https://sixstaraudio.com/free-vst-plugins)
and the [PULSTAR](https://sixstaraudio.com/pulstar) DAW.
