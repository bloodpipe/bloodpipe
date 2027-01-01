# Derived inputs for `serve`'s History Server captures

Written by `tests/serve/capture_extra.py` (001c task T004) from the committed FX1 4.1.4 plain capture, whose source, licence and SHA-256 are in `fixtures/spark/MANIFEST.json`. Synthetic content only; each file is the input of a capture under `tests/serve/shs/`.

| File | Source and transformation | Bytes | SHA-256 |
| --- | --- | --- | --- |
| `attempts/local-1798569272368_1` | FX1 4.1.4 plain capture (`fixtures/spark/4.1.4/plain/events/local-1798569272368`, fixtures/spark/MANIFEST.json): application start's `App Attempt ID` set to 1, nothing else changed. | 2359103 | `0cce1681b682a61bf00d3b79dd3ee2999c82190007acb51d5931726d0fba55c2` |
| `attempts/local-1798569272368_2` | FX1 4.1.4 plain capture (`fixtures/spark/4.1.4/plain/events/local-1798569272368`, fixtures/spark/MANIFEST.json): application start's `App Attempt ID` set to 2, nothing else changed. | 2359103 | `41decdc3e990779af5bd83052e9f95cbc2d1356de2f545820dac617837063180` |
| `environment-8192/local-1798569900001` | FX1 4.1.4 plain capture: its log start, resource profile, environment (Spark properties reduced to the application name and one `spark.bloodpipe.padding` property padded with `x` so that the History Server's `/environment` body is 8192 bytes, other property maps emptied), application start (App ID `local-1798569900001`) and application end. | 8274 | `897b70241142e1ea767debafd67fcc1aff3012fd5f2e35071a932966d7d8bb69` |
| `environment-8193/local-1798569900002` | FX1 4.1.4 plain capture: its log start, resource profile, environment (Spark properties reduced to the application name and one `spark.bloodpipe.padding` property padded with `x` so that the History Server's `/environment` body is 8193 bytes, other property maps emptied), application start (App ID `local-1798569900002`) and application end. | 8275 | `969b66488c65fa4276d925d044019d2eb2f29ba832ef96401c5840171cadff92` |
