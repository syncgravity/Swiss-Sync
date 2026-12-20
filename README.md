# Swiss-Sync

A small, self-contained ephemeris worker built on the
[Swiss Ephemeris](https://www.astro.com/swisseph/swephinfo_e.htm). It fetches a
pinned upstream release, verifies every file by hash, compiles it locally and
answers one JSON query per line. It needs no network at run time and has no
fallback: if the verified files or the native library are not what the manifest
says, it refuses to answer.

## Quick start

Requires Python 3.10 or later, a C compiler and `make` (on macOS, the Xcode command line tools). Builds on Linux and macOS.

```bash
git clone https://github.com/syncgravity/Swiss-Sync.git SwissSync && cd SwissSync
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt          # pyerfa and numpy, pinned
python swiss-fetch.py data               # pinned Swiss source and 1800–2399 files, hash-verified
python swiss-build.py data               # compiles the shared library (libswe.so, or libswe.dylib on macOS)
python tests/test_worker.py data         # the standalone check

echo '{"id":1,"epoch_ms":1797724800000,"observer":{"latitude":41.31,"longitude":-105.59}}' \
  | python -u swiss-worker.py data sky
```

The fetched source, ephemeris files and the compiled library stay in `data/`,
which is not committed.

## Protocol

The worker is started as `python -u swiss-worker.py <data directory> <mode>`.

1. It prints one readiness line: `{"ready": true, "manifest_digest", "profile_digest", "native_version"}`,
   or `{"ready": false, "error"}` and exits if the files or the library are not
   what the manifest pins.
2. Each query is one line: `{"id": <integer>, "epoch_ms": <Unix milliseconds>}`.
   In `sky` mode it may add `"observer": {"latitude": <deg>, "longitude": <deg east>}`.
3. Each answer is one line: `{"id", "result"}` or `{"id", "error"}`. Errors are
   `UNSUPPORTED_EPOCH`, `INVALID_QUERY`, `SWISS_TIME_MISMATCH`,
   `SWISS_FILES_CHANGED`, `SWISS_BACKEND_REJECTED` or `SWISS_CALCULATION_FAILED`.

A `sky` result holds:

| Field | Content |
|---|---|
| `chart.bodies` | Sun, Moon, Mercury to Pluto, Chiron, `MeanNode`, `TrueNode`: tropical longitude, latitude, declination and daily motion, apparent and geocentric |
| `chart.timescale` | `UTC` from 1972 to 2030, otherwise `UT1` |
| `methods` | How each body was calculated, and its distance in AU |
| `ayanamsa` | Degrees for `lahiri`, `raman`, `krishnamurti` and `fagan-bradley` at that instant, including nutation; subtract from a tropical longitude for the sidereal one |
| `observer` | `null`, or for the given place: `angles` (Ascendant, Midheaven), `moon` (topocentric longitude and latitude, azimuth from north, true altitude), `moonrise_ms`, `moonset_ms` |
| `manifest_digest`, `profile_digest` | What produced the answer |

Signs, nakshatras, houses, phases and any reading of a chart are left to the
caller.

## Profiles

The second argument selects a profile. Each profile file states its frame,
corrections, date range and limits, and its digest is returned with every answer.

| Mode | File | What it returns |
|---|---|---|
| `geometric` | `swiss-profile.json` | Geometric ICRF states and mean ecliptic coordinates, 2000 to mid-2027 |
| `apparent` | `swiss-apparent-profile.json` | Geocentric apparent positions and both lunar nodes, 2000 to mid-2027 |
| `sky` | `swiss-sky-profile.json` | The apparent positions for 1900–2100, the ayanamsa of the date for four sidereal frames, and, with an optional `observer`, the Ascendant, Midheaven, the Moon as seen from that place and the next moonrise and moonset |

Time handling in the `sky` profile is deliberate: from 1972 to 2030 UTC is
converted with ERFA and cross-checked against Swiss; outside that span the
instant is treated as Universal Time and the result says `UT1`.

## Used by Tao

The Tao timepiece runs this worker as a separate process and reads its
answers; none of this code is part of Tao. Tao finds a checkout through
`QUALION_SWISS_SYNC_DIR` (by default a `SwissSync` or `Swiss-Sync` folder beside
its own) and the build through `QUALION_AION_SWISS_DATA_DIR`.

## What has been checked

- `tests/test_worker.py` compares the Ascendant and Midheaven with an
  independent derivation from ERFA, checks Lahiri against its defining value,
  a New Moon, a widely published chart, the observed Moon, and the refusals.
- `validation/` holds records from comparisons with NASA/JPL Horizons made by
  the Tao test suite for the `geometric` and `apparent` profiles. They are
  evidence for those two profiles, not for anything observer-dependent.

Not covered: aspects, house systems other than whole-sign angles, altitude
above sea level, and any astrological interpretation.

## Licence

Swiss Ephemeris is offered by Astrodienst under the GNU Affero General Public
License or a paid professional licence. This repository uses it under the AGPL,
and its own files are offered under the AGPL version 3 (see `LICENSE`).
`swiss-fetch.py` downloads the upstream licence notices with the source and
they stay beside the build. If you run a modified version as a network
service, the AGPL asks you to offer its source to the users of that service.

---

# C++ bindings

*Earlier notes for a Node addon binding. The source for it is not yet in this repository; the worker above does not depend on it.*

This repository contains C++ bindings for the ![Swiss Ephemeris](https://www.astro.com/swisseph/swephinfo_e.htm), a high precision ephemeris based upon the DExxx ephemerides ![NASA's JPL](https://ssd.jpl.nasa.gov/orbits.html).


## Installation

In order to run this code, the ![Swiss Ephemeris code](https://github.com/aloistr/swisseph) must first be obtained and placed in `src/ephm` with the corresponding ![ephemeride files](https://github.com/aloistr/swisseph/tree/master/ephe) in `src/ephm/ephe`. Please visit ![their website](https://www.astro.com/swisseph/sweph_e.htm) for more information.

### Build Requirements

The following instructions are for installing NodeJS and building the ephemeris-server addon on in Ubuntu 22.04:

First, install NVM:
```bash
curl -o- https://raw.githubusercontent.com/nvm-sh/nvm/v0.39.3/install.sh | bash
```

Then follow the instructions to update `~/.bashrc` by adding the following:
```bash
export NVM_DIR="$HOME/.nvm"
[ -s "$NVM_DIR/nvm.sh" ] && \. "$NVM_DIR/nvm.sh"  # This loads nvm
[ -s "$NVM_DIR/bash_completion" ] && \. "$NVM_DIR/bash_completion"  # This loads nvm bash_completion
```

Reload `~/.bashrc` and verify the nvm installation:
```bash
source ~/.bashrc
nvm --version
```

This should return `0.39.3`, after which the latest NodeJS may be installed (at the time of writing, latest is v20.9.0):
```bash
nvm install --lts
```

Next, install the necessary C++ libraries first by installing the `build-essential` package to get the GCC make tools:
```bash
sudo apt-get install build-essential
```

Then create a `lib` directory and download and unpack the ![Boost library](https://www.boost.org/doc/libs/1_83_0/more/getting_started/unix-variants.html) into that folder:
```bash
mkdir ./lib && cd lib
wget https://boostorg.jfrog.io/artifactory/main/release/1.82.0/source/boost_1_82_0.tar.bz2
tar --bzip2 -xf boost_1_82_0.tar.bz2
```

Finally, update the paths of `binding.gyp` to ensure the correct base path is given, then install the node package:
```bash
npm install
```

Verify the installation was successful:
```bash
node test.js
```

You should see the following information printed to terminal (console output):
```
date: 01 January 2023 at 0:00 Universal time, jd=2459945.5
planet          longitude       latitude        distance        speed long.
       Sun      280.2838870     -0.0000616       0.9833367       1.0190288
      Moon       33.6479912     -0.7212078       0.0026042      12.7204013
   Mercury      293.7019368      0.8658190       0.7491323      -0.5080338
     Venus      297.3826285     -1.3812102       1.6075162       1.2525753
      Mars       69.0657735      2.8138554       0.6384187      -0.1597034
   Jupiter        1.1929697     -1.2868636       5.0103898       0.1206121
    Saturn      322.4188522     -1.2434139      10.5424836       0.0997630
    Uranus       45.1476005     -0.3568837      19.0913848      -0.0185023
   Neptune      352.8706151     -1.1867884      30.1920990       0.0159213
     Pluto      297.6578268     -2.2520770      35.6138296       0.0315590
 mean Node       40.2035723      0.0000000       0.0025696      -0.0529535
 true Node       41.7529580      0.0000000       0.0026228       0.0115354
mean Apogee     119.1516781      5.0504678       0.0027106       0.1120195
osc. Apogee      97.2308406      4.2072760       0.0026919       2.3857261
    Chiron       11.9690465      1.7650291      18.7595102       0.0079181
01.01.2023
```
