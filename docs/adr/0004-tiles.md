# ADR-0004: Map tiles — PMTiles basemap + PostGIS ST_AsMVT for dynamic layers

- Status: Accepted, 2026-10-02

## Context
Part 2/8: MapLibre GL, muted basemap, self-hosted vector tiles to avoid per-load
fees, 60 fps with 10,000 features, layers for ports, refineries, storage hubs,
pipelines and events.

## Decision
- **Basemap:** a Protomaps PMTiles extract covering the US and India (plus enough
  context around them), served as a static file from object storage / the web
  app's static assets with HTTP range requests, rendered with a custom muted style
  generated from our tokens (light + dark). No third-party tile API keys.
- **Dynamic layers:** `GET /api/v1/map/tiles/{layer}/{z}/{x}/{y}.mvt` built with
  `ST_AsMVT` / `ST_AsMVTGeom` over `entities` (filtered by type) and `events`.
  Responses carry `Cache-Control` and an ETag derived from the layer's data
  version, so unchanged tiles are 304s.
- **Small layers** (< ~2k features, e.g. refineries) may be served as a single
  GeoJSON request instead of tiles; the threshold is measured, not guessed.
- **Offline/local:** a small bundled PMTiles extract for the demo region so the app
  runs with no network (Part 4 seed rule). Until the extract is generated, the map
  falls back to a plain land/water style from Natural Earth (public domain).

## Consequences
- Zero per-load fees; basemap updates are a file swap.
- Tile endpoint needs the same licence/is_demo discipline as JSON endpoints:
  feature properties include `is_demo`.
