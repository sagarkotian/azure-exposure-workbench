# Azure Exposure Workbench

## Operating context

The dashboard serves an operator reviewing cloud exposure and a manager following the evidence during a screen share. It uses Operate mode. The overview should answer which entries have public configuration, which were observed reachable, how much data is missing and what needs review. The diagram, drawer and inventory carry the detail.

## Visual language

Keep the navy application bar, Segoe UI and recognizable tenant tree. Use restrained technical minimalism for long investigation sessions and a light, high-contrast enterprise palette for shared screens. These are two themes of one component system. Use the device theme on first load, then respect a browser preference where available. A fresh loopback origin may reset display preferences. Reviews are stored separately in SQLite.

| Semantic token | Light | Dark |
| --- | --- | --- |
| Canvas | #F3F6FA | #0B0E14 |
| Panel | #FFFFFF | #111620 |
| Divider | #DBE3ED | #293347 |
| Body | #152941 | #E4EBF5 |
| Secondary text | #53677D | #A4B3C9 |
| Active control or selection | #046F76 | #5CE1EB |
| Configured entry, chart | #DF5267 | #FB8195 |
| Needs review, chart | #CF8010 | #EDB65E |
| Infrastructure, chart | #8071CC | #BDABFF |
| No public binding, chart | #94A7BF | #7790B1 |

Use text labels and counts alongside color. Reserve mint for positive observations and lavender for classification. Use 14px body text, 12â€“13px controls and data labels, 16px section titles, 23px page titles and 25px metrics. Use tabular numerals and monospace for technical identifiers. Keep a 4px spacing base, 8â€“12px control gaps, 16â€“24px section gaps, thin borders and 6â€“9px corners.

## Interaction and evidence

- Keep page navigation, analysis tools and the tenant hierarchy in the rail. Collapse it into an accessible menu on narrow screens. Expose search, theme and export in the application bar. Keep density and copying a standalone report link under More.
- Show the coverage warning, current scope, view switch and filter summary above the metrics. Keep every filter available in the expandable panel. Show the number of active filter groups and preserve reset.
- Use a ring only for the mutually exclusive configuration categories of filtered entries. Show the total and every category as text. Zero entries require a neutral empty ring and a coverage reminder.
- Count overlapping attention checks separately in the selected tenant scope. Order by frequency and scale bars to the largest count. Never present their sum as distinct findings or their ranking as severity. Keep all checks available, including zeroes.
- Preserve the left-to-right flow from Internet to public entry to workload. Keep evidence qualifiers, zoom, keyboard activation, trace highlighting and drill-down. Configured access does not establish reachability. Role scope does not establish effective access.
- Let wide tables and diagrams scroll within their own boundaries. Keep visible focus, accessible control names and keyboard navigation. Honor reduced motion. Preserve save, empty, unavailable, conflict and retry states.
- Target WCAG 2.2 AA. Verify both themes, phone and desktop layouts, compact density and real workflows with generated data. Automated checks do not certify conformance.

## Implementation boundary

The executive view shows one review path, four metrics and up to three actions. Keep public configuration, scoped observations and possible downstream access separate. Label partial history and withhold unreliable comparisons. Use the same tenant selection across views.

For blast radius, overlay the current and proposed relationships on one graph with the entry on the left. Draw each node and relationship once per view, keyed by graph ID. Anchor columns to the original distance from the selected asset. Use a cross for the simulated cut, dashed rose for interrupted branches, solid mint for surviving connections and lavender for alternate routes. Show text outcomes and indicate uncertain results in amber. Keep the original graph unchanged.

Use real buttons for graph nodes. Hover or keyboard focus previews a trace. Activation pins it and reveals its evidence. Keep zoom and fit controls next to the legend. On small screens, keep labels legible with scrolling inside the graph. Limit dense views to 12 destinations per range and keep the simulated cut in context. Summary counts and CSV exports cover the bounded search across all ranges.

Use the existing Python renderer, inline HTML, CSS variables, ordinary JavaScript and local SVGs. Keep the viewer portable with no font downloads or chart dependencies. Update dashboard.css and dashboard.js together with report.html and browser_dashboard.py. Avoid decorative gauges, unrelated imagery, large headline treatments, ornamental badges and extra theme variants.

## Local setup

Offer the demo, a trusted saved collection and Azure connection from one screen. Keep the four stages visible during setup. Use explicit subscription selection, account and directory labels, a reviewable scope and text alongside check colors. Only a confirmed action starts collection. Keep live sign-in out of portable and hosted reports.

## Path confidence

Use solid lines for sourced configuration, dashed lines for assumptions and dotted lines for missing support. During simulations, line styles show outcomes. Keep the evidence breakdown on each selected route, with source references available on demand. Scoped observations cannot establish compromise or effective permissions.
