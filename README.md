# kiwi-tools (or How to get OpenStreetMap into your DVD in-car Navigation System)

## tl;dr

Releases of this repository currently contain a script that makes up-to-date Australian map DVDs for 2012 and older Toyota and Lexus cars. 

This is an advanced and risky process, and a ready-to-use DVD is intentionally not available, but if you want to "buy me a coffee" (below) maybe I'll be able to help you with your car or post you a DVD.

The simplified process requires you to have an ISO image of your factory disc, and combine it with the Release by running the included Python script (Windows/Mac/Linux) and then burning it to DVD-R blank media.

The ideas from this repository _may_ be extended to other similar cars or cars in different regions.

Please see a detailed introduction to this on my blog at https://blog.jking.id.au/posts/re-mapping-a-2010-prados-factory-nav-from-openstre/ .

## Technical details

Build your own map disc for a car's DVD navigation unit from open data. The disc uses the KIWI format
([KIWI-W Consortium](https://kiwi-w.org/), *Input for ISO Physical Storage Format*, V1.22, available from
[kiwi-w.org](https://kiwi-w.org/documents_eng.html); not redistributed here) and was developed for the Denso DVD unit
of a 2010 Toyota Land Cruiser Prado sold in Australia (factory disc 464210-2900). Map content comes only from open data:
[OpenStreetMap](https://www.openstreetmap.org/copyright) (ODbL), [G-NAF](https://data.gov.au/data/dataset/geocoded-national-address-file-g-naf)
addresses (CC BY 4.0) and [ABS](https://www.abs.gov.au/statistics/standards/australian-statistical-geography-standard-asgs-edition-3)
boundaries. The disc's *structure* (and the unit's own software, voice and symbols) comes from your own factory disc,
which you supply and which never leaves your computer.

> **Use at your own risk.** A disc the unit cannot read can leave it rebooting until you put the factory disc back.
> Always test a new disc parked, with the factory disc at hand ([car check](/docs/guide/burning.md#check-in-the-car)).

## What you need
- Your car's factory map DVD as an ISO image (`464210-2900 Aus 24 NZ 13.iso`, 5.1 GB). How to make it:
  [docs/guide/factory-disc.md](/docs/guide/factory-disc.md).
- A Mac (Apple silicon or Intel) or a Linux PC with 16 GB of memory and 20 GB of free disk.
- [uv](https://docs.astral.sh/uv/getting-started/installation/) and git. uv installs the right Python and packages for you.
- To put a map in the car: a DVD writer and blank DVD-R discs.

## Walkthroughs
1. **[Rebuild a published map](/docs/guide/rebuild-a-map.md)**: one command turns the pinned inputs into the published
   Australia disc and checks it against recorded checksums. Start here; it also proves your setup works.
2. **[Make a new map](/docs/guide/make-a-new-map.md)**: newer OpenStreetMap data, another area, or your own changes,
   through to a tested disc.
3. **[Burn and check a disc](/docs/guide/burning.md)**, and preview a build on your computer first with the
   [nav mock](/docs/guide/preview.md).
4. **[Share a map](/docs/guide/share-a-map.md)**: a release folder that others combine with their own factory disc
   image in one step, without the factory content ever being shared.

Where inputs and outputs go: [docs/guide/work-folder.md](/docs/guide/work-folder.md).
Every disc that has been in a car, with its results: [docs/DISC_LOG.md](/docs/DISC_LOG.md).

## More
- How the format works, as far as we have decoded it: [docs/format/](/docs/format) (start with
  [KIWI_format_map.md](/docs/format/KIWI_format_map.md); firmware limits in [KIWI_QUIRKS.md](/docs/format/KIWI_QUIRKS.md)).
- Changing the code: [AGENTS.md](/AGENTS.md).
- Data credits: © OpenStreetMap contributors (ODbL); G-NAF © Geoscape Australia (CC BY 4.0); ABS data © Commonwealth
  of Australia (CC BY 4.0). A disc built from these sources is a database under the ODbL: share it only together with
  these credits, and never share an image that still contains your factory disc's files.

## Tip jar
The tools and the maps are free and stay free. If a disc has been useful to you, a tip helps cover blank discs and
AI time.

[![Support on Ko-fi](https://ko-fi.com/img/githubbutton_sm.svg)](https://ko-fi.com/N8X52CCLML)
