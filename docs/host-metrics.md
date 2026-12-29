# Host metrics (optional)

One small stack can show CPU and RAM usage of the Linux host and space available on the filesystem
backing Docker's local volumes. This is **not** per-app usage, per-container accounting or the free space
of every host disk. CSK apps share the host with other workloads; the figures cannot attribute usage to CSK.

The stack does not change application health, alerts or log collection. The metrics network must
exist before Grafana starts, but a stopped Prometheus does not prevent Grafana from serving logs.

## Access and scope

Ask GUD, as the server owner, whether CSK may observe aggregate host CPU, RAM and volume capacity
before enabling it. Nothing is mounted from the host: Node Exporter uses the normal Linux container
`/proc/stat` and `/proc/meminfo` views (normally host-wide, not cgroup accounting). The only volume
visible to the exporter is a newly created empty local volume mounted read-only at `/host/disk`.
The filesystem collector uses `statfs` for exactly this mount. If Docker stores volumes on a separate
partition, it measures that partition, not the host's root filesystem; if other volumes live on other
filesystems, it says nothing about them. Never mount the host root, Docker data directory, app volumes
or Docker socket to get more coverage. For another filesystem, first agree on a separate reviewed
read-only mount of a dedicated empty directory on that filesystem.

Both processes run non-root with dropped capabilities, read-only root filesystems, and no host
PID/network namespace or published ports. Only Prometheus can reach the exporter on the internal
scrape network. Prometheus keeps the CPU, RAM and single filesystem metrics listed in its Compose
config, and collector/scrape status. It drops device names and other nonessential labels, and sends
nothing externally. A second internal network, `csk-host-metrics`, is reserved for Grafana; **do not
attach apps, Ops or Traefik to it**. Prometheus has no authentication on either network, so join only
the Grafana container. Prometheus admin, reload and remote-write receiver APIs remain disabled.

Anyone who can query that Grafana data source can see these aggregate metrics, including Grafana
Viewer service accounts. Confirm that this is acceptable before provisioning the data source.

## Try it

1. In Portainer, create a Git stack named `host-metrics` from the reviewed repository ref, Compose
   path `infrastructure/host-metrics/compose.yml`. No settings, secrets, DNS or host port are needed.
   This is a one-time optional setup, not part of every application's deployment.
2. Check the two containers are healthy. From the Prometheus console run
   `promtool check healthy --url=http://127.0.0.1:9090` and
   `promtool query instant http://127.0.0.1:9090 'up{job="host"}'`. The scrape should return 1.
   Also query `node_scrape_collector_success{job="host"}`; CPU, meminfo and filesystem must each
   return 1. Query `node_filesystem_device_error{job="host"}` (must be 0) and
   `node_filesystem_size_bytes{job="host"}` (one positive series). Missing metrics are unknown, not zero.
3. Verify the readings against an authorized host-side aggregate CPU count/usage, total and available
   RAM and the filesystem backing Docker local volumes. In particular, procfs may be virtualized and
   container values are not proof of host-wide readings. Ask GUD to confirm if unsure. A failed or
   mismatching check means stop the stack and review, not broaden permissions automatically.
4. Only once verified, deploy the separate observability change that connects Grafana to the
   existing internal network. Grafana is recreated to load the configuration; Loki and Alloy
   stay running. Do not deploy this change before the metrics network exists.
5. Sign in to Grafana, open **Connections → Data sources → Host metrics** and check it connects.
   Open **Dashboards → CSK infrastructure** after at least five minutes of successful scrapes.
   Confirm CPU, RAM and volume-filesystem use have readings and scrape/collector status is 1.
   Check **CSK apps** and the existing alerts still work.

The dashboard shows the shared host, not individual apps or environments. CPU busy includes time
not idle (including I/O wait), memory uses Linux available memory, and the disk percentage includes
filesystem reserved space. The scrape and collector graph distinguishes failed checks (0) from
successful checks (1); a gap in the capacity graphs means unknown, not zero. There are no metric
alerts. In **Explore**, choose **Host metrics** to query the same private Prometheus.

Prometheus retains 14 days or 512 MB of TSDB blocks, whichever comes first. The size retention is not
a filesystem quota: WAL, head chunks and compaction can use more temporarily. Together the two
containers have a 320 MB memory limit and 0.75 CPU limit. This is short-lived diagnostic history, not
a backup; stop collection if its footprint is unreasonable. To remove the stack after Grafana has been
connected, first remove the dashboard and data source provisioning and detach Grafana from the metrics
network in a reviewed observability change (raise the Grafana config version). Redeploy observability
before removing the stack and its own two volumes. Never delete the network while Grafana uses it.

References: [Node Exporter collectors and containers](https://github.com/prometheus/node_exporter/tree/v1.11.1#using-docker),
[Prometheus configuration](https://prometheus.io/docs/prometheus/latest/configuration/configuration/),
[Prometheus storage retention](https://prometheus.io/docs/prometheus/latest/storage/).
