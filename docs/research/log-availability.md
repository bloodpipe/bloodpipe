# Log availability survey

**Task U2 · Desk survey of public vendor documentation · Researched 29 December 2026**

This survey records how an engineer obtains a Spark listener event log on each platform Bloodpipe might serve, and what they get when no event log exists. It replaces the practitioner interviews removed by the accepted change of 29 December 2026 in `docs/brief.md`. It relies on public vendor documentation. Where only a community or third-party source was found, the text says so. Anything not confirmed by a source is marked **unconfirmed**.

Citations are numbered under [Citations](#citations). Each records the page's own published or updated date where it shows one, and the access date.

## Summary

The table lists, for each platform, whether a Spark event log exists, how a user exports it, the default format, retention, and the fallback when there is no event log:

| Platform | Event log? | How a user gets it | Default format | Retention | If no event log |
|---|---|---|---|---|---|
| Local `spark-submit` | Yes, opt-in | `spark.eventLog.enabled=true`; files under `spark.eventLog.dir` (default `file:///tmp/spark-events`) | Spark 4.x: Zstandard, rolling 128 MB. Spark 3.5: plain, single file | Until the user deletes it | Live UI only while the driver runs |
| Self-managed Spark on YARN or standalone | Yes, opt-in | As above, usually to HDFS or object storage; History Server `/api/v1/applications/<id>/logs` returns a ZIP | As above, per Spark version | Unlimited unless the History Server cleaner is on (off by default, 7 days when on) | Nothing durable |
| Spark on Kubernetes (Kubeflow spark-operator) | Yes, opt-in | `spec.sparkConf` with `spark.eventLog.*` to S3, HDFS or a shared volume. The operator ships no History Server | As above, per Spark image version | Whatever the user's storage keeps | Nothing durable; driver pod logs only |
| Databricks classic (all-purpose and job compute) | Yes, always written internally; raw files only with compute log delivery | `cluster_log_conf` to a volume, DBFS or S3; files under `<dest>/<cluster-id>/eventlog/` | Vendor rollover: a current plain file plus rotated `.gz` files, archived hourly (naming from community source) | Delivered files: user-managed. Spark UI of a terminated compute: until the compute is deleted, 30 days after termination | Spark UI tab in the workspace; no raw export without log delivery |
| Databricks with Photon (classic) | Yes, same as classic | Same as classic | Same as classic | Same as classic | Same as classic. Whether Photon task metrics match Apache Spark semantics is **unconfirmed** |
| Databricks serverless (notebooks, jobs, pipelines) | **No** | Not available: "Spark logs are not available". Serverless log delivery (Beta) ships stdout and stderr only | Not applicable | Not applicable | Query profile in the UI; Query History API metrics. Query profile download is not available for serverless notebooks and jobs |
| Databricks SQL warehouses | **No** user-accessible event log | Not available | Not applicable | Not applicable | Query profile JSON, downloadable from the UI only; Query History API metrics |
| Amazon EMR on EC2 | Yes, on by default | HDFS `/var/log/spark/apps` on the cluster; download from the on-cluster or persistent History Server; or set `spark.eventLog.dir` to S3 (this disables the persistent UI) | Plain single file per application (evidence: AWS example listing; EMR overrides **unconfirmed**) | Persistent UI: 30 days. On-cluster History Server: one week, while the cluster runs. HDFS copy dies with the cluster | Persistent UI only |
| Amazon EMR Serverless | Yes, on by default | `monitoringConfiguration.s3MonitoringConfiguration.logUri`; files under `<logUri>/applications/<app>/jobs/<job>/sparklogs/` | **Unconfirmed**. EMR Serverless rotates the local event log; AWS says the S3 upload is unaffected | Managed storage: 30 days. S3: user-managed | Spark History Server in EMR Studio for 30 days if managed storage is left on |
| Amazon EMR on EKS | Yes, for the persistent UI | `emr-containers-defaults` property `logging.eventLog.dir=s3://...` with `persistentAppUI: ENABLED` | **Unconfirmed**. Optional vendor time-based rotation deletes old files; open-source rolling is not collected | S3: user-managed. Persistent UI retention on EKS **unconfirmed** | Persistent UI in the console |
| Google Dataproc on Compute Engine (now "Managed Service for Apache Spark") | Yes, on by default (image 1.5 and later) | Cluster temp bucket, `gs://dataproc-temp-.../<cluster-uuid>/spark-job-history`; or `spark.eventLog.dir`; or the Event Log download button on a Persistent History Server | Per image Spark version; Dataproc overrides **unconfirmed** | Temp bucket TTL 90 days; own bucket user-managed | On-cluster UI until cluster deletion |
| Dataproc Serverless (Serverless for Apache Spark) | Collected by Google for its managed Spark UI; raw files only if the user routes them | Set `spark.eventLog.enabled=true` and `spark.eventLog.dir=gs://...`, or attach a PHS with `--history-server-cluster` | Per runtime Spark version; **unconfirmed** | Managed Spark UI: 90 days. Own bucket: user-managed | Managed Spark UI; raw download from it **unconfirmed** |
| AWS Glue (jobs) | Yes, on by default for new console jobs | `--enable-spark-ui true` and `--spark-event-logs-path s3://...`; flushed every 30 seconds | Rolling optional (`spark.eventLog.rolling.enabled`), default size 128 MB; compression **unconfirmed** | User's S3 bucket; no Glue-imposed limit | Serverless Spark UI in the console for Glue 3.0+ runs after 20 November 2023 |
| Azure Synapse Analytics (Spark pools) | Yes, behind Synapse's History Server | Diagnostic emitter with category `EventLog` to Storage, Log Analytics or Event Hubs. No API for raw event logs. UI download **unconfirmed** | Emitter output: JSON Lines with a vendor envelope | **Unconfirmed** | Extended History Server in Synapse Studio |
| Microsoft Fabric (Spark) | Yes | Monitoring hub, Event Logs tab, download; or REST `.../applications/<appId>/<attempt>/logs`; or the diagnostic emitter | Download and REST: ZIP. Emitter: JSON Lines with a vendor envelope | Monitoring hub: 30 days | Extended History Server; Spark monitoring APIs |

## Apache Spark baseline

Every platform except Databricks serverless and SQL warehouses runs Apache Spark's `EventLoggingListener`, so the open-source defaults set the baseline:

* `spark.eventLog.enabled` defaults to `false`, and `spark.eventLog.dir` defaults to `file:///tmp/spark-events` [1].
* In Spark 4.x, `spark.eventLog.compress` defaults to `true`, `spark.eventLog.compression.codec` to `zstd`, `spark.eventLog.rolling.enabled` to `true`, and `spark.eventLog.rolling.maxFileSize` to `128m` [1]. The Spark 4.0 migration guide records both changes: Spark rolls and compresses event logs by default since 4.0 [3].
* In Spark 3.5, `spark.eventLog.compress` defaults to `false` and `spark.eventLog.rolling.enabled` to `false`, while the codec default is already `zstd` [2].
* Spark 4.1 added `spark.eventLog.excludedPatterns`, which drops named events from the log [1]. A user who excludes `SparkListenerTaskEnd` produces a log with no task totals.
* The History Server exposes `/applications/<base-app-id>/logs` and `/applications/<base-app-id>/<attempt-id>/logs`, which return event logs inside a ZIP file [4]. Its cleaner is off by default (`spark.history.fs.cleaner.enabled=false`) [4].
* History Server compaction of rolling logs is lossy and discards events [4].

Two consequences follow for every platform. First, the format a user receives depends on the Spark version as much as on the vendor. Second, the most portable export, the History Server download, arrives as a ZIP, which the brief treats as a fixture transport only.

## Local `spark-submit`

* **Event log:** exists only when the user sets `spark.eventLog.enabled=true` [1].
* **Export:** read the files under `spark.eventLog.dir`, default `file:///tmp/spark-events` [1].
* **Format:** Spark 4.x writes a rolling directory of Zstandard segments by default; Spark 3.5 writes one plain file [1][2][3].
* **Retention:** none imposed; the files stay until deleted.
* **Without an event log:** the live UI at port 4040 exists only while the driver runs [1].

## Self-managed Spark on YARN or standalone

* **Event log:** opt-in, as for local runs [1].
* **Export:** copy from the configured directory, usually HDFS or object storage, or call the History Server's `/logs` endpoint, which returns a ZIP [4].
* **Format:** per Spark version, as above.
* **Retention:** unlimited unless an operator enables the History Server cleaner, whose `maxAge` defaults to 7 days when enabled [4].
* **Without an event log:** nothing durable describes stages or tasks.

## Spark on Kubernetes (Kubeflow spark-operator)

* **Event log:** opt-in. The user adds `spark.eventLog.enabled` and `spark.eventLog.dir` to `spec.sparkConf`, or mounts a `spark-defaults.conf` ConfigMap [42].
* **Export:** read from the configured S3, HDFS, or shared persistent volume. The operator project does not deploy a History Server; a maintainer states it is deployed separately by users [43].
* **Format:** per the Spark version in the container image.
* **Retention:** whatever the chosen storage keeps.
* **Without an event log:** driver pod logs only, and those vanish with the pod unless shipped elsewhere.

## Databricks

### Classic all-purpose and job compute

* **Event log:** Databricks writes one for its Spark UI, but the user receives raw files only through compute log delivery, which is off by default [8].
* **Export:** set `cluster_log_conf` (UI: compute, Advanced, Logging) to a Unity Catalog volume, DBFS, or, on AWS, S3 [5][6]. Databricks creates a sub-folder named after the cluster ID and delivers logs every five minutes, archiving them hourly, until the compute terminates [5]. Event logs land under `<dest>/<cluster-id>/eventlog/<cluster-id>_<driver-ip>/<log-id>/` [8].
* **Format:** a current `eventlog` file plus rotated `eventlog-<timestamp>.gz` files. This layout comes from a community answer, not vendor documentation [7]; the vendor confirms only hourly archiving [5]. The brief's Databricks rollover recogniser (section 10) and gzip fixture requirement apply here.
* **Direct `spark.eventLog.dir` is unreliable:** a community report on Runtime 17.3 shows only a 0-byte `appstatus_*.inprogress` marker on DBFS after the job ended, and `Operation not permitted` on a volume [7]. Treat this as unconfirmed by the vendor, but it means log delivery is the supported path.
* **Retention:** delivered files are kept as long as the user's storage keeps them. The Spark UI of a terminated compute remains until the compute is deleted, 30 days after termination unless pinned, and restarting the compute replaces it [9].
* **Without an event log:** the Spark UI tab, and the Event Log Replay notebook for files the user already holds [8].

### Photon

* **Event log:** Photon runs on classic compute, so log delivery behaves as above.
* **Content:** Photon operators appear in the SQL plan, and the query profile notes that some non-Photon operations share metrics with a parent [13]. The Query History API reports `photon_total_time_ms` per query [15]. Whether Photon tasks populate `SparkListenerTaskEnd` task metrics (shuffle, spill, run time) with Apache Spark semantics is **unconfirmed**. This matches the brief's rule: no Photon-specific claims.

### Serverless compute (notebooks, jobs, pipelines)

* **Event log:** none for the user. "The Spark UI is not available" and "Spark logs are not available. Users only have access to client-side application logs" [10].
* **Serverless log delivery (Beta, 28 October 2026):** a workspace admin can deliver serverless job application logs to a volume. It carries standard output and standard error from user code, and "does not provide cluster metrics or query profiles". It excludes pipelines and interactive notebooks [12].
* **Fallback:** the query profile, viewed in the UI [10][13]. For serverless notebooks and jobs, Databricks lists "Query Profile download is not available" and "Verbose metrics are not available" [11]. The Query History API lists queries run on serverless compute and returns summary metrics such as task time, spill, and shuffle bytes when `include_metrics=true` [15].

### SQL warehouses

* **Event log:** none for the user.
* **Fallback:** the query profile. A user can download it as JSON from Query History and import it elsewhere [13]. A Databricks employee stated in February 2026 that the UI's Download button is the only supported export, with no API [14]. Queries served from the result cache have no profile [13]. The Query History API returns per-query metrics [15].
* **Relevance:** this is the brief's deferred query-profile adapter (section 16), not a Spark event log.

## Amazon EMR

### EMR on EC2

* **Event log:** on by default, written to HDFS at `/var/log/spark/apps` [16][18].
* **Export:** copy from HDFS while the cluster lives, download from the on-cluster History Server, or set `spark.eventLog.dir` to S3 [18]. Redirecting to S3 disables the persistent application UI [16].
* **Format:** an AWS example lists a plain, extensionless file per application [18]. Whether EMR overrides Spark's compression or rolling defaults per release is **unconfirmed**. AWS documents rolling as off by default and recommends enabling it, with compaction, for large logs [16]; compaction is lossy.
* **Retention:** the persistent application UI keeps logs for 30 days after the application ends; on-cluster UIs keep history for one week while the cluster runs [16][17]. The persistent UI is unavailable with multiple primary nodes or Lake Formation [16].
* **Without an event log:** the persistent UI, which the user can view but whose raw files sit in an EMR system bucket.

### EMR Serverless

* **Event log:** on by default.
* **Export:** set `monitoringConfiguration.s3MonitoringConfiguration.logUri`. EMR Serverless pushes event logs every 30 seconds to `<logUri>/applications/<applicationId>/jobs/<jobId>/sparklogs/` [20]; with retries enabled (release 7.1.0 and later), paths gain `attempts/<attemptNumber>/` [19].
* **Format:** EMR Serverless rotates the local event log at a time interval and removes older files; AWS states this "doesn't affect the logs uploaded to the S3 bucket" [20]. The file naming and compression in `sparklogs/` are **unconfirmed**.
* **Retention:** managed storage keeps logs for up to 30 days by default; turning it off removes the console Spark UI [19]. S3 copies are user-managed.
* **Without an event log:** the Spark History Server in EMR Studio, within 30 days and only with managed storage on [19].

### EMR on EKS

* **Event log:** written for the persistent application UI, which is `ENABLED` by default [21].
* **Export:** set `logging.eventLog.dir` in the `emr-containers-defaults` classification. Do not set `spark.eventLog.dir`, which breaks delivery to that location and the persistent UI [21][23].
* **Format:** **unconfirmed**. AWS offers vendor time-based rotation (`spark.eventLog.rotation.*`, default retaining two files), which deletes the oldest files. Open-source size-based rolling is not collected by the EMR on EKS log shipper, and applications that use it vanish from the History Server [22].
* **Retention:** S3 copies are user-managed; persistent UI retention on EKS is **unconfirmed**.
* **Without an event log:** the persistent UI in the console.

## Google Dataproc

Google now titles its documentation "Managed Service for Apache Spark" while keeping `gcloud dataproc` commands.

### Dataproc on Compute Engine

* **Event log:** on by default. `dataproc:job.history.to-gcs.enabled` defaults to `true` for image 1.5 and later, and Spark history files go to the cluster temp bucket under `/spark-job-history` [24][26].
* **Export:** copy from the temp bucket, or set `spark:spark.eventLog.dir` and `spark:spark.history.fs.logDirectory` to a bucket the user owns [24]. A Persistent History Server offers an Event Log download button [24].
* **Format:** per the image's Spark version. Dataproc overrides are **unconfirmed**.
* **Retention:** the temp bucket has a 90-day TTL; the staging bucket has none [25]. On-cluster history does not persist after cluster deletion [24].
* **Without an event log:** Component Gateway web interfaces while the cluster exists.

### Dataproc Serverless (Serverless for Apache Spark)

* **Event log:** Google collects execution data for a managed Spark UI, enabled by default and retained for 90 days [27].
* **Export:** to obtain raw files, set `spark.eventLog.enabled=true` and `spark.eventLog.dir=gs://...` on the batch, or attach a PHS with `--history-server-cluster` [27][28]. Whether the managed Spark UI offers a raw event log download is **unconfirmed**.
* **Format:** per the runtime's Spark version; **unconfirmed**.
* **Retention:** 90 days for the managed UI [27]; user-managed for an own bucket.
* **Without an event log:** the managed Spark UI, Cloud Logging for driver and executor output, and Gemini Cloud Assist investigations [27].

## AWS Glue

* **Event log:** on by default for jobs created in the console [29].
* **Export:** job parameters `--enable-spark-ui true` and `--spark-event-logs-path s3://...`; Glue flushes event logs to that path every 30 seconds [29][31]. Interactive sessions accept the same keys through `%%configure`, though the console Spark UI does not support them [29].
* **Format:** rolling is optional through `spark.eventLog.rolling.enabled`, with a 128 MB default size, a 10 MB minimum, and a 2 GB cap on the sum of rolled files for the console UI [29]. Glue writes "Standard" format by default and a "Legacy" format for self-hosted History Servers [29]. Compression and file naming are **unconfirmed**.
* **Retention:** the files stay in the user's bucket; AWS states there is no retention limit for the serverless Spark UI because it reads that bucket [32].
* **Without an event log:** the console's serverless Spark UI, for Glue 3.0+ runs after 20 November 2023, with a 512 MB limit on non-rolling logs [30][32].

## Azure Synapse Analytics

* **Event log:** Synapse keeps event logs behind its extended History Server in Synapse Studio [33][34].
* **Export:** a Microsoft moderator stated in January 2026 that Synapse "does not expose Spark Event Logs from the History Server through an API" [35]. The supported route is the diagnostic emitter with category `EventLog`, which writes to Azure Storage, Log Analytics, or Event Hubs [36]. Whether the Synapse History Server UI offers the open-source Download button is **unconfirmed**.
* **Format:** emitter output is JSON Lines with a vendor envelope (see Fabric below) [36].
* **Retention:** **unconfirmed**.
* **Without an event log:** the extended History Server, with Data, Graph, and Diagnosis tabs [33].

## Microsoft Fabric

* **Event log:** yes, read by Fabric's extended History Server [37].
* **Export:** three routes:
  * the monitoring hub's Event Logs tab, which a support engineer can download with viewer access [38];
  * the REST endpoint `GET .../workspaces/<ws>/<notebooks|sparkJobDefinitions|lakehouses>/<item>/livySessions/<livyId>/applications/<appId>/<attemptId>/logs`, which follows the open-source History Server contract [39];
  * the diagnostic emitter with category `EventLog`, to Azure Storage, Log Analytics, or Event Hubs [40][41].
* **Format:** the REST and UI downloads return a ZIP [39]. Emitter records are JSON Lines in which each Spark event sits inside an envelope carrying `timestamp`, `category`, `applicationId`, workspace identifiers, and a `properties` object [40]. That envelope is not a Spark event log as Bloodpipe defines one.
* **Retention:** the monitoring hub keeps 30 days of history [38].
* **Without an event log:** the extended History Server, the Spark monitoring APIs, and driver logs.

## Verdict

Bloodpipe's input, an Apache Spark event log, is obtainable on most platforms, but rarely by default and rarely as a single plain file.

**Day one (M2 scope, standard Spark formats, user copies the files):**

* Local `spark-submit`, self-managed Spark on YARN or standalone, and Spark on Kubernetes, once the user enables event logging.
* Amazon EMR on EC2 from HDFS or a user-set S3 path, and EMR Serverless from `sparklogs/`, subject to a real capture confirming its file layout.
* Google Dataproc on Compute Engine from the temp bucket, and Dataproc Serverless when the user sets `spark.eventLog.dir`.
* AWS Glue from `--spark-event-logs-path`, subject to a capture confirming compression and naming.

**Needs an adapter or a documented unwrap step:**

* **Databricks classic and Photon:** gzip-rotated vendor rollover, already planned in brief section 10.
* **History Server downloads as ZIP:** Fabric UI and REST, EMR and Dataproc History Servers, and any open-source `/logs` call. Today the brief allows ZIP only for fixtures, so users must extract first, or Bloodpipe needs a decision on accepting ZIP.
* **Fabric and Synapse diagnostic emitter:** a JSON envelope around each event.
* **EMR on EKS with vendor rotation:** lossy by design, so reports must be partial.

**Out of reach for event-log analysis:**

* **Databricks serverless:** no Spark logs; only the UI query profile, without download in notebooks and jobs, and Query History API summaries.
* **Databricks SQL warehouses:** only the query profile JSON, through a manual UI download. This belongs to the deferred query-profile adapter.
* **Synapse without the emitter:** no supported programmatic export.

# Citations

1. Apache Software Foundation, "Spark Configuration", Spark 4.3.0 documentation, <https://spark.apache.org/docs/latest/configuration.html> (accessed 29 December 2026).
2. Apache Software Foundation, "Spark Configuration", Spark 3.5.7 documentation, <https://spark.apache.org/docs/3.5.7/configuration.html> (accessed 29 December 2026).
3. Apache Software Foundation, "Migration Guide: Spark Core", <https://spark.apache.org/docs/latest/core-migration-guide.html> (accessed 29 December 2026).
4. Apache Software Foundation, "Monitoring and Instrumentation", Spark 4.3.0 documentation, <https://spark.apache.org/docs/latest/monitoring.html> (accessed 29 December 2026).
5. Azure Databricks, "Compute configuration reference: Compute log delivery", <https://docs.azure.cn/en-us/databricks/compute/configure> (accessed 29 December 2026).
6. Databricks, "databricks-sdk-py: clusters.rst, `cluster_log_conf`", <https://github.com/databricks/databricks-sdk-py/blob/8d205cc3/docs/workspace/compute/clusters.rst> (accessed 29 December 2026).
7. Databricks Community, "Spark Event Logging to DBFS creates only 0-byte .inprogress file", thread 174088, 20 October 2026, community answers, not vendor documentation, <https://community.databricks.com/t5/data-engineering/spark-event-logging-to-dbfs-creates-only-0-byte-inprogress-file/td-p/174088> (accessed 29 December 2026).
8. Databricks Knowledge Base, "Replay Apache Spark events in a cluster", 10 February 2023, <https://kb.databricks.com/clusters/replay-cluster-spark-events> (accessed 29 December 2026).
9. Databricks, "Manage classic compute", updated 23 December 2026, <https://docs.databricks.com/aws/en/compute/clusters-manage> (accessed 29 December 2026).
10. Databricks, "Serverless compute limitations", updated 28 December 2026, <https://docs.databricks.com/aws/en/compute/serverless/limitations> (accessed 29 December 2026).
11. Databricks, "Serverless compute for notebooks: Query insight limitations", updated 28 December 2026, <https://docs.databricks.com/aws/en/compute/serverless/notebooks> (accessed 29 December 2026).
12. Databricks, "Deliver serverless logs to Unity Catalog volumes", updated 23 November 2026, <https://docs.databricks.com/aws/en/compute/serverless/log-delivery> (accessed 29 December 2026).
13. Databricks, "Query profile", updated 23 December 2026, <https://docs.databricks.com/aws/en/sql/user/queries/query-profile> (accessed 29 December 2026).
14. Databricks Community, "Extracting SQL Query Profiles programmatically through an API", thread 148013, answer by a Databricks employee, 12 February 2026, <https://community.databricks.com/t5/warehousing-analytics/extracting-sql-query-profiles-programatically-through-an-api/td-p/148013> (accessed 29 December 2026).
15. Databricks, "Query History API reference", <https://docs.databricks.com/api/query-history/v1/query-history> (accessed 29 December 2026).
16. Amazon Web Services, "View persistent application user interfaces in Amazon EMR", <https://docs.aws.amazon.com/emr/latest/ManagementGuide/app-history-spark-UI.html> (accessed 29 December 2026).
17. Amazon Web Services, "View Amazon EMR application history", <https://docs.aws.amazon.com/emr/latest/ManagementGuide/emr-cluster-application-history.html> (accessed 29 December 2026).
18. Amazon Web Services, "Retrieve Spark Event Logs", Amazon EMR best practices guide, <https://aws.github.io/aws-emr-best-practices/docs/benchmarks/Analyzing/retrieve_event_logs/> (accessed 29 December 2026).
19. Amazon Web Services, "Storing logs", Amazon EMR Serverless User Guide, <https://docs.aws.amazon.com/emr/latest/EMR-Serverless-UserGuide/logging.html> (accessed 29 December 2026).
20. Amazon Web Services, "Amazon EMR Serverless User Guide" (PDF: reviewing job output; rotating logs), <https://docs.aws.amazon.com/pdfs/emr/latest/EMR-Serverless-UserGuide/emr-serverless-user-guide.pdf> (accessed 29 December 2026).
21. Amazon Web Services, "Using Amazon EMR container defaults classification", EMR on EKS Development Guide, <https://docs.aws.amazon.com/emr/latest/EMR-on-EKS-DevelopmentGuide/emr-eks-job-submitter-container-defaults.html> (accessed 29 December 2026).
22. Amazon Web Services, "Using Spark event log rotation", EMR on EKS Development Guide, <https://docs.aws.amazon.com/emr/latest/EMR-on-EKS-DevelopmentGuide/emr-eks-log-rotation.html> (accessed 29 December 2026).
23. Amazon Web Services, "Self Hosted Spark History Server", EMR Containers Best Practices Guides, <https://aws.github.io/aws-emr-containers-best-practices/troubleshooting/docs/self-hosted-shs/> (accessed 29 December 2026).
24. Google Cloud, "Persistent History Server", Managed Service for Apache Spark, updated 21 December 2026, <https://docs.cloud.google.com/managed-spark/docs/concepts/jobs/history-server> (accessed 29 December 2026).
25. Google Cloud, "Managed Service for Apache Spark staging and temp buckets", updated 21 December 2026, <https://docs.cloud.google.com/managed-spark/docs/concepts/configuring-clusters/staging-bucket> (accessed 29 December 2026).
26. Google Cloud, "Cluster properties", updated 26 December 2026, <https://docs.cloud.google.com/managed-spark/docs/concepts/configuring-clusters/cluster-properties> (accessed 29 December 2026).
27. Google Cloud, "Monitor and troubleshoot batch workloads", updated 26 December 2026, <https://docs.cloud.google.com/managed-spark/docs/guides/monitor-troubleshoot-batches> (accessed 29 December 2026).
28. Google Cloud, "Submit an Apache Spark batch workload", updated 15 December 2026, <https://docs.cloud.google.com/managed-spark/docs/guides/spark-batch> (accessed 29 December 2026).
29. Amazon Web Services, "Enabling the Apache Spark web UI for AWS Glue jobs", <https://docs.aws.amazon.com/glue/latest/dg/monitor-spark-ui-jobs.html> (accessed 29 December 2026).
30. Amazon Web Services, "Monitoring jobs using the Apache Spark web UI", <https://docs.aws.amazon.com/glue/latest/dg/monitor-spark-ui.html> (accessed 29 December 2026).
31. Amazon Web Services, "Using job parameters in AWS Glue jobs", <https://docs.aws.amazon.com/glue/latest/dg/aws-glue-programming-etl-glue-arguments.html> (accessed 29 December 2026).
32. Amazon Web Services, "Introducing AWS Glue serverless Spark UI for better monitoring and troubleshooting", AWS Big Data Blog, 21 November 2023, <https://aws.amazon.com/blogs/big-data/introducing-aws-glue-studio-serverless-spark-ui-for-better-monitoring-and-troubleshooting/> (accessed 29 December 2026).
33. Microsoft, "Use extended Apache Spark history server to debug and diagnose Apache Spark applications", Azure Synapse Analytics, 23 July 2024, <https://learn.microsoft.com/en-us/azure/synapse-analytics/spark/apache-spark-history-server> (accessed 29 December 2026).
34. Microsoft, "Use Synapse Studio to monitor your Apache Spark applications", 7 June 2022, <https://learn.microsoft.com/en-us/azure/synapse-analytics/monitoring/apache-spark-applications> (accessed 29 December 2026).
35. Microsoft Q&A, "Is it possible to get Spark Event Log from History Server via API", answer by a Microsoft moderator, 12 January 2026, <https://learn.microsoft.com/en-us/answers/questions/5699060/is-it-possible-to-get-spark-event-log-from-history> (accessed 29 December 2026).
36. Microsoft, "Collect your Apache Spark applications logs and metrics using Azure Storage account", Azure Synapse Analytics, 14 June 2023, <https://learn.microsoft.com/en-us/azure/synapse-analytics/spark/azure-synapse-diagnostic-emitters-azure-storage> (accessed 29 December 2026).
37. Microsoft, "Debug apps with the extended Apache Spark history server", Microsoft Fabric, updated 22 May 2026, <https://learn.microsoft.com/en-us/fabric/data-engineering/apache-spark-history-server> (accessed 29 December 2026).
38. Microsoft, "Spark monitoring and performance optimization best practices", Microsoft Fabric, 3 May 2026, <https://learn.microsoft.com/en-us/fabric/data-engineering/spark-monitoring-best-practices> (accessed 29 December 2026).
39. Microsoft, "Get Spark application details using Apache Spark Open-Source APIs", Microsoft Fabric, 18 April 2025, <https://learn.microsoft.com/en-us/fabric/data-engineering/open-source-apis> (accessed 29 December 2026).
40. Microsoft, "Collect your Apache Spark applications logs and metrics using Azure Storage account", Microsoft Fabric, 21 August 2026, <https://learn.microsoft.com/en-us/fabric/data-engineering/azure-fabric-diagnostic-emitters-azure-storage> (accessed 29 December 2026).
41. Microsoft, "Fabric Apache Spark Diagnostic Emitter overview", 18 March 2026, <https://learn.microsoft.com/en-us/fabric/data-engineering/spark-diagnostic-emitter-overview> (accessed 29 December 2026).
42. Kubeflow, "Writing a SparkApplication", Spark Operator documentation, <https://spark.kubeflow.org/en/latest/user-guide/writing-sparkapplication.html> (accessed 29 December 2026).
43. Kubeflow, "[FEATURE] Manage Spark History Server as a deployment via the Spark Operator helm chart", issue 2028, maintainer comment of 12 August 2024, <https://github.com/kubeflow/spark-operator/issues/2028> (accessed 29 December 2026).
