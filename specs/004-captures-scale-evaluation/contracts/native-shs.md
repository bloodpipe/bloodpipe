# Contract: the native History Server

This contract fixes how the History Server is installed, configured, launched and measured for the published comparison (accepted change of 31 December 2026; spec SHC-01 to SHC-06; research R40 to R42).

## Install

To install, a maintainer runs the opt-in fetch, which uses the network:

```sh
python3 -I bench/shs-native/fetch.py fetch          # verify against lock.json, then extract
python3 -I bench/shs-native/fetch.py verify         # offline re-check of the extracted trees
python3 -I bench/shs-native/fetch.py lock           # maintainers only: write lock.json for review
```

`fetch` refuses to extract when any of these differs from `lock.json`:

| Item | Source | Check |
| --- | --- | --- |
| `spark-4.1.4-bin-hadoop3.tgz` | `https://archive.apache.org/dist/spark/spark-4.1.4/` | SHA-512 equals the lock and Apache's `.sha512`; `gpg --verify` of the `.asc` succeeds with a temporary keyring holding only Spark's `KEYS`, and the signing key's fingerprint equals the lock. |
| Temurin 21.0.12.1, `mac-aarch64` or `linux-x64` JDK archive | Adoptium's GitHub release assets for that tag | SHA-256 equals the lock and the asset's `.sha256.txt`. |

Extraction goes to a new, empty `bench/.out/shs-native/<platform>/` directory, refusing absolute paths, `..`, and links leaving the tree. `BLOODPIPE_OFFLINE=1` makes `fetch` refuse to touch the network.

## Configuration

Every run uses exactly this configuration; `results.json` records it with the JVM argument vector:

| Setting | Value |
| --- | --- |
| `SPARK_DAEMON_MEMORY` | `2g` (sets `-Xmx2g`); default G1. The evaluation's `shs` arm uses `4g` so every eval input loads (R50). |
| `spark.history.fs.logDirectory` | `file:` URI of a fresh directory holding only the hard-linked log. |
| `spark.history.fs.update.interval` | `1s`. |
| `spark.history.retainedApplications` | `50`. |
| `spark.history.fs.cleaner.enabled` | `false`. |
| Replay threads | Default. |
| Store | In memory; configuration `disk` sets `spark.history.store.path` to a fresh directory, used only after an in-memory failure (SHC-06). |
| `spark.local.dir` | A fresh directory per run. |
| `spark.history.ui.port` | A free port chosen per run. |
| `SPARK_LOCAL_IP` | `127.0.0.1`. |
| `SPARK_CONF_DIR` | A fresh directory holding `spark-defaults.conf` with the properties above. |
| `TZ` | `UTC`. |
| Niceness | 0, as for the Bloodpipe arms. |

## Launch

The harness runs the lock's `command` for the platform directly, with `/usr/bin/time -l` (macOS) or `/usr/bin/time -v` (Linux) in front, in its own process group, in the foreground. Before Q04, it checks with `lsof -nP -iTCP -sTCP:LISTEN -a -p PID` that every listener is on `127.0.0.1` or `::1`, and stops the run with `non_loopback_listener` otherwise. Only the listener addresses and ports are recorded, never `lsof`'s raw text (which carries the user name).

## Private values

Running natively exposes values a container hid. Before anything is written to `results.json`, `scrub()` in `bench/run.py` replaces the OS user name, the host name (short and fully qualified, and on runners the `runner` user and `fv-az*` names), the home directory, the repository path and the temporary directories with fixed placeholders, in the JVM command line, the configuration and every log tail. `bench/run_tests.py` checks this with a log tail and command line holding each value.

## Measurement

From `Popen` on the harness's monotonic clock:

| Figure | Definition |
| --- | --- |
| `listed_s` | First 200 response to `/api/v1/applications` listing the application, polled every 50 ms. |
| `first_answer_s` | Q04 answered, validated. |
| `all_answers_s` | Q01 to Q10 answered, validated. |
| `warm_ms[query]` | Per request over ten passes after the first answers. |
| `jvm_peak_rss_bytes` | From `/usr/bin/time`, normalised to bytes. |
| `tree_peak_rss_bytes` | Maximum over 250 ms samples of the process group's summed RSS. |

The server is stopped with SIGTERM after the warm passes; a server that has not exited after 30 seconds is killed, and the run records it.

## Order

In the final session, the memory-store cell runs interleaved with Bloodpipe `api` on the same case and variant ([stopping-rule.md](./stopping-rule.md)): the History Server's first run, `api`'s first run, then warm pairs in alternating order. Every repetition is still a cold start as above, started after the previous one, of either arm, has finished; the order between arms changes no step of this contract.

## Failure

HTTP 500 on any query under the application, a server exit before the answers, or a validation failure ends the run as failed, keeping the last 4,000 bytes of the server's log after `scrub()`. An in-memory failure on the first run is followed by the same case and variant under configuration `disk`, reported as a separate configuration.
