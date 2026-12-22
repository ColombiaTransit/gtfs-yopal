# GTFS Yopal

GTFS feed for the city buses of Yopal, Casanare, Colombia.

**Download:** https://github.com/ColombiaTransit/gtfs-yopal/releases/latest/download/gtfs-yopal.zip

This feed is unofficial. It has the seven routes that run in December 2026: 2, 3, 6, 8, 9, 10 and 13. All stops and passing times are estimates. The [release notes](https://github.com/ColombiaTransit/gtfs-yopal/releases/latest) list all assumptions.

## Building and releasing

```sh
pip install 'holidays>=0.60,<1'
python scripts/build_gtfs.py
```

This writes `build/gtfs-yopal.zip` from the tables in `data/`. The calendar covers three months from the build date; use `--start` for another date. [PROVENANCE.md](data/PROVENANCE.md) describes every table and how it was made.

*Build and validate GTFS* does the same with tests and the MobilityData validator. *Release GTFS* publishes the feed when the data or scripts change on `main`, and every month to extend the calendar. The download address stays the same.

## Research

- [Decreto 090 of 2019](research/decreto_090_2019_review.md), with its [routes](research/decreto_090_2019_routes.csv), [streets](research/decreto_090_2019_itineraries.csv) and [authorised hours](research/decreto_090_2019_service_windows.csv)
- [Hours and headways in December 2026](research/service-2026-12.csv)
- [Search for later decisions](research/post-2019-amendments-review.md) and [their order in time](research/legal-act-chronology.csv)
- [Operators](research/operator-research.md) and [sources](research/sources.md)

The notes mention scripts and data that are no longer in the repository. They are in the history, up to commit `4233e3a`. The notes of November 2026 count eight active routes, because route 7 still ran.

## Next steps

- Check regularly which routes run. The number is falling.
- Find an official list of stops.
- Ask the companies for trip times other than route 8.
