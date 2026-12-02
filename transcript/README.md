# Transcript index

Raw output from the runs the article cites, in the order the article uses them.

| File | What it shows |
|---|---|
| `step1.txt` | Both clusters answer on their own host ports |
| `step2.txt` | Front door with 0% on b, 20 of 20 requests served by a |
| `step3-4.txt` | Parity check, then 600 mirrored requests with b's counter moving |
| `step5-6.txt` | 960 requests while the weight moves 0 -> 10 -> 50 -> 100, zero errors |
| `weight-fixed.txt` | Fixed weights measured over 8s each: 10% gave 8.4%, 50% gave 49.7% |
| `step7.txt` | Bad drain (8 x 502) versus good drain (zero errors), both at 2 replicas |
| `step7b-repeat.txt` | Two clean repeats of the good drain, max latency 1.52s |
| `step8.txt` | 100% on b, a scaled to zero, 80 of 80 requests ok |
| `cold-start.txt` | Readiness on /healthz with 8s warmup (6 x 502, 1,020ms max) versus /readyz |
| `frontdoor-bug-504.txt` | The variable `proxy_pass` version of the front door producing 504s |

The two `superseded-` files are early single-replica runs. I replaced them with the
two-replica comparison in `step7.txt` because a single replica has no spare backend and
that hides the thing being measured. Kept so the record is complete.
