# SOLARIS-ELG on Portainer (Docker Standalone)

SOLARIS-ELG is an independent stack. It uses port **8091** on the host (configurable with
`ELG_PORT`), its own volume **`solaris-elg-data`** and its own network **`solaris-elg-net`**,
so it can run next to SOLARIS (port 8090) or on a host without it.

## 1. Import the image

1. Copy `solaris-elg-<version>.tar` to the machine with the browser.
2. Optional: check the checksum against `SHA256SUMS`, for example
   `sha256sum -c SHA256SUMS` or `certutil -hashfile solaris-elg-0.2.1.tar SHA256` on Windows.
3. Portainer → **Images** → **Import** → choose the `.tar` → **Upload**.
   The image appears as `solaris-elg:<version>`.

## 2. Create the stack

Portainer → **Stacks** → **Add stack** → name `solaris-elg` → **Web editor**, then paste
`docker-compose.portainer.yml` from this folder. Optional environment variables:

| Variable | Default | Meaning |
|---|---|---|
| `ELG_PORT` | 8091 | host port |
| `ELG_MAX_WORKERS` | 2 | CPU cores used by computations |
| `ELG_CPUS` | 2 | hard CPU limit of the container |
| `ELG_MEM_LIMIT` | 2g | memory limit |
| `TZ` | UTC | time zone of the logs |

**Deploy the stack**, then open `http://<host>:8091`. The first page shows an empty state:
nothing is downloaded until you press **Run Quick**.

The stack never pulls the image from a registry (`pull_policy: never`). If Portainer reports that
the image is missing, import it first (step 1).

## 3. Network and disk

Outbound HTTPS is needed only for downloads, to:
- `irsa.ipac.caltech.edu` (ZTF, WISE/NEOWISE, Gaia DR3 copy);
- `gea.esac.esa.int` (Gaia; optional, used when available);
- `api.github.com` and `raw.githubusercontent.com` (hypothesis source audit).

No account or key is required. Version 0.1.0 needs about 5 MB on the volume for the three
targets. Without internet the stored data can be viewed and the analysis re-run (Experiment
Center → *Rebuild tables from local data*).

## 4. Backup

The volume holds everything: the database, raw archive files (read-only), tables, results.

```bash
docker run --rm -v solaris-elg-data:/data -v "$PWD":/backup alpine \
  tar czf /backup/solaris-elg-data-$(date +%Y%m%d).tgz -C /data .
```

Restore into an empty volume with `tar xzf` the same way, with the stack stopped. The
application also copies the database to `/data/backups` before every schema migration.

## 5. Update

1. Import the new `.tar` (step 1); the old image stays.
2. Stacks → `solaris-elg` → **Editor**: change `image: solaris-elg:<old>` to the new
   version → **Update the stack**. The volume is kept; the database is migrated automatically
   after a backup copy.

## 6. Roll back

Change the image tag back to the previous version and update the stack. If the newer version
migrated the database, the older one refuses to start with a "schema is newer" message. In that
case, stop the stack and copy the backup made before the migration
(`/data/backups/elg-<time>-before-v<N>.sqlite`) over `/data/elg.sqlite`, for example with a
temporary container that mounts the volume. Then start the stack again.

## 7. Remove

Delete the stack. The volume `solaris-elg-data` stays until you delete it in **Volumes**.
