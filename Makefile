IMAGE := orders-api:demo

.PHONY: build clusters images deploy wait all fd-up fd-down clean verify

build:
	docker build -t $(IMAGE) app

clusters:
	kind create cluster --config kind/a.yaml
	kind create cluster --config kind/b.yaml

images:
	kind load docker-image $(IMAGE) --name orders-a
	kind load docker-image $(IMAGE) --name orders-b

deploy:
	kubectl --context kind-orders-a apply -k k8s/overlays/a
	kubectl --context kind-orders-b apply -k k8s/overlays/b

wait:
	kubectl --context kind-orders-a rollout status deploy/orders-api --timeout=120s
	kubectl --context kind-orders-b rollout status deploy/orders-api --timeout=120s

all: build clusters images deploy wait

fd-up:
	python3 frontdoor/fd.py up

fd-down:
	python3 frontdoor/fd.py down

verify:
	curl -s localhost:8080/version

clean:
	python3 frontdoor/fd.py down || true
	kind delete cluster --name orders-a || true
	kind delete cluster --name orders-b || true
