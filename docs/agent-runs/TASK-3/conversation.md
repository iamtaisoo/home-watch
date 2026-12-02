# TASK-3 · Expanded Home Watch agent discovery

## Product → Development

Expand existing Home Watch Friday discovery to Scarsdale vicinity, Manhasset/Great Neck/Little Neck vicinity in New York, and Tenafly/Ridgewood/River Edge vicinity in Bergen County, New Jersey, at US$1 million–2 million; add Austin metro at at most US$1 million and at least 2,750 living sqft. School district comes first; do not falsely confirm school assignment or other missing data. Preserve existing regions and status tracking. Prepare changes in a separate task branch; do not publish or deploy. Root handles site and initial public data.

## Development → QA

Prepared `agent/markets.py` for explicit discovery profiles, scoped prompts, address/state consistency and numeric evidence gates. `agent/research.py` accepts `ny`, `nj`, `austin` in addition to all original regions and returns separately sourced school context. `agent/core.py` retains unverified attendance, exports public school/criteria metadata only for agent-origin records, and rejects state/region mismatch for newly added markets. `agent/run.py` appends enabled profiles to existing runtime scopes, excludes new non-active discoveries, retains tracked pending/sold updates, and keeps missing/out-of-range expanded-market candidates out of email top picks. `config/criteria.example.json` contains the four new profiles and their explicit limits; activation requires merging those public keys into the actual private criteria file. README records activation and limits.

Development checks: `python3 -m unittest discover -s tests -v` passed 31 tests, including 10 new cases for job scheduling, boundaries, missing evidence, living-versus-lot area, region spoofing, source gating, preserved original regions and pending handling. No live model, email, GitHub publication or server mutation was performed. No request ceiling, schedule, recipient or credential change was made.

QA should independently run the suite, inspect the criteria migration, confirm the receiving frontend accepts all new region IDs and metadata, and check complete public-feed readback before rollout. School context is not an assignment certificate, and the state guard does not prove exact vicinity membership. Deployment must merge the private criteria entries as well as source; source-only updates do not activate new discovery profiles.

## QA → Operations

Re-ran all 31 tests from the prepared branch. Verified the expanded market gate covers both inclusive NY/NJ price endpoints, the Austin living-area floor and price ceiling, and pending-result exclusion. School names remain source-qualified. No publication or private runtime changes were exercised.
