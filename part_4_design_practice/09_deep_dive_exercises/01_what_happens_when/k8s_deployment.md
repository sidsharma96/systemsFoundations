# What Happens When: A Kubernetes Deployment

## The Question

You run `kubectl apply -f deployment.yaml` for a Deployment with 3 replicas of a web service. Walk me through everything Kubernetes does from the moment kubectl sends the request until all 3 pods are running and receiving traffic.

## Why This Is Asked

This question tests whether a candidate understands Kubernetes as a distributed system rather than a magic orchestration tool. Interviewers are evaluating:

- **Control plane architecture**: Does the candidate know the roles of the API server, etcd, controllers, and scheduler — or do they treat Kubernetes as a black box?
- **Reconciliation model**: Can the candidate explain the declarative desired-state-vs-actual-state loop that underpins everything in Kubernetes?
- **Container runtime internals**: Does the candidate understand that containers are Linux kernel primitives (namespaces, cgroups), not lightweight VMs?
- **Networking model**: Can the candidate explain how a pod gets an IP, how Services route traffic, and where CNI fits in?
- **Production awareness**: Does the candidate understand admission controllers, RBAC, probes, rolling updates, and graceful shutdown?

A staff engineer running services on Kubernetes must be able to debug at every layer — from the API server audit log to the CNI plugin's route table.

## How to Approach

- **Start at the client**: kubectl does meaningful work before the request hits the API server. Client-side validation, serialization, kubeconfig resolution.
- **Walk through the API server pipeline**: Authentication, authorization, admission controllers, etcd persistence. Each is a potential failure point.
- **Follow the controller chain**: Deployment controller creates ReplicaSet, ReplicaSet controller creates Pods. Understanding this chain explains how Kubernetes composes complex behavior from simple controllers.
- **Cover scheduling as a constraint satisfaction problem**: Filtering and scoring phases. Resource requests, affinity, taints, topology spread.
- **End with the data plane**: Container runtime, CNI networking, probes, and Service endpoint registration. This is where pods actually start serving traffic.

## The Walkthrough

### Step 1: kubectl Client-Side Processing

When you run `kubectl apply -f deployment.yaml`, kubectl performs several operations before making any API call:

1. **Reads the YAML file** and parses it into an internal object representation
2. **Client-side validation**: Checks the object against known OpenAPI schemas for the Kubernetes API version. Catches obvious errors (unknown fields, wrong types) without a network round-trip.
3. **Resolves the API server endpoint**: Reads `~/.kube/config` (or the file specified by `$KUBECONFIG`). Selects the current context, which specifies the cluster (API server URL), user (credentials), and namespace.
4. **Serializes to JSON**: Kubernetes API server speaks JSON (and protobuf internally). The YAML is converted to JSON for the HTTP request.
5. **Sends the HTTP request**: For `kubectl apply`, this is a PATCH request using **server-side apply** (Kubernetes 1.22+) or a strategic merge patch. The URL is constructed from the object's group, version, and kind: `PATCH /apis/apps/v1/namespaces/default/deployments/my-app`.

The `kubectl apply` mechanism also stores the last-applied configuration as an annotation on the object (`kubectl.kubernetes.io/last-applied-configuration`), enabling three-way merge diffs on subsequent applies.

#### What can go wrong

- **Kubeconfig misconfiguration**: Wrong cluster context selected. The request goes to the wrong cluster — or to a non-existent API server.
- **Client-server version skew**: kubectl supports +/- 1 minor version skew with the API server. Running kubectl 1.28 against a 1.25 cluster may use APIs that don't exist.
- **Invalid YAML**: Syntax errors in the YAML file are caught here, before any network I/O.

### Step 2: API Server — Authentication

The API server receives the HTTPS request and must verify the caller's identity. Kubernetes supports multiple authentication mechanisms, evaluated in order:

- **Client certificates** (X.509): The most common method for kubectl. The client certificate's Common Name (CN) becomes the username, and Organization (O) fields become groups. The certificate is validated against the API server's configured CA.
- **Bearer tokens**: Static tokens, bootstrap tokens, or service account tokens (JWTs signed by the API server). Service account tokens are how pods authenticate to the API server.
- **OpenID Connect (OIDC)**: Delegates authentication to an external identity provider (Google, Okta, Azure AD). The API server validates the OIDC ID token's signature and extracts user/group claims.
- **Webhook token authentication**: Forwards the token to an external webhook for validation.

The authentication step produces a username and a set of groups. If no authenticator accepts the request, it's rejected with 401 Unauthorized.

#### What can go wrong

- **Expired certificates**: Client certificates have an expiration date. kubeadm-generated certs expire after 1 year. When they expire, all kubectl commands fail. Certificate rotation must be automated.
- **Service account token expiration**: Bound service account tokens (projected volumes) expire and are rotated automatically. Legacy token secrets do not expire — a security risk.

### Step 3: API Server — Authorization (RBAC)

After authenticating the user, the API server checks whether they are authorized to perform this specific action. Kubernetes uses **Role-Based Access Control (RBAC)** as the primary authorization mode.

The authorization decision evaluates:
- **Subject**: Who is making the request (user, group, or service account)
- **Verb**: What action (`get`, `list`, `create`, `update`, `patch`, `delete`)
- **Resource**: What type of object (`deployments`, `pods`, `services`)
- **Namespace**: Which namespace (for namespaced resources)

RBAC uses four object types:
- **Role**: Grants permissions within a single namespace
- **ClusterRole**: Grants permissions cluster-wide
- **RoleBinding**: Binds a Role (or ClusterRole) to a subject in a namespace
- **ClusterRoleBinding**: Binds a ClusterRole to a subject cluster-wide

For our deployment apply, the user needs `patch` permission on `deployments` in the `apps` API group within the `default` namespace. If denied, the API server returns 403 Forbidden.

#### What can go wrong

- **Overly permissive cluster-admin bindings**: Giving `cluster-admin` to service accounts or CI/CD pipelines violates the principle of least privilege. A compromised pipeline can delete any resource in any namespace.
- **Missing RBAC for custom resources**: CRDs (Custom Resource Definitions) need explicit RBAC rules. Forgetting to create them means controllers can't manage their custom objects.

### Step 4: API Server — Admission Controllers

After authorization, the request passes through **admission controllers** — plugins that can validate and/or mutate the object before it's persisted. There are two phases:

**Mutating admission webhooks** (run first):
- Can modify the object. Common uses:
  - **Istio sidecar injection**: Adds an Envoy proxy container to every pod spec
  - **Default resource limits**: A `LimitRange` admission controller sets CPU/memory requests and limits if the pod spec omits them
  - **Image policy**: Rewrite image tags to use a private registry mirror or pin to a digest
  - **Label injection**: Add standard labels (team, environment, cost-center) for observability and cost tracking

**Validating admission webhooks** (run second):
- Can reject but not modify. Common uses:
  - **ResourceQuota**: Rejects if the namespace would exceed its allocated CPU/memory quota
  - **PodSecurity Standards** (PSS/PSA): Enforces security baselines — blocks privileged containers, host networking, or root UIDs
  - **OPA/Gatekeeper policies**: Custom policy enforcement — "all images must come from our approved registry," "all deployments must have resource limits"

Both phases can include built-in admission controllers and external webhook-based controllers.

#### What can go wrong

- **Webhook timeout**: If an external admission webhook is unavailable or slow, and `failurePolicy=Fail`, all matching API requests are rejected. This can lock out the entire cluster. Setting `failurePolicy=Ignore` avoids lockout but bypasses policy enforcement.
- **Mutating webhook conflicts**: Multiple mutating webhooks can modify the same fields, creating order-dependent behavior. Kubernetes runs them in alphabetical order by webhook name, but this is fragile.
- **ResourceQuota rejection**: The namespace has reached its quota. The deployment creation succeeds (it's just metadata), but the pod creation fails later when the ReplicaSet controller tries to create pods.

### Step 5: API Server — Persistence to etcd

The validated, mutated Deployment object is serialized (typically to protobuf) and written to **etcd** — Kubernetes' distributed key-value store.

etcd uses the **Raft consensus protocol** for replication. A typical production etcd cluster has 3 or 5 members. A write must be acknowledged by a majority (quorum) of etcd members before it's considered committed. For 3 members, quorum is 2; for 5, quorum is 3.

The key in etcd follows the pattern: `/registry/deployments/default/my-app`. The value is the serialized Deployment object with all fields populated (including defaults set by admission controllers and the API server itself).

After etcd confirms the write, the API server:
1. Assigns a `resourceVersion` to the object (etcd's revision number — used for optimistic concurrency control)
2. Returns a `200 OK` (or `201 Created`) to kubectl with the full object
3. Notifies all **watchers** — controllers and other clients that have established watch connections for Deployments

kubectl displays: `deployment.apps/my-app configured`.

#### What can go wrong

- **etcd latency**: etcd performance is bounded by disk fsync latency. Running etcd on network-attached storage (e.g., EBS gp2) instead of local SSDs is the number one cause of slow Kubernetes control planes. etcd recommends < 10ms p99 disk fsync latency.
- **etcd data size**: etcd has a default space quota of 2GB (recommended max 8GB). Large clusters with many objects (especially Events, which are high-volume) can approach this limit. etcd compaction and defragmentation are required maintenance.
- **Split-brain**: etcd's Raft protocol prevents split-brain, but network partitions can make etcd unavailable if a quorum can't be reached. During an etcd outage, the API server can serve reads from cache but rejects all writes.

### Step 6: Deployment Controller — Creates ReplicaSet

The **Deployment controller** runs inside `kube-controller-manager` (a single binary containing dozens of controllers). It maintains a watch on all Deployment objects via the API server's watch API — a long-lived HTTP/2 stream that pushes change notifications.

When the Deployment controller sees the new or updated Deployment object:

1. Computes a **template hash** from the pod template spec (container image, env vars, resource limits, etc.)
2. Checks if a ReplicaSet with this template hash already exists
3. If not, creates a new ReplicaSet object via the API server:
   - Name: `my-app-<template-hash>` (e.g., `my-app-6d4f5b7c8f`)
   - Spec: `replicas=3`, pod template copied from the Deployment
   - Owner reference: Points back to the Deployment (for garbage collection)
4. If updating an existing Deployment (rolling update), creates the new ReplicaSet and begins scaling down the old one (more on this in Step 13)

The Deployment controller does NOT create pods directly. It only manages ReplicaSets. This separation of concerns enables rollback — the old ReplicaSet (scaled to 0) is preserved as a rollback target.

#### What can go wrong

- **Controller manager down**: If `kube-controller-manager` crashes or is partitioned from the API server, no controllers run. Existing pods keep running (the kubelet is independent), but no new pods are created, scaling doesn't happen, and failed pods are not replaced. The cluster appears frozen.
- **Too many ReplicaSet revisions**: Each Deployment update creates a new ReplicaSet. `revisionHistoryLimit` (default 10) controls how many old ReplicaSets are kept. Setting it too high wastes etcd storage.

### Step 7: ReplicaSet Controller — Creates Pods

The **ReplicaSet controller** watches for ReplicaSet changes. It compares the desired replica count (3) against the actual count of pods matching the ReplicaSet's label selector.

Current state: 0 matching pods. Desired state: 3 pods. The controller creates 3 Pod objects via the API server. Each Pod object contains:
- Metadata: name (`my-app-6d4f5b7c8f-abc12`), labels, owner reference to the ReplicaSet
- Spec: containers (image, ports, env, resource requests/limits, volume mounts), volumes, service account, security context
- Status: Phase = `Pending`, no `nodeName` assigned (unscheduled)

The pods exist as objects in etcd, but no actual containers are running yet. The pods are "unscheduled" — waiting for the scheduler to assign them to nodes.

#### What can go wrong

- **ResourceQuota exceeded**: The namespace's ResourceQuota may not have enough room for 3 new pods. The ReplicaSet controller logs events like `FailedCreate: exceeded quota`. The Deployment appears stuck with fewer than desired replicas.
- **Invalid pod spec**: If the pod spec references a non-existent ConfigMap, Secret, or PVC, the pods will be created but will fail to start (stuck in `Pending` or `ContainerCreating`).

### Step 8: Scheduler — Assigns Pods to Nodes

The **kube-scheduler** watches for Pod objects with no `spec.nodeName` (unscheduled pods). For each unscheduled pod, the scheduler runs a two-phase algorithm:

**Phase 1: Filtering** — Eliminates nodes that cannot run the pod:
- **Insufficient resources**: Node's allocatable CPU/memory minus existing pods' requests is less than this pod's requests
- **Taints without tolerations**: The node has a taint (e.g., `gpu=true:NoSchedule`) and the pod doesn't have a matching toleration
- **NodeSelector / nodeAffinity mismatch**: The pod requires specific node labels that this node doesn't have
- **PodAffinity / PodAntiAffinity violations**: The pod requires or forbids co-location with other pods based on labels and topology domains
- **TopologySpreadConstraints**: The pod must be spread across zones/nodes, and this node would violate the `maxSkew`

**Phase 2: Scoring** — Ranks the remaining feasible nodes (0-100):
- **LeastRequestedPriority**: Prefers nodes with the most available resources (spreads load)
- **BalancedResourceAllocation**: Prefers nodes where CPU and memory utilization ratios are similar (avoids nodes that are CPU-saturated but memory-idle)
- **InterPodAffinityPriority**: Scores based on soft affinity/anti-affinity rules
- **ImageLocalityPriority**: Prefers nodes that already have the container image cached (avoids image pull time)

**Phase 3: Binding** — The scheduler selects the highest-scoring node and updates the Pod's `spec.nodeName` via a binding API call. For our 3 pods, the scheduler typically spreads them across different nodes (due to default topology spread or anti-affinity).

#### What can go wrong

- **Unschedulable pods**: If no node passes filtering, the pod remains `Pending`. Common causes: insufficient cluster resources (need to scale the node pool), restrictive affinity rules, or all nodes tainted.
- **Resource fragmentation**: Individual nodes may have enough total resources, but not enough contiguous allocatable resources due to many small pods consuming fragments. The cluster needs more headroom than the sum of pod requests suggests.
- **Scheduler thrashing with preemption**: If priority-based preemption is enabled, high-priority pods can evict lower-priority pods, which may then evict even lower-priority pods, creating cascading evictions.

### Step 9: Kubelet — Container Image Pull

The **kubelet** on the assigned node watches for Pods assigned to its node (filtered by `spec.nodeName`). When it sees the new pod:

1. Creates a **pod sandbox** — a minimal pause container that holds the network namespace. All containers in the pod share this network namespace (same IP, same localhost).
2. For each container in the pod spec, evaluates the **image pull policy**:
   - `Always`: Pull the image from the registry every time (used for `latest` tags)
   - `IfNotPresent`: Pull only if the image isn't in the local cache (used for specific tags/digests)
   - `Never`: Only use locally cached images
3. Authenticates with the container registry using **imagePullSecrets** (a Kubernetes Secret containing registry credentials) or node-level credentials (e.g., IAM roles on cloud providers)
4. Pulls the image layers. Container images are layered — if the base image layers are already cached, only the application layer(s) need to be downloaded.

#### What can go wrong

- **ImagePullBackOff**: The image doesn't exist, the tag is wrong, the registry is unreachable, or credentials are invalid. The kubelet retries with exponential backoff, and the pod shows `ImagePullBackOff` status.
- **Slow image pulls**: Large images (1GB+) take significant time to pull, especially across regions. This directly increases pod startup time. Multi-stage builds and distroless base images reduce image size.
- **Registry rate limiting**: Docker Hub enforces pull rate limits (100 pulls/6h for anonymous, 200 for authenticated). In large clusters pulling on every node simultaneously, you hit this limit. Use a private registry mirror.

### Step 10: Container Runtime — Process Isolation

The kubelet calls the container runtime via the **Container Runtime Interface (CRI)** — a gRPC API. Common runtimes: **containerd** (most common), **CRI-O** (Red Hat/OpenShift).

containerd delegates to **runc** (the OCI-compliant low-level runtime) to create the actual container. runc creates the container using Linux kernel primitives:

**Namespaces** (isolation of view):
- **PID namespace**: The container's processes see their own PID space. The entrypoint process is PID 1 inside the container.
- **NET namespace**: Isolated network stack (interfaces, routing table, iptables rules). Shared across all containers in the same pod.
- **MNT namespace**: Isolated filesystem mount points. The container sees only its own root filesystem.
- **UTS namespace**: Isolated hostname. The container can set its own hostname.
- **IPC namespace**: Isolated System V IPC and POSIX message queues.

**Cgroups** (resource limits and accounting):
- **CPU cgroup**: `requests` maps to CPU shares (proportional scheduling), `limits` maps to CPU quota (hard throttling via CFS bandwidth control). A container with `limits.cpu=1` can use at most 100ms of CPU time per 100ms period.
- **Memory cgroup**: `limits.memory` is a hard limit. If the container exceeds it, the kernel OOM-kills the process. `requests.memory` affects scheduling decisions and QoS classification.

**Overlay filesystem**: The container image layers are mounted as read-only lower layers. A writable upper layer captures filesystem modifications. This copy-on-write approach makes container startup fast — no data copying.

runc starts the entrypoint process (as specified in the container image's CMD/ENTRYPOINT or the pod spec's `command/args`). The container is now running.

#### What can go wrong

- **OOMKilled**: The container exceeds its memory limit. The kernel kills the process. The pod shows `OOMKilled` in its status. Fix: increase the memory limit, fix the memory leak, or tune the application's memory usage (JVM heap, Go GOGC, etc.).
- **CrashLoopBackOff**: The entrypoint process exits immediately (bad command, missing dependency, configuration error). Kubelet restarts it with exponential backoff (10s, 20s, 40s, up to 5 minutes).
- **CPU throttling**: If `limits.cpu` is set too low, the container is throttled by CFS bandwidth control. The process runs correctly but slowly. This is invisible unless you monitor `container_cpu_cfs_throttled_seconds_total`.

### Step 11: CNI Networking — Pod IP Assignment

The **CNI (Container Network Interface)** plugin is responsible for setting up networking for the pod. When the kubelet creates the pod sandbox, it invokes the CNI plugin chain:

1. **Allocates a pod IP** from the cluster's pod CIDR range (or from a cloud-specific pool)
2. **Creates a veth pair**: One end (`eth0`) goes into the pod's network namespace; the other end connects to the node's network bridge or routing table
3. **Configures routing**: The node must know how to route traffic to/from this pod IP

CNI plugin implementations vary significantly:

- **Overlay networks** (Flannel VXLAN, Calico VXLAN): Pod-to-pod traffic across nodes is encapsulated in an outer UDP/VXLAN header. Simple to set up but adds ~50 bytes of overhead and encap/decap CPU cost.
- **Native routing** (Calico BGP): Each node advertises its pod CIDR via BGP. No encapsulation — pod IPs are real routable IPs. Better performance but requires network infrastructure that supports BGP.
- **Cloud-native CNI** (AWS VPC CNI): Each pod gets a real VPC IP address from the node's ENI (Elastic Network Interface). No overlay, native VPC routing. Limited by ENI IP address capacity per instance type.

#### What can go wrong

- **IP address exhaustion**: The pod CIDR range runs out of IPs. New pods can't get assigned IPs and stay in `ContainerCreating`. With AWS VPC CNI, the limit is per-node (based on instance type's max ENI IPs).
- **CNI plugin crash**: If the CNI binary crashes or times out, pod networking setup fails. The pod is stuck in `ContainerCreating` with a CNI error.
- **Cross-node routing misconfiguration**: If overlay tunnels are broken or BGP peering is down, pods on different nodes can't communicate. Services appear to work intermittently depending on which node the pods land on.

### Step 12: Probes and Traffic Routing

Once the container is running, the kubelet begins executing **probes**:

1. **Startup probe** (if configured): Runs first. Until it succeeds, liveness and readiness probes are disabled. Used for slow-starting applications (e.g., JVM warmup, large model loading). If the startup probe fails `failureThreshold` times, the container is killed and restarted.

2. **Liveness probe**: Checks if the application is alive. Failure means the process is hung or deadlocked — kubelet kills and restarts the container. Common implementations: HTTP GET to `/healthz`, TCP socket check, or exec a command inside the container.

3. **Readiness probe**: Checks if the application is ready to serve traffic. Failure means the pod is temporarily unable to serve (warming cache, loading data, upstream dependency down). The pod is removed from Service endpoints but NOT restarted.

When the readiness probe passes, the pod transitions to `Ready` condition = `True`. The **Endpoints controller** (watching for pod readiness changes) adds the pod's IP and port to the Endpoints (or EndpointSlice) object associated with the matching Service.

Traffic routing is then updated by one of:
- **kube-proxy (iptables mode)**: Programs iptables rules on every node. Service ClusterIP traffic is DNAT'd to a randomly selected backend pod IP. Works but creates O(n) iptables rules for n endpoints.
- **kube-proxy (IPVS mode)**: Uses Linux IPVS (IP Virtual Server) for load balancing. O(1) lookup performance regardless of endpoint count. Supports multiple load balancing algorithms (round-robin, least connections, etc.).
- **eBPF dataplane (Cilium)**: Replaces kube-proxy entirely. eBPF programs attached to the network stack perform load balancing in-kernel. Lowest latency, best observability, most complex to operate.

The pod is now receiving traffic.

#### What can go wrong

- **Liveness probe too aggressive**: If the liveness probe timeout is shorter than the application's occasional GC pause or slow query, the kubelet kills a perfectly healthy container. This causes unnecessary restarts and potential cascading failures.
- **Missing readiness probe**: Without a readiness probe, the pod is considered ready as soon as the container starts. Traffic arrives before the application is initialized, causing errors. Every production pod should have a readiness probe.
- **Readiness probe checking downstream dependencies**: If the readiness probe fails when a database is down, ALL pods become not-ready simultaneously. The Service has zero endpoints. No traffic is served, even for requests that don't need the database. Readiness probes should check local state, not transitive dependencies.

### Step 13: Rolling Update (If Updating an Existing Deployment)

If this `kubectl apply` updates an existing Deployment (e.g., new container image version), the Deployment controller orchestrates a **rolling update**:

1. Creates a **new ReplicaSet** (with the new pod template hash)
2. Scales up the new ReplicaSet by `maxSurge` pods (default 25% of desired replicas, rounded up)
3. Waits for the new pods to become Ready
4. Scales down the old ReplicaSet by `maxUnavailable` pods (default 25%, rounded down)
5. Repeats until the new ReplicaSet has all desired replicas and the old ReplicaSet has 0

**Graceful shutdown of old pods**:
1. The pod is marked for deletion. Its readiness probe fails (or the Endpoints controller removes it proactively).
2. kube-proxy/eBPF removes the pod from Service endpoints. New connections go to other pods.
3. The kubelet sends **SIGTERM** to the container's PID 1 process.
4. The application has `terminationGracePeriodSeconds` (default 30 seconds) to finish in-flight requests and shut down cleanly.
5. After the grace period, the kubelet sends **SIGKILL** — forceful termination.

#### What can go wrong

- **No SIGTERM handler**: If the application doesn't handle SIGTERM, it continues serving until SIGKILL. In-flight requests are terminated abruptly. Always handle SIGTERM for graceful shutdown.
- **Race condition between endpoint removal and SIGTERM**: There's a small window where the pod has received SIGTERM but kube-proxy hasn't updated its iptables rules yet. New connections still arrive at the dying pod. The mitigation: add a `preStop` lifecycle hook with a short sleep (e.g., 5 seconds) before the application starts shutting down, giving kube-proxy time to update.
- **Deployment stuck on rollout**: If new pods never become Ready (bad image, failing health checks, misconfiguration), the rolling update stalls. `progressDeadlineSeconds` (default 600 seconds) controls when the Deployment reports a timeout. Use `kubectl rollout undo` to roll back.

## Key Insights

<details>
<summary>Click to reveal after attempting the exercise</summary>

1. **Kubernetes is a reconciliation loop, not an imperative system**: You declare desired state (3 replicas of my-app), and controllers continuously compare desired vs actual and take corrective action. This is why Kubernetes is self-healing: if a node dies and pods disappear, the ReplicaSet controller notices the actual count is below desired and creates replacement pods. Understanding the reconciliation model is the key to understanding every Kubernetes behavior — from autoscaling to garbage collection to rolling updates.

2. **The API server + etcd is a database with event-driven triggers**: etcd is the durable storage layer, the API server is the validation and query layer, and controllers are event-driven subscribers that react to state changes. This analogy helps you reason about consistency (etcd's Raft protocol), performance (etcd fsync latency is your control plane latency floor), and failure modes (etcd quorum loss = control plane is read-only). Kubernetes' design is fundamentally a distributed database with specialized stored procedures (controllers).

3. **The scheduler is a constrained bin-packing optimizer**: It's not simply "find a node with space." It evaluates resource requests, affinity/anti-affinity rules, topology spread constraints, taints/tolerations, and custom scoring plugins. Poor scheduling causes noisy-neighbor problems (CPU/memory contention), unbalanced clusters (some nodes overloaded while others idle), and availability risks (all replicas on the same node/zone). Setting proper resource requests and topology constraints is one of the highest-leverage things an operator can do.

4. **Readiness vs liveness probes address different failure modes**: A liveness probe failure means "this process is broken, restart it" — the container is killed and restarted. A readiness probe failure means "this instance can't serve traffic right now, route around it" — the pod is removed from Service endpoints but keeps running. Misconfiguring these causes cascading outages: if liveness probes are too aggressive, healthy-but-slow pods get killed, increasing load on remaining pods, which then also fail their probes.

5. **Container isolation is Linux kernel primitives, not virtualization**: Namespaces isolate what a process can see (PID, network, filesystem), cgroups limit what resources it can use (CPU, memory), and overlay filesystems provide efficient copy-on-write layers. There's no hypervisor, no hardware-level isolation. This is why container escapes are a real security concern — a kernel vulnerability can break out of namespace isolation. It also explains why Kubernetes can start a pod in seconds (no VM boot), and why host-level monitoring sees all container processes.

6. **The CNI plugin is where most Kubernetes networking complexity lives**: Kubernetes guarantees that every pod gets a unique IP and can reach every other pod without NAT. How that guarantee is implemented varies enormously: overlay encapsulation, BGP route distribution, cloud-native VPC integration, or eBPF-based dataplanes. Each choice affects performance (encap overhead), debuggability (can you tcpdump real traffic?), scalability (IP address exhaustion), and security (network policy enforcement). When networking breaks in Kubernetes, understanding the specific CNI implementation is essential for debugging.

</details>

## Connections

- **Theory modules**: [[../../../part_1_foundations/01_operating_systems/01_processes/processes|Processes]], [[../../../part_1_foundations/01_operating_systems/03_concurrency/concurrency|Concurrency]], [[../../../part_1_foundations/04_distributed_systems/04_consensus/consensus|Consensus (etcd/Raft)]], [[../../../part_1_foundations/02_networking/01_fundamentals/fundamentals|Networking Fundamentals]]
- **Building blocks**: [[../../../part_3_building_blocks/07_building_blocks/01_load_balancing|Load Balancing]], [[../../../part_3_building_blocks/07_building_blocks/10_service_mesh|Service Mesh]]
- **Related deep-dives**: [[../03_your_system_is_broken/partial_failure|Partial Failure Scenarios]]
- **Design exercises**: [[../../08_high_level_design/10_distributed_task_queue|Distributed Task Queue]], [[../../08_high_level_design/07_llm_inference_platform|LLM Inference Platform (GPU Scheduling)]]
