# History Server captures for `serve`

Every file in this directory is a capture from the pinned Spark History Server
4.1.4 (FX1's image, `apache/spark@sha256:847f91f8bb2f28d632064dfe632d423020f8fd60b27c7704c0e5bf5b0c6432c7`),
taken in one container with `--network none` and no published port. These
files are test oracles for `serve` (slice 001c, research R9). They change only
by recapture from the pinned server; never edit one by hand and never produce
one from Bloodpipe, the spike or `proto/`.

| File | Source | Contents |
| --- | --- | --- |
| `heads.shs.txt` | Spike SP1, `spikes/serve/shs/capture.sh`, copied unchanged. | Response heads, body sizes and connection outcomes for the SP1 wire cases. |
| `extra.shs.txt` | `tests/serve/capture_extra.py` (task T004). | The wire cases the SP1 capture and the goldens lack: oversized heads, unknown versions, malformed lines, request bodies, the 8,192-byte boundary and paths outside `/api/v1`. |
| `attempts/` | `tests/serve/capture_extra.py` (task T004). | The answers for a two-attempt pair derived from the FX1 4.1.4 plain capture, in the goldens' layout. |
