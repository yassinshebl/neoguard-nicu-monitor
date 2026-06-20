# NeoGuard — InfluxDB Delete & Reinitialize Guide

This guide explains how to wipe out the old/cluttered InfluxDB bucket (oxygen
fields, `risk_scores`, `apnea_events`, `alert_history`, `threshold_settings`,
etc. from the legacy `db_init_jana.py` seed) and bring up a clean bucket with
only the measurements NeoGuard actually reads and writes today.

**This is a destructive operation if you delete an existing bucket.** Deleting
a bucket permanently deletes all data inside it — there is no undo. Back up
anything you care about first (see "Optional: back up before deleting" below).

This can be done either on the server (where InfluxDB lives, per
`docs/server_deployment_log.md`) or remotely from any machine that can reach
the InfluxDB URL/token — `db_reset_clean_schema.py` does not assume InfluxDB
is local.

---

## Why a full bucket delete instead of a script-driven reset

`db_reset_clean_schema.py` (project root) deliberately does **not** delete or
modify existing data — it only writes seed points. Deleting whole
measurements safely from a script requires care (InfluxDB v2's delete API
only deletes by measurement/tag predicate over a time range, and cannot
remove an individual field like `oxygen_level` without deleting the whole
point). The simplest, least error-prone way to get a truly clean slate is to
delete the bucket itself in InfluxDB and recreate it — which is what this
guide walks through.

---

## Step 1 — Note your current settings before deleting anything

You'll need these to recreate the bucket identically. Find them in your
`.env` (do not paste real tokens anywhere outside your password manager):

| Setting | Where it's used |
|---|---|
| Organization (`INFLUX_ORG` / `INFLUXDB_ORG`) | Currently `NeoGuard` in all `.env.*` files |
| Bucket name (`INFLUX_BUCKET` / `INFLUXDB_BUCKET`) | Currently `sensor_data` |
| Retention policy | Check in the InfluxDB UI under the bucket's settings before deleting, if you've set one |

If you recreate the bucket with the **same** org/bucket name, you do **not**
need to change any `.env` file — the backend will just start writing to the
new, empty bucket.

---

## Step 2 — Optional: back up before deleting

If you want a backup of the current bucket before wiping it:

```bash
# On the machine running InfluxDB (or any machine with the influx CLI
# configured against your remote instance):
influx backup ./neoguard-influx-backup-$(date +%Y%m%d) \
  --org NeoGuard \
  --bucket sensor_data
```

This writes a local backup directory you can restore later with
`influx restore` if needed. Skip this if the data is just test/demo data you
don't need.

---

## Step 3 — Delete the bucket

### Option A — InfluxDB Web UI
1. Open the InfluxDB UI (`https://influxdb.<your-domain>` per
   `docs/server_deployment_log.md`, or `http://localhost:8086` locally).
2. Go to **Load Data → Buckets**.
3. Find the `sensor_data` bucket (or whatever you've named it) → click the
   trash/delete icon → confirm.

### Option B — `influx` CLI
```bash
influx bucket delete --name sensor_data --org NeoGuard
```

---

## Step 4 — Recreate the bucket

### Option A — InfluxDB Web UI
1. **Load Data → Buckets → Create Bucket**.
2. Name it exactly the same as before (e.g. `sensor_data`) so your existing
   `.env` files keep working unchanged.
3. Set a retention policy if you want one (NeoGuard does not require a
   specific retention period).

### Option B — `influx` CLI
```bash
influx bucket create --name sensor_data --org NeoGuard
```

> If you changed the bucket name, organization, or generated a brand-new
> API token, update `INFLUX_URL` / `INFLUX_TOKEN` / `INFLUX_ORG` /
> `INFLUX_BUCKET` (or the `INFLUXDB_*` aliases) in your `.env` files on
> **both** the Pi and the server — never commit the real token to git.

---

## Step 5 — Seed the clean schema

From the project root (`neoguard-nicu-monitor (updated) (last)`), with your
`.env` pointing at the (now empty) bucket:

```bash
python db_reset_clean_schema.py
```

This writes one representative point per measurement NeoGuard actually uses
(`patient_info`, `physiological_vitals`, `incubator_environment`,
`camera_respiration`, `apnea_detection_events`, `apnea_predictions`,
`sepsis_predictions`, `system_events`, `system_status`), so each field gets
its correct data type established from the very first write — see the
script's own docstring (`db_reset_clean_schema.py`) for the exact field list
and why a couple of measurement names intentionally differ from earlier
written specs (it follows what the backend code actually reads/writes,
documented inline).

Do **not** run the old `db_init_jana.py` afterwards — it reseeds the legacy
measurements you just got rid of (`oxygen_level`, `risk_scores`,
`apnea_events`, `alert_history`, `threshold_settings`).

---

## Step 6 — Verify

```bash
# Confirm the backend can read the new bucket
curl http://127.0.0.1:8000/api/health

# Confirm patients/system status come back without errors
curl http://127.0.0.1:8000/api/patients
curl http://127.0.0.1:8000/api/system/status
```

In the InfluxDB UI, **Load Data → Buckets → sensor_data → Explore** should
show exactly the 9 measurements listed in Step 5 — nothing else.

Once the Pi's sensor writer, camera respiration service, and control loop
are running, real data will overwrite the placeholder seed values within a
few seconds.

---

## Note: Committee demo data

Committee Demo Mode seeds raw timelines tagged `source=committee_demo` (and
`test_mode=true` / `test_type=ml_timeline`) — see
[`committee_demo_mode.md`](committee_demo_mode.md). This data is **already isolated**
from live readings: live latest/window queries exclude it, so it does not pollute the
dashboard or live ML and usually needs no cleanup. If you do want to remove it, you
can filter on those tags in the InfluxDB UI/Explore, or simply delete and recreate the
bucket as described above. (The seeder is raw-only — it never writes predictions or
detection events.)

---

## Related docs

- [`docs/run_raspberry_pi.md`](run_raspberry_pi.md) — full Pi hardware deployment
- [`docs/run_local.md`](run_local.md) — local development setup (InfluxDB on your own machine)
- [`docs/server_deployment_log.md`](server_deployment_log.md) — how InfluxDB is actually deployed on the production server
- [`db_reset_clean_schema.py`](../db_reset_clean_schema.py) — the seed script itself, with the full measurement/field list in its docstring
