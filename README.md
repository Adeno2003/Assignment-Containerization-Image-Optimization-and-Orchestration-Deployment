# Parcel Desk

Parcel Desk estimates a sample shipping price from a package’s weight and delivery zone. The same Go app runs in a full build image and a smaller runtime image. The Kubernetes deployment runs two copies of the small image and keeps the service available while versions change.

## Run it with Docker Compose

Start Docker Desktop with Linux containers. From the project folder, run:

```sh
docker compose up --build -d --wait
docker compose ps
```

Open **http://127.0.0.1:8080**, choose **Regional**, enter **750** grams and click **Calculate estimate**. The sample rate is $5.00 plus $1.00 for each started 500 grams. A 750-gram parcel uses two blocks, so the result is **$7.00**. The footer shows the release and the instance that served the metadata request. The rates are made-up examples for this lab.

To stop the app, run `docker compose down`. If port 8080 is busy, set `HOST_PORT` to another free port before starting Compose, then open that port in your browser.

| URL path | What it does |
| --- | --- |
| `/` | Opens the estimate form. |
| `/api/estimate?zone=regional&grams=750` | Returns the zone, weight, billing blocks, base price, price per block and total in cents. |
| `/api/info` | Identifies the build version and serving instance. |
| `/healthz` | Returns HTTP 200 if the process can answer. Docker and Kubernetes use it for health checks. |
| `/readyz` | Returns HTTP 200 when the HTTP app is ready for traffic. |

A weight must be a whole number from 1 to 20,000 grams. An unsupported zone or invalid weight returns HTTP 400. Local delivery uses a 300-cent base and 75 cents per block. Regional delivery uses a 500-cent base and 100 cents per block.

## How the image gets smaller

| File | What happens at build time | What ships |
| --- | --- | --- |
| [Dockerfile.baseline](Dockerfile.baseline) | The Go Alpine image compiles the app. | The executable, source, compiler, build cache and base filesystem remain in the image. |
| [Dockerfile](Dockerfile) | The same Go image builds the same executable, then a second stage starts from `scratch`. | The final stage copies only `/parcel`. The HTML is embedded in that executable. |

Both builds use identical compiler flags. Disabling CGO produces a binary that can run in the empty runtime stage. Both images run as numeric user and group 65532. The binary has its own health-check command, so the optimized image can check itself without installing a shell or curl. The [.dockerignore](.dockerignore) limits the build context to the module file, source file and HTML.

Build both versions and measure their actual local image sizes:

```sh
docker build -f Dockerfile.baseline --build-arg VERSION=v1 -t parcel-desk:baseline .
docker compose up --build -d --wait
docker image inspect parcel-desk:baseline parcel-desk:v1 --format '{{.RepoTags}} {{.Size}} bytes'
docker history parcel-desk:v1
python qa/images.py
```

On Windows, use `py` if that is your Python command. The comparison checks the executable’s SHA-256 digest and the same $7.00 quote in both containers. It calculates the reduction as `100 × (baseline bytes − optimized bytes) / baseline bytes`. This measures Docker’s local image size. Registry download sizes can differ because registry layers are compressed. [Measured results](#verified-results)

## Deploy two replicas with Kubernetes

Install Docker, [kind](https://kind.sigs.k8s.io/docs/user/quick-start/) and [kubectl](https://kubernetes.io/docs/tasks/tools/). Run the commands in the repository folder. Use the named local context so every change goes to the lab cluster.

```sh
docker build --build-arg VERSION=v1 -t parcel-desk:v1 .
docker build --build-arg VERSION=v2 -t parcel-desk:v2 .
kind create cluster --name parcel-lab --image kindest/node:v1.34.0
kind load docker-image parcel-desk:v1 parcel-desk:v2 --name parcel-lab
kubectl --context kind-parcel-lab create namespace parcel-lab-qa
kubectl --context kind-parcel-lab -n parcel-lab-qa apply -f k8s/
kubectl --context kind-parcel-lab -n parcel-lab-qa rollout status deployment/parcel-desk
kubectl --context kind-parcel-lab -n parcel-lab-qa get pods,svc
kubectl --context kind-parcel-lab -n parcel-lab-qa port-forward service/parcel-desk 8081:80
```

Open **http://127.0.0.1:8081** for the Kubernetes app. Keep the port-forward terminal open while using the form. A port-forward attaches to one pod; restart it if that pod is replaced. The automated rollout checks instead call the Service from a client inside the cluster.

```mermaid
flowchart TD
    Client["In-cluster client"] --> Service["ClusterIP Service: port 80"]
    Service --> PodA["Ready pod A: port 8080"]
    Service --> PodB["Ready pod B: port 8080"]
    Deployment["Deployment: two replicas"] --> PodA
    Deployment --> PodB
```

The [Deployment](k8s/deployment.yaml) sets the replica count, CPU and memory limits, readiness and liveness checks, and a read-only filesystem. The [Service](k8s/service.yaml) selects ready pods by their `app: parcel-desk` label. A pod can be replaced without changing the Service address. The app has no saved orders or database, so any ready replica can calculate the same quote.

### Scale, update and roll back

Use a second terminal. Scaling changes the number of running copies. During a rollout, Kubernetes can start one extra pod and keeps the previous ready capacity available until a replacement is ready.

```sh
kubectl --context kind-parcel-lab -n parcel-lab-qa scale deployment/parcel-desk --replicas=3
kubectl --context kind-parcel-lab -n parcel-lab-qa rollout status deployment/parcel-desk
kubectl --context kind-parcel-lab -n parcel-lab-qa get pods
kubectl --context kind-parcel-lab -n parcel-lab-qa scale deployment/parcel-desk --replicas=2
kubectl --context kind-parcel-lab -n parcel-lab-qa set image deployment/parcel-desk web=parcel-desk:v2
kubectl --context kind-parcel-lab -n parcel-lab-qa rollout status deployment/parcel-desk
kubectl --context kind-parcel-lab -n parcel-lab-qa rollout history deployment/parcel-desk
kubectl --context kind-parcel-lab -n parcel-lab-qa rollout undo deployment/parcel-desk
kubectl --context kind-parcel-lab -n parcel-lab-qa rollout status deployment/parcel-desk
```

Version v2 changes the version embedded in the executable so the update is visible at `/api/info`. Both releases use the same sample rates. To remove only this disposable cluster when done, run `kind delete cluster --name parcel-lab`.

## Run the tests

- **Go tests.** Run `go test -v ./...` and `go vet ./...` with Go 1.26. The tests cover price boundaries, invalid input, routes and build metadata.
- **Browser checks.** With the default Compose stack running, run `python -m pip install playwright==1.58.0`, `python -m playwright install chromium`, then `python qa/browser.py`. It checks two displayed estimates, form validation and browser errors.
- **Cluster checks.** Start with the v1 Deployment above. Load the small client image and start the temporary test client using the commands below. The test scales to three pods, deletes one, waits for its replacement, returns to two, rolls out v2, and rolls back to v1. It samples the Service during the update and rollback.

```sh
docker pull busybox:1.36.1
kind load docker-image busybox:1.36.1 --name parcel-lab
kubectl --context kind-parcel-lab -n parcel-lab-qa run parcel-client --image=busybox:1.36.1 --restart=Never --command -- sleep 600
kubectl --context kind-parcel-lab -n parcel-lab-qa wait --for=condition=Ready pod/parcel-client --timeout=90s
python qa/cluster.py
kubectl --context kind-parcel-lab -n parcel-lab-qa delete pod parcel-client
```

The [GitHub Actions workflow](.github/workflows/verify.yml) runs the entire sequence in a fresh cluster and saves its measurements, browser screenshot and final deployment state in the **parcel-qa** artifact.

## Verified results

The [GitHub Actions run](https://github.com/Adeno2003/Assignment-Containerization-Image-Optimization-and-Orchestration-Deployment/actions/runs/48903226010) built and tested [this application revision](https://github.com/Adeno2003/Assignment-Containerization-Image-Optimization-and-Orchestration-Deployment/commit/752e13655e084de4d792b816793b3f3f2495dd03). These measurements come from that run on a Linux x86-64 runner.

| Image | Measured bytes | Decimal MB |
| --- | ---: | ---: |
| Single-stage baseline | 336,506,249 | 336.51 |
| Optimized multi-stage image | 6,533,282 | 6.53 |

**98.06% smaller.** Both images contained the same executable (SHA-256 `fdba1f499b78b0ccd6d00c09ce496ec4884ee39fa19813627ead390ca366368e`). Both returned 700 cents for a 750 g regional parcel.

| Check | Observed result |
| --- | --- |
| Go tests and static checks | Price and route tests passed. `go vet` completed successfully. |
| Docker and browser | Compose reported healthy. Chrome displayed $7.00 for 750 g regional and $4.50 for 501 g local. The form rejected zero grams. No browser errors were recorded. |
| Service and scale | The in-cluster client read the health, readiness, quote and v1 metadata endpoints. The Deployment went from two ready pods to three. |
| Pod replacement | Kubernetes replaced the deleted pod with a new pod name and restored three ready replicas. |
| Rolling update and rollback | The client read v2 after the update and v1 again after rollback. During both changes, all **41 sampled Service requests succeeded**. |

## References

[Docker multi-stage builds](https://docs.docker.com/build/building/multi-stage/) · [Kubernetes Deployments](https://kubernetes.io/docs/concepts/workloads/controllers/deployment/)
