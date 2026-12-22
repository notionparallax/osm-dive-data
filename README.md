# OSM dive data

<!-- AI-generated (Claude) -->

A daily extract of the dive sites in [OpenStreetMap](https://www.openstreetmap.org), published as a single GeoJSON file in git. It was built for the [Subsurface](https://subsurface-divelog.org) dive log, as proposed in [subsurface/subsurface#4589](https://github.com/subsurface/subsurface/issues/4589), but any program can read it.

- **The data** is `sites.geojson` on the [`data` branch](../../tree/data).
- **The map** at this repository's GitHub Pages site shows every site, for checking the data.
- **Adding or correcting a site** happens in OpenStreetMap itself, not here. Changes arrive in the next daily update.
- **Sites still to map** are dive sites from other sources, such as dive-sites.net, with no match in OpenStreetMap yet. They are `todo.geojson` on the [`todo` branch](../../tree/todo), never in `sites.geojson`. See [candidates](candidates/README.md).

## The file

`sites.geojson` is a standard GeoJSON FeatureCollection, so any GeoJSON reader can open it. It is written with one feature per line, sorted by id, so a change to one site changes one line, and a `git pull` fetches very little.

```json
{"type":"Feature","id":"node/429831145","geometry":{"type":"Point","coordinates":[151.324035,-33.718088]},"properties":{"tags":{"name":"SS Duckenfield","scuba_diving:depth":"23.5m","scuba_diving:type":"wreck","sport":"scuba_diving"},"version":4,"timestamp":"2023-04-02T09:11:00Z"}}
```

- `id` is the OpenStreetMap element, such as `node/429831145`, and links to `https://www.openstreetmap.org/node/429831145`.
- `geometry` is a point. Ways and relations use their centre.
- `properties.tags` holds every OpenStreetMap tag on the element, unchanged.
- `version` and `timestamp` are the element's latest OpenStreetMap edit.

The file's first line also carries its short name (`source`, here `osm`, which starts the links Subsurface keeps to its sites), its name (`name`, which Subsurface shows for a source the user hasn't named), the attribution, the licence, the time of the OpenStreetMap data (`osm_base`), and the number of sites (`count`).

## What counts as a dive site

The daily job asks OpenStreetMap's [Overpass API](https://wiki.openstreetmap.org/wiki/Overpass_API) for everything tagged with `scuba_diving:divespot`, or with `scuba_diving` among its `sport` values. Then:

- anything with `scuba_diving:divespot` is kept, unless the value is `no`, even if it is also a business;
- anything else is kept unless it looks like a business: a shop, club, office, school, hotel, resort or dive centre by its tags; a building that is not a pool or aquarium; or a name such as "X Dive Center", "X Divers", "Club de plongée X" or "Tauchbasis X". Tags that describe the water (`natural`, `historic`, depth, entry, type) and site-like names ("Shore Dive", "Hausriff") keep it in.

If a real dive site is left out by these rules, tag it `scuba_diving:divespot=yes` in OpenStreetMap and it comes back on the next run.

See [the tag's wiki page](https://wiki.openstreetmap.org/wiki/Tag:sport%3Dscuba_diving) for how dive sites are tagged.

## How it updates

A GitHub Actions job runs once a day. It runs the tests, fetches the sites, and commits to the `data` branch only if something changed. It refuses to commit if the number of sites drops by more than 5% or 200, since that is more likely a fault than real news. A maintainer can override that from the Actions tab with the `force` option.

After that, the job lists the candidate sites that still aren't in OpenStreetMap, and commits the list to the `todo` branch, again only if it changed.

### Running it by hand

Open the [Actions tab](../../actions), choose **Update dive sites**, and click **Run workflow**. From a terminal in a clone of this repository, the [GitHub CLI](https://cli.github.com) does the same:

```sh
gh workflow run update.yml
```

If a run is refused because the site count dropped sharply, check that the drop is real, for example by looking at the area in OpenStreetMap. Then run it again with the safety check switched off. In the Actions tab, tick **Skip the check that refuses large drops in the site count** before clicking **Run workflow**. From a terminal:

```sh
gh workflow run update.yml -f force=true
```

The scheduled daily run never skips the check.

### Running it locally

To run it locally, with Python 3.10 or newer and nothing else to install:

```sh
python -m unittest discover tests
python scripts/update.py --out out/sites.geojson
python scripts/match.py --sites out/sites.geojson --candidates candidates/dive-sites.net.json --skip candidates/skip.txt --out out/todo.geojson
```

To view the map locally, serve the repository root and open `docs/index.html?data=../out/sites.geojson`:

```sh
python -m http.server
```

## Licences

The data is © OpenStreetMap contributors, available under the [Open Database License](https://opendatacommons.org/licenses/odbl/1-0/). Anyone using it must credit OpenStreetMap and keep derived databases under the same licence.

The candidate sites in `candidates/`, and the `todo.geojson` built from them, come from dive-sites.net and are used with its owner's permission. They are not OpenStreetMap data.

The code in this repository is under the GNU General Public License version 2, the same as Subsurface.
