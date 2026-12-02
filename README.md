# Moving a service between clusters without dropping traffic

Two kind clusters, one small Go service, and a front door that changes weights.
Every number below comes from a run on the demo in this repo (kind v0.32.0, Kubernetes
v1.36.1, nginx 1.27.5, Docker 29.3.1, a MacBook on arm64).

The service is `orders-api`. Cluster a runs it, and the goal is to get everything onto
cluster b without a single failed request.

## Layout

```
app/        the Go service, plus its Dockerfile
kind/       two cluster configs, mapping host ports 18080 and 18081
k8s/        base manifests and one overlay per cluster
frontdoor/  nginx config generator: weight changes and mirroring
load.py     steady rate load generator that records status codes and latency
transcript/ raw output captured while running each step
```

## Run it

```
make all          # build image, create both clusters, deploy, wait for rollout
make fd-up        # front door on localhost:8080, all traffic to a
make verify
```

Then:

```
python3 frontdoor/fd.py weight 10     # 10% of traffic to b
python3 frontdoor/fd.py mirror on     # shadow traffic to b, responses still from a
python3 load.py --seconds 20 --rps 40
python3 frontdoor/fd.py down
```

Tear down with `make clean`.

## What the front door stands in for

On EKS the front door is an ALB with two target groups and weights, or an NLB with
Route 53 weighted records. The local nginx uses `split_clients` to pick a backend per
request, which is the same control you get from a target group weight.
