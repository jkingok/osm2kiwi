# Preview a build on your computer (nav mock)

Before burning, you can look at every zoom level of a built disc in a browser. [scripts/make_mock.sh](/scripts/make_mock.sh)
renders the disc's map tiles into a folder next to a copy of the mock page, so each folder always shows the disc it
was made from:

```sh
cd ~/kiwi-work
kiwi-tools/scripts/make_mock.sh rebuild_disc2/display/ALLDATA.KWI WA_disc2      # -> mock/WA_disc2/, mock/latest
python3 -m http.server 8765                                                      # leave running
```
Open <http://127.0.0.1:8765/mock/latest/>. Tiles cover all of Australia at the wide scales and Perth at the street
scales (change with `TILE_BBOX` and `TILE_BBOX01`, as `west,south,east,north`).

The mock page itself (`src/preview/mock/nav_mock.html`) is not distributed, because it follows the screens of the
car's owner's manual. Without it, the script still renders the tiles (`mock/<name>/tiles/`), which you can open as
images.
