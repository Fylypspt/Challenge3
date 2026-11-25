# How much data the Raspberry Pi can store

Measured on 25 November 2026 with `tools/measure_storage.py`.

## Short answer

A 32 GB SD card is more than enough. With our 2 machines the database grows by about 85 MB per year. With 10 machines the card would last about 24 years. Space is not the problem. The risk is that SD cards wear out from constant writing, see [What this means](#what-this-means).

## What gets stored

Every machine sends one status message per second. FastAPI saves each one as a row in the `readings` table. Every night at 03:00 the cleanup turns rows older than 7 days into one row per minute per state in `readings_minute`. So the database has two parts:

| Part | Table | Size over time |
|---|---|---|
| Last 7 days, one row per second | `readings` | Stays the same: new days come in, old days go out |
| Everything older, one row per minute per state | `readings_minute` | Grows every day |

## How it was measured

The script makes a new, empty database in a temporary folder with the same `schema.sql` as the real one. It fills it with one day of simulated data and measures the file after every step. The real database is only read, never changed.

Run it from the backend folder:

```bash
python -m tools.measure_storage
```

The steps:

1. Make an empty database and measure the file.
2. Add one full day (24 hours) of per second rows for both machines. That is 2 × 86,400 = 172,800 rows. Measure again.
3. Add the same day as per minute rows, the way the nightly cleanup stores it. Measure again.
4. Divide the growth by the number of rows to get the bytes per row, then multiply up to days and years.

Before each measurement the script runs `PRAGMA wal_checkpoint(TRUNCATE)`. SQLite first writes new rows to a separate `-wal` file, and this moves them into the database file so the file size is correct.

## Results

| Step | Rows added | Database file | Growth |
|---|---|---|---|
| 1. Empty database | 0 | 65,536 bytes | |
| 2. One day per second | 172,800 | 31,051,776 bytes | +29.6 MB, **179 bytes per row** |
| 3. One day per minute | 3,778 | 31,539,200 bytes | +0.5 MB, **129 bytes per row** |

179 bytes per row includes the row itself and the two indexes that make the dashboard fast. There are more than 1,440 minute rows per machine per day, because a minute in which the machine changed state gets one row per state.

Per machine, sending every second, 24 hours a day:

| | Size |
|---|---|
| Per second data, 1 day | 14.8 MB |
| Per second data, the 7 days we keep | 103.4 MB (stays the same) |
| Per minute data, 1 day | 0.23 MB |
| Per minute data, 1 year | 84.8 MB (keeps growing) |

## Calculation for the SD card

Usable space: (32 GB card − 6 GB for Raspberry Pi OS and software) × 80% = 20.8 GB. The 20% stays free because a full SD card gets slow and wears faster.

| Machines | After 1 year | After 5 years | Card full after |
|---|---|---|---|
| 2 | 377 MB | 1,055 MB | 124 years |
| 10 | 1,883 MB | 5,276 MB | 24 years |
| 50 | 9,413 MB | 26,380 MB | 4 years |

How the 2 machines row is calculated:

- Fixed part: 14.8 MB × 7 days × 2 machines = 207 MB
- Growth per year: 84.8 MB × 2 machines = 170 MB
- After 1 year: 207 + 170 = 377 MB
- Card full: (20.8 GB − 207 MB) ÷ 170 MB per year = 124 years

This is a worst case: the real factory is closed on Sundays and some Saturdays, and then the machines send nothing.

## Check against a bigger test

To check that the numbers add up, I filled a test database with 90 days of history using `python -m simulator.history`. That made 1,036,029 per second rows and 219,522 per minute rows. With the bytes per row from above:

1,036,029 × 179 + 219,522 × 129 = 213.8 MB

The real file was 215.2 MB, so the measurement is less than 1% off.

## What this means

- **Space is fine.** Even 10 machines fit for decades on a 32 GB card.
- **Wear is the real risk.** The database writes every second, all day. Cheap SD cards can wear out or break when the power cuts out during a write.
- **Options to compare:**

| Option | Cost | Pros | Cons |
|---|---|---|---|
| SD card plus a nightly backup to a USB stick or another computer | Low | Simple, nothing new to learn | The SD card can still break, and data since the last backup is lost |
| USB SSD as the main disk of the Raspberry Pi | About €30 to €50 | Lasts much longer and is faster | One more part to buy and set up |
| Copy the data to a cloud database as well | Free to low | Data is safe outside the factory, and others can see it from anywhere | Needs internet, and the data leaves the building |

## Check it on the Raspberry Pi itself

Run these on the Raspberry Pi to see the real numbers there.

Free space on the SD card:

```bash
df -h /
```

Size of the database:

```bash
ls -lh ~/Challenge3/backend/greenfactory.db*
```

Same measurement as above, on the Raspberry Pi:

```bash
cd ~/Challenge3/backend && source .venv/bin/activate && python -m tools.measure_storage
```
