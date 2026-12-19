# Candidate dive sites

<!-- AI-generated (Claude) -->

Dive sites from other sources that may not be in OpenStreetMap yet. They are never added to OpenStreetMap or to `sites.geojson` automatically. Instead, each run of the daily job compares them with the extract, and lists the ones with no matching OpenStreetMap site in `todo.geojson` on the [`todo` branch](../../../tree/todo). [OSM-divespot](https://notionparallax.github.io/osm-divespot/) shows them as sites still to map, so that a diver who knows one can check it and add it. When it's mapped, it drops off the list at the next run.

## dive-sites.net

`dive-sites.net.json` is every site on [dive-sites.net](https://dive-sites.net) with a confidence of 5 or more: 8,605 sites. dive-sites.net is built from the dive logs uploaded to [divelogs.de](https://divelogs.de). Rainer of divelogs.de sent the file on 19 December 2026, with permission to use it as we like; see [subsurface/subsurface#4589](https://github.com/subsurface/subsurface/issues/4589). The file is kept as he sent it.

Each site has an `id`, a `name`, a position (`lat`, `lng`), a `confidence` and `aliases`, the other names divers have logged it under. The list only publishes the main name and up to five of the aliases.

## How a candidate counts as mapped

`scripts/match.py` decides. A candidate is mapped if:

- any OpenStreetMap dive site is within 250 m of it, whatever its name; or
- an OpenStreetMap dive site within 2 km has a similar name. Names are compared after folding case, accents and punctuation, so "Gordon's Bay" and "gordons bay" are the same. Any of the OpenStreetMap site's names count, including `alt_name`, `loc_name` and `name:<language>`. The candidate's own aliases only count if they match exactly, since they are often just a town or a region.

This gets some wrong. Where many sites are close together, a candidate can be hidden by a different site nearby. A site mapped a long way from where divers log it stays on the list.

## Leaving a candidate out

Some candidates should never be mapped: duplicates, sites that are closed, or positions that are simply wrong. Add the id to `skip.txt` with the reason, in a pull request.
