#!/usr/bin/env python3
"""Python front door for the demo: weighted routing between two clusters,
optional traffic mirroring, and a reload for every weight change.

This stands in for the ALB in the EKS version. Same idea: two target groups,
a weight on each, and a mirror target for shadow traffic.
"""
import argparse
import os
import subprocess
import sys

DIR = os.path.dirname(os.path.abspath(__file__))
CONF = os.path.join(DIR, "nginx.conf")
STATE = os.path.join(DIR, ".state")
NAME = "orders-fd"
IMAGE = "nginx:1.27-alpine"
NETWORK = "orders-demo"

A_HOST = "host.docker.internal"
B_HOST = "host.docker.internal"

TEMPLATE = """worker_processes 1;
events {{ worker_connections 4096; }}
http {{
  access_log off;
  resolver 127.0.0.11 valid=10s ipv6=off;

  upstream a {{ server {a_host}:18080; keepalive 32; }}
  upstream b {{ server {b_host}:18081; keepalive 32; }}

  split_clients "${{request_id}}" $backend {{
{weight_dist}    * a;
  }}

  server {{
    listen 8080;

    location / {{
      error_page 418 = @b;
      if ($backend = "b") {{ return 418; }}
{mirror_line}      proxy_http_version 1.1;
      proxy_set_header Connection "";
      proxy_connect_timeout 2s;
      proxy_read_timeout 60s;
      proxy_pass http://a;
    }}

    location @b {{
      proxy_http_version 1.1;
      proxy_set_header Connection "";
      proxy_connect_timeout 2s;
      proxy_read_timeout 60s;
      proxy_pass http://b;
    }}

    location = /__mirror {{
      internal;
      proxy_pass http://b;
      proxy_read_timeout 60s;
    }}
  }}
}}
"""


def read_state():
    if not os.path.exists(STATE):
        return {"weight": 0, "mirror": "off"}
    data = {}
    with open(STATE) as f:
        for line in f:
            k, _, v = line.strip().partition("=")
            if k:
                data[k] = v
    return {"weight": int(data.get("weight", 0)), "mirror": data.get("mirror", "off")}


def write_state(weight, mirror):
    with open(STATE, "w") as f:
        f.write("weight=%d\nmirror=%s\n" % (weight, mirror))


def render(weight, mirror):
    weight_dist = "    %d%% b;\n" % weight if weight > 0 else ""
    mirror_line = "      mirror /__mirror;\n" if mirror == "on" else ""
    with open(CONF, "w") as f:
        f.write(TEMPLATE.format(weight_dist=weight_dist, mirror_line=mirror_line,
                                a_host=A_HOST, b_host=B_HOST))
    write_state(weight, mirror)


def docker(*args, check=True):
    return subprocess.run(["docker", *args], capture_output=True, text=True, check=check)


def cmd_up(args):
    render(0, "off")
    docker("rm", "-f", NAME, check=False)
    # A user-defined network is what puts Docker's embedded DNS on 127.0.0.11,
    # which is the resolver the generated config points at.
    docker("network", "create", NETWORK, check=False)
    docker("run", "-d", "--name", NAME, "--network", NETWORK, "-p", "8080:8080",
           "-v", "%s:/etc/nginx:ro" % DIR, IMAGE)
    out = docker("exec", NAME, "nginx", "-t")
    print(out.stderr.strip())
    print("front door on http://localhost:8080, weight 0% to b, mirror off")


def cmd_down(args):
    docker("rm", "-f", NAME, check=False)
    docker("network", "rm", NETWORK, check=False)
    print("front door removed")


def cmd_weight(args):
    w = args.percent
    if not 0 <= w <= 100:
        sys.exit("weight must be 0..100")
    st = read_state()
    render(w, st["mirror"])
    docker("exec", NAME, "nginx", "-t")
    docker("exec", NAME, "nginx", "-s", "reload")
    print("b weight set to %d%% (a gets %d%%)" % (w, 100 - w))


def cmd_mirror(args):
    st = read_state()
    render(st["weight"], args.state)
    docker("exec", NAME, "nginx", "-t")
    docker("exec", NAME, "nginx", "-s", "reload")
    print("mirror %s" % args.state)


def cmd_status(args):
    st = read_state()
    probe = ["curl", "-s", "-o", "/dev/null", "-w", "%{http_code}", "http://localhost:8080/healthz"]
    code = subprocess.run(probe, capture_output=True, text=True).stdout
    print("front door: %s  weight to b: %d%%  mirror: %s"
          % (code or "down", st["weight"], st["mirror"]))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("up", help="start the front door with all traffic on a").set_defaults(func=cmd_up)
    sub.add_parser("down", help="remove the front door").set_defaults(func=cmd_down)

    w = sub.add_parser("weight", help="set the share of traffic sent to b")
    w.add_argument("percent", type=int)
    w.set_defaults(func=cmd_weight)

    m = sub.add_parser("mirror", help="shadow traffic to b without affecting responses")
    m.add_argument("state", choices=["on", "off"])
    m.set_defaults(func=cmd_mirror)

    sub.add_parser("status", help="show current weights").set_defaults(func=cmd_status)

    args = p.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
