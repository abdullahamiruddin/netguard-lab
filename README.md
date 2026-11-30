# NetGuard Lab

A Docker Compose lab for demonstrating network segmentation and verifying it in CI. Nginx publishes one application health route. A separate operations service remains on its own internal network. Python checks run from both network zones and produce a Markdown report.

## Architecture

```mermaid
flowchart LR
    host["Host browser / curl"] -->|"127.0.0.1:8080"| gateway
    subgraph edge["Edge bridge"]
        probe["Edge check"] --> gateway["Nginx gateway"]
    end
    subgraph appnet["Application bridge · internal"]
        app["Application :8000"]
    end
    gateway -->|"Proxy /health"| app
    subgraph opsnet["Operations bridge · internal"]
        opsprobe["Operations check"] --> ops["Operations :8000"]
    end
```

Nginx joins both the edge and application bridges. The application and operations backends each join one internal bridge and have no host port mapping. The operations service has no route in Nginx.

## Run locally

Use Docker Desktop with Linux containers on Windows, or Docker Engine with the Compose v2 plugin on Linux. Run the commands in the repository root. Port 8080 on the host must be free.

```bash
docker compose --profile checks build
docker compose up -d --wait
curl http://127.0.0.1:8080/health
ops_ip=$(docker inspect --format '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}' "$(docker compose ps -q ops)")
docker compose run --rm --no-deps -T edge-check --ops-ip "$ops_ip"
docker compose run --rm --no-deps -T ops-check
docker compose --profile checks down
```

On Windows, run the block in WSL Ubuntu with Docker Desktop's WSL integration enabled. You can also open [the local health endpoint](http://127.0.0.1:8080/health) in a browser. The expected body is `{"status": "ok", "role": "application"}`.

## What the checks verify

| Run from | Check | Expected |
| --- | --- | --- |
| Edge | Request application health through Nginx | HTTP 200, correct role and two response headers |
| Edge | Request the operations route through Nginx | HTTP 404 |
| Edge | Resolve the application and operations service names | Neither name resolves |
| Edge | Connect directly to the operations container IP on TCP 8000 | Connection fails |
| Operations | Request operations health directly | HTTP 200 with operations role |
| Operations | Resolve the gateway name | Name does not resolve |

GitHub Actions starts the lab on pushes and pull requests. It checks that the host can reach the gateway, runs seven checks across the two zones, and saves the report in the workflow summary and as a downloadable artifact. An unexpected check result exits with status 1.

## Interview demo

1. Open the health endpoint and explain how Nginx forwards the request across the application bridge.
2. Run both check containers. Compare the edge container’s DNS result for `ops` with the valid operations health response inside the operations bridge.
3. In `nginx.conf`, temporarily remove the `X-Frame-Options` directive, then run `docker compose restart gateway` and rerun `edge-check`. The first check should fail. Restore the directive, restart the gateway, and rerun the check.

**Scope.** The checks cover the configured HTTP routes, service-name visibility, one direct TCP path and two response headers. The lab uses loopback HTTP. Docker host administrators are outside the isolation boundary.
