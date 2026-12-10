# Circuit time research — 10 December 2026

Continue the specific outstanding driving-time task; no general geometry or legal-source crawl. The corrected geometry metrics and legal service windows are preserved. The exact corrected 14-circuit GeoJSON (5,554 vertices, SHA-256 094dcd3537431fb675c2dbfb03bd634448a74c3fafaa843c2764ec47ced2dfa9) was generated in the previous conversation. It is not in the current repository or accessible file search results. The older pinned baseline run 45838773589 artifact listing returned 404. The accessible 9 December artifact 16307618877 has an uncorrected 5,553-vertex baseline, SHA-256 662b30a21f5ca6e4e15d7b78ef7925392c434968a773a40ee45647f5a221f3db. Do not substitute it or rerun the general reconstruction.

## Available now

The circuit-time audit calculates **illustrative** 18, 22 and 26 km/h effective-speed scenarios from the reviewed projected distances for all 14 circuits and a theoretical minimum fleet for each of the 42 legal intervals. These scenarios are NOT GraphHopper drive times, observed schedules, verified fleet assignments or recommendations to change frequencies. They contain no stop sequence, dwell estimate, synthetic boarding or publishable GTFS. All 14 legally authorized routes are included in the theoretical fleet totals; only nine were reported operational in April 2026, not fully identified. Recovery, deadheading and actual dispatch variation are excluded.

The historical R8 survey (DEC_099_2024, printed pages 19–20) contains 90 observations, median 68 minutes, range 54–135; 32 date-consistent samples have median 68 minutes, 58 date-conflicting samples are preserved separately. The study reports 25.5 km, but the reviewed concept circuit is 17.554 km. Do not calibrate a speed or transfer that elapsed time to other routes using mismatched lengths.

## Exact geometry required for GraphHopper

When the original corrected GeoJSON is accessible, run:

```sh
pip install 'requests>=2.32,<3' 'shapely>=2,<3'
python scripts/probe_circuit_drive_times.py --shapes yopal-concept-shapes.geojson
```

Use the configured private GraphHopper bus profile, optional Cloudflare access environment variables; never expose credentials. The probe requires the exact recorded SHA-256 and 14 closed circuits, uses source-derived headings and small chunks, checks both geometry distances (50m), endpoint snapping (25m) and length ratio (85–115%). No changed shape is adopted. Failed chunks reject the whole route's drive time. The online probe has NOT run because the required corrected file is missing. Offline tests cover the guards, and the lightweight workflow runs only the scenario audit (does not reconstruct geometry).

## Remaining release gate

The prior stop model remains unchanged: 130 candidates, 78 selected review visits, zero verified operational stops. Decreto 090/2019 article 9 and Decreto 267/2018 article 17 require designated stopping locations. No continuous boarding or Flex substitute, no endpoint-only fictional passenger feed. Obtain the 14 annex maps or current authorized stop inventory. Actual operating-route IDs and reuse/publication policy are also unresolved. No public prerelease.
