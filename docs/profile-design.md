# Profile design ideas

Keep every biography paragraph, project description, technology, contact link,
contribution count, work link, reporting caveat, and closing line.

## Recommended: project-led profile

Order: banner → contact links → About me → Recent projects → Open source
contributions → Engineering toolkit → GitHub activity → closing line.

Keep the four projects in the existing two-column layout. Add small numbered
labels (01–04) and use the same title/category spacing in every cell. Keep the
descriptions as selectable Markdown/HTML text and link titles only when a public
destination is confirmed.

Keep the five contribution totals and freshness line immediately visible. Wrap
the full repository table in `<details><summary>Repository breakdown and recent
work</summary>…</details>` so every count and link remains available without
dominating the first screen. Keep the reporting scope visible below it.

Replace the toolkit table with four short, labeled paragraphs using inline code
for every technology. This preserves the categories and all 23 technologies,
reduces visual noise, and allows natural wrapping on narrow screens.

Use the banner's navy background, lavender headings, and mint highlights for
generated assets. Let GitHub control native text and table colors for theme
compatibility. Avoid adding more decorative badges.

## Alternative: open-source-led profile

Keep contributions above projects. Present the five totals as a compact summary,
then the freshness line, then the expandable repository table. This places
collaboration first while preserving the existing section order.

## Alternative: minimal editorial profile

Keep the banner and contacts, use a simple vertical project list, and use plain
text toolkit groups. Each project retains its name, category, description, and
existing link. This is the easiest layout to read on phones.

## Implementation constraints

GitHub READMEs sanitize HTML and do not support arbitrary page CSS or JavaScript.
Use native headings, links, tables, `<details>`, and repository-hosted SVGs.
Keep essential information as text; use SVGs for the banner and statistical
visuals. The current fixes keep the main design intact so a layout direction can
be chosen separately.

## Activity refresh

The workflow requests a run at minute 23 each hour (UTC). GitHub Actions may
delay or skip scheduled runs under load. The contribution timestamp records a
successful search, even when counts stay unchanged. Each statistics card records
its own successful refresh. Failed API requests preserve the previous output and
mark the workflow as failed.

Statistics use public GitHub REST data, with no third-party rendering service:
stars and language bytes cover owned, non-fork repositories; authored PR/issue
counts cover all time; commit search covers the last 365 days and can differ
from GitHub's contribution calendar. The language card displays six languages,
with percentages calculated against all detected language bytes. It is not a
measure of proficiency. No synthetic rank is generated.

Run locally with `python3 scripts/update_stats.py` and
`python3 scripts/update_contributions.py`. Optionally supply `GH_TOKEN` for higher
API limits and `PROFILE_USER` to change the account. The workflow uses its
built-in token; no personal access token is needed.

Validate with `python3 -m unittest discover -s tests -v`.
