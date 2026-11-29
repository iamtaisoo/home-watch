# Home Watch

An open-source property research dashboard and scheduled OpenAI web-research agent.
The web frontend can run on Cloudflare Workers. A small Linux host runs scheduled
agents; no GPU or locally hosted LLM is required. There are no GitHub Actions schedules.

## What it does

- Daily: checks every tracked US listing's current sale status using broker/MLS and
  public portal evidence; preserves prior dates/status on failure or conflict.
- Friday 09:00 America/Vancouver: discovers listings against explicit school,
  budget, space and investment-review criteria, records price changes, and emails
  the configured recipients a Korean report with the detail-site link.
- Weekly emails include up to three currently verified active candidates in the
  live dashboard's school-first ranking. HTML cards show price, space, school/golf
  context and source links, with bounded inline JPEG/PNG photos when available.
  Plain text is retained, and missing/blocked photos never prevent the report.
- Optional private sections: Korean property transactions/asking samples/news and
  regional development news. These are never included in the public feed.
- Research has bounded requests, explicit source citations and failure coverage.
  Public snapshots can lag the market. This is not a licensed MLS feed, appraisal,
  school assignment confirmation, permit verification or investment-return forecast.

## Repository layout

`agent/` is a Python 3.11+ standard-library runner. `web/` contains the existing
React/Vinext dashboard, school/golf reference data and recommendation logic.
`deploy/` has systemd units for a small shared agent server. `data/feed.json` is a
sanitized public status/price feed. `config/` contains examples only.

The web seed is marked demonstration data. Actual portfolio configurations,
recipients, API keys, Gmail credentials, research archives and original property
photos/HTML are intentionally not distributed. Add your own lawful research
dataset in `web/data/listings.json` for a standalone deployment. Keep original
photo ownership/attribution and redistribution permissions in mind.

## Run locally

```sh
python3 -m unittest discover -s tests -v
cp config/runtime.example.json /YOUR/PRIVATE/config.json
# Set OPENAI_API_KEY, OPENAI_MODEL, GMAIL_ADDRESS and GMAIL_APP_PASSWORD privately.
python3 -m agent.run doctor --config /YOUR/PRIVATE/config.json
python3 -m agent.run daily --config /YOUR/PRIVATE/config.json
python3 -m agent.run weekly --config /YOUR/PRIVATE/config.json
# Only for an explicitly requested extra run. Reusing its ID does not resend.
python3 -m agent.run daily --run-id manual-review-1 --recheck-all --config /YOUR/PRIVATE/config.json
python3 -m agent.run weekly --run-id manual-review-1 --config /YOUR/PRIVATE/config.json
```

Use a Gmail app password, never your normal account password. API and search usage
are billed by the API provider, separately from the VPS. The runner bounds request
counts/output/tool calls and records token usage; this is not a guaranteed dollar
spend cap. Review your provider's billing settings and actual first-run usage.

## Shared server

Install under `/opt/home-watch`, keep private configuration under `/etc/home-watch`
and state under `/var/lib/home-watch`. `deploy/bootstrap.sh` prepares Ubuntu and
**does not enable timers**. First configure and test API access, public-feed push,
live-site readback and both-recipient SMTP acceptance. Then enable the two timers.
Friday's weekly job includes status checks, so the daily timer skips Friday.
Timezone-aware systemd calendars handle Vancouver daylight saving changes.

Jobs use a common `/var/lib/personal-agents/shared.lock` so other projects can use
the 1 GB host sequentially. Give every project its own user, private configuration
and state. Browser-heavy work may need a larger memory plan; this runner uses
OpenAI-hosted web search instead of running browsers on the small host.

Only `data/feed.json` is staged/pushed by the publisher. Use a repository-scoped
write deploy key rather than an account-wide GitHub token. Source updates and
rollback are deliberate deployments, not arbitrary remote model-generated code.
Avoid overlapping manual and scheduled runs. SMTP ambiguity is persisted before
delivery and blocks an automatic duplicate retry; inspect Gmail Sent to reconcile.

## Frontend

```sh
cd web
npm ci
npm run dev
npm run build
```

Set the public feed URL in `web/lib/live-feed.ts` for your fork. The existing Site
merges only dated public status/price patches into its original dataset, preserving
school/golf/visit notes and photos. If the feed cannot load, old verification dates
remain visible; a failed request never creates a fictitious refreshed timestamp.
For your own Cloudflare deployment configure a Worker with the build output; source
publication alone does not create a deployed website or a running research agent.

## Operations

```sh
systemctl list-timers 'home-watch-*'
journalctl -u home-watch@weekly.service
sudo -u homewatch python3 -m agent.run doctor
```

Private run receipts contain coverage, changes, usage and delivery state. They must
not be placed in a public web root or committed. A successful SMTP response proves
provider acceptance, not arrival in a recipient's inbox. No-match, inaccessible and
conflicting data are separate outcomes; no missing result is treated as sold.
Inline photos are fetched only from the configured dashboard's own `/images/`
path, without following redirects, and are limited to three files of 2 MiB each.
Image files and generated private HTML reports are not committed. Email clients
can still hide images according to their own settings.

## License

MIT for this project's original code. Third-party dependencies retain their own
licenses. Public research/reference data is provided with source links; no license
to third-party listings, photos, school ratings or news articles is implied.
