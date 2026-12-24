# xerscope, local Docker test

The app alone, to try on one machine. It answers on that machine only and has no route to the LAN or the Internet.
The full repository is the `main` branch.

```bash
docker compose up -d --build     # the first build downloads its packages: Internet needed once
```

Open <http://localhost:8501> in a browser of the same machine, then **Files** in the sidebar.

| Folder | Put there |
|---|---|
| `exports/` | your weekly `.xer` files, read-only for the app |
| `standards/` | your own standards (`.toml`), optional |
| `lexicon/` | your trade words for the Ask fields, optional |

No file at hand? Eight demo updates:

```bash
docker run --rm --network none --user "$(id -u):$(id -g)" -v "$PWD/exports:/out" xerscope:latest sample --out /out
```

A page that stops while a long series loads: the container is held to 2 GB of memory, about 1 GB per 40 MB export.
Give it more, for example 8 GB, with `XERSCOPE_MEM_LIMIT=8g docker compose up -d`.

Stop: `docker compose down`. Nothing is kept but your own folders.

Without Internet on the test machine: build elsewhere, `docker save xerscope:latest -o xerscope.tar`, copy the file,
then `docker load -i xerscope.tar` and `docker compose up -d` without `--build`.
