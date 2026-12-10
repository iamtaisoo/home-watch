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

## Publication checks

The daily and weekly runs validate the proposed feed against the current public
snapshot before staging or pushing it. A refresh cannot remove a tracked record,
erase a known price, regress a confirmation date, or drop existing photos, school
evidence or coordinates. A newly discovered active listing stays out of the feed
until its asking price has evidence. Legacy records with unknown values remain
visible while those fields are independently investigated.

The pull request checks run the same Python regression suite without credentials.
The regular research and publication jobs remain on Lightsail.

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

## Expanded market discovery

The criteria example includes four additional Friday discovery scopes while retaining
configured Seattle, South Bay and multifamily searches:

- New York: Scarsdale vicinity and Manhasset / Great Neck / Little Neck vicinity,
  each with a US$1 million–2 million asking-price range.
- Bergen County, New Jersey: Tenafly / Ridgewood / River Edge vicinity with the same
  US$1 million–2 million range.
- Austin metro, Texas: asking price at most US$1 million and **living area** at least
  2,750 sqft; lot area cannot substitute for living area.

Activate them by merging the new `single_family.ny`, `single_family.nj`,
`single_family.austin` and `discovery_markets` entries from
`config/criteria.example.json` into the private criteria file already used by the
runner. Keep existing runtime `markets`; enabled discovery profiles are appended
once by ID. Do not replace a private criteria file wholesale or copy runtime
credentials into this repository. No timer or recipient change is needed.

The new scopes prioritize school-district evidence without silently imposing
Seattle/Bay bedroom, lot, or expansion exceptions. They do not add a new numeric
school-rating cutoff. School context needs a separately retrieved source and never
confirms exact attendance assignment. Candidate `criteria_check` distinguishes
numeric review candidates, near matches, and missing evidence; it is not a full
match certificate. Missing or out-of-range prices, and missing/undersized Austin
living area, are excluded from the email's top recommendations. New non-active
results are excluded from discovery, while already tracked pending/sold records
remain subject to daily status checks.

The four scopes add at most four discovery model requests per weekly run. The
existing per-run request ceiling stays unchanged; a reached ceiling is reported
as incomplete coverage, never zero inventory. Public feeds may carry sourced
`school_context` and `criteria_check` for agent-origin records. Frontends must keep
those verification limits visible and explicitly accept the new region IDs
`ny`, `nj`, and `austin` before rollout.
