# Design: Video Transcoding Pipeline

## Brief

Design a video transcoding and delivery pipeline — like YouTube's processing backend, Netflix's encoding pipeline, or TikTok's upload pipeline — that takes uploaded videos, transcodes them into multiple formats/resolutions/bitrates for adaptive streaming (HLS/DASH), and serves them via CDN. The system handles everything from "user clicks upload" to "video plays on any device."

## Before You Begin

Spend 5 minutes thinking about:
- Why can't you just serve the original uploaded video file? Why do you need multiple resolutions, bitrates, and codecs?
- A 2-hour movie transcoded into 6 resolutions × 3 codecs = 18 variants. If transcoding one variant takes 2 hours on one machine, how do you make all 18 available within minutes?
- What's the difference between HLS and DASH? Why does adaptive bitrate streaming exist — what problem does it solve?
- GPUs are 10-100x faster than CPUs for video encoding, but 5-10x more expensive per hour. When is the trade-off worth it?
- How does Netflix achieve better quality at lower bitrate than YouTube for the same content? (Hint: per-title encoding)

## Requirements

### Functional Requirements
1. Accept video uploads up to 128GB with resumable, chunked upload support
2. Transcode uploaded videos into a configurable resolution ladder (240p, 360p, 480p, 720p, 1080p, 4K) across multiple codecs (H.264, H.265, VP9, AV1)
3. Generate HLS and/or DASH manifests with adaptive bitrate (ABR) segments for playback
4. Apply per-title encoding: analyze source content to compute an optimal bitrate ladder per video
5. Generate thumbnails, preview sprites, and video previews at configurable intervals
6. Report upload and processing progress in real-time to the user
7. Support priority processing: live events and premium content ahead of user-generated uploads
8. Provide quality assurance — automated VMAF/SSIM scoring to verify encode quality meets thresholds

### Non-Functional Requirements
- **Time to first play**: Users should be able to start watching a low-resolution version within 30 seconds of upload completion (fast path)
- **Full pipeline completion**: All resolution/codec variants ready within 15 minutes for a 10-minute video
- **Throughput**: Process 500+ hours of video uploaded per minute (YouTube scale)
- **Reliability**: No uploaded video is lost — at-least-once processing with deduplication
- **Cost efficiency**: >80% of transcoding compute on spot/preemptible instances
- **Quality**: Encoded output within 2 VMAF points of the quality target for each resolution-bitrate pair

### Out of Scope
- Live streaming / real-time transcoding (this is VOD / on-demand processing)
- Content moderation and copyright detection (assume a separate system handles this)
- Player-side ABR algorithm (client-side bitrate selection logic)
- DRM (Digital Rights Management) encryption
- Audio-only transcoding (podcasts, music)

## Scale Parameters

- **Video uploads per minute**: ~500 hours of content (YouTube scale)
- **Average video duration**: 7 minutes (heavily skewed: 80% are <5 min, 1% are >1 hour)
- **Average source file size**: 1.5 GB (ranges from 10 MB to 128 GB)
- **Resolution ladder**: 6 resolutions × 2-4 codecs = 12-24 variants per video
- **Segment duration**: 4-6 seconds per HLS/DASH segment
- **GPU fleet**: ~15,000 GPUs (mix of NVIDIA T4, A100, H100) plus ~50,000 CPU-only instances
- **Raw upload storage**: ~5 PB/day of incoming video
- **Transcoded output storage**: ~3 PB/day (compressed more efficiently than source, but many variants)
- **Total stored video**: ~1 EB (exabyte) across all content
- **Spot instance preemption rate**: ~5% of jobs interrupted, requiring automatic retry

## Design Sections

### 1. Upload and Ingestion

Think about: Users upload videos of vastly different sizes over varying network conditions. The upload must be resumable (don't restart a 50GB upload after a hiccup at 49GB), deduplicated (uploading the same file twice shouldn't process it twice), and fast.

Consider:
- Chunked, resumable upload protocol: split the file into fixed-size chunks (4-16 MB), upload each independently, resume from the last successful chunk on failure. Google's Resumable Upload protocol and tus.io are standards.
- Upload deduplication: hash the source file (SHA-256 of first + last chunks + file size) to detect duplicate uploads before processing
- Virus/malware scanning: scan uploaded files before processing. Where in the pipeline does this happen?
- Upload endpoint location: accept uploads at the nearest edge PoP (reduce upload time) then transfer to the transcoding datacenter
- Metadata extraction: probe the source file (FFprobe) for codec, resolution, bitrate, duration, audio tracks, subtitles. This metadata drives the transcoding DAG.

**Interviewer follow-up**: "A user uploads a 50GB 4K video on a mobile connection that drops intermittently. They've uploaded 48GB over 4 hours. How does your resumable upload handle this without re-uploading the entire file? What's the minimum metadata the client must track?"

**Interviewer follow-up**: "A creator uploads the same video to two different accounts (re-upload for a collab). Should your system detect this cross-user duplicate? What about a video that's 99% identical but with a different intro — is that a duplicate?"

### 2. Transcoding Pipeline

Think about: Transcoding is the core compute-intensive operation. A single video must be encoded into 12-24 variants (resolution × codec combinations). The critical insight: you can split the source into temporal segments and transcode each segment independently in parallel across many machines.

Consider:
- Segment-parallel transcoding: split the source video into 2-4 second segments (on keyframe boundaries). Each segment is transcoded independently. Concatenate the transcoded segments into the final output. This is embarrassingly parallel.
- Resolution ladder: not every video needs 4K encoding. A 480p source video shouldn't generate a 4K variant. Analyze the source resolution and skip unnecessary upscaling.
- Codec selection: H.264 (widest compatibility), H.265/HEVC (50% smaller at same quality but slower to encode), VP9 (royalty-free, used by YouTube), AV1 (best compression, slowest encoding — 10-100x slower than H.264). Trade-off: encoding cost vs. CDN bandwidth savings.
- Bitrate control: constant quality (CRF) vs. constant bitrate (CBR) vs. variable bitrate (VBR). CRF targets perceptual quality; CBR targets bandwidth predictability; VBR balances both.
- Two-pass encoding: first pass analyzes complexity, second pass allocates bits. Better quality than single-pass but 2x compute cost.

**Interviewer follow-up**: "You split a video into 1,000 segments and transcode each independently. At segment boundaries, there can be visual artifacts (brightness jumps, color shifts). How do you ensure seamless concatenation? What's the role of keyframes and scene detection in segment splitting?"

**Interviewer follow-up**: "AV1 produces 30% better compression than H.265, saving significant CDN bandwidth. But encoding AV1 is 10-100x slower than H.264. When is the trade-off worth it? How do you decide which videos get AV1?"

### 3. Adaptive Bitrate Packaging

Think about: The transcoded output must be packaged into an adaptive bitrate (ABR) streaming format — HLS (Apple) or DASH (MPEG) — so the player can switch between quality levels based on network conditions.

Consider:
- Manifest generation: the HLS master playlist (`.m3u8`) lists all available resolution/bitrate variants. Each variant has its own media playlist listing segment URLs. DASH uses MPD (Media Presentation Description) files.
- Segment packaging: each variant is split into 4-6 second segments (`.ts` for HLS, `.m4s` for DASH). Segments must be independently decodable (start with a keyframe).
- Per-title encoding (Netflix's innovation): analyze the source content's visual complexity. Animated content (low complexity) looks good at 1.5 Mbps; action movies (high complexity) need 4 Mbps at the same resolution. Compute an optimal bitrate per resolution per title, rather than using a fixed global ladder.
- Packaging after transcode vs. on-the-fly: package segments during transcoding (simpler, one-time cost) or use a packager that segments on demand from a mezzanine file (flexible but adds serving-time compute).
- Audio tracks and subtitles: multiple audio tracks (languages) and subtitle tracks must be aligned with video segments in the manifest.

**Interviewer follow-up**: "Per-title encoding requires an analysis pass before the main encode to determine the optimal bitrate ladder. This adds time. For a 10-minute video, the analysis might take 5 minutes. How do you prevent this from doubling the time to first play?"

**Interviewer follow-up**: "Your bitrate ladder has 6 resolution-bitrate pairs. A user on a mobile network with 1.5 Mbps available bandwidth should get 480p at 1.2 Mbps. But you don't have a 480p@1.2Mbps variant — your closest options are 480p@1.5Mbps and 360p@0.8Mbps. How do you design the bitrate ladder to minimize these gaps?"

### 4. Job Orchestration and Resource Management

Think about: Transcoding a single video requires a DAG of tasks: upload → probe → analyze (per-title) → split → transcode (N parallel) → concatenate → package → quality check → publish. This DAG must be orchestrated reliably across a fleet of heterogeneous machines (CPU, GPU, spot, on-demand).

Consider:
- DAG orchestration: each video creates a workflow DAG. Temporal, Airflow, or a custom workflow engine manages task dependencies, retries, and checkpointing.
- GPU scheduling: GPUs are expensive and must be fully utilized. Bin-pack transcoding jobs onto GPUs based on VRAM requirements and compute intensity. H.265 encoding benefits more from GPU acceleration than H.264.
- Spot/preemptible instance utilization: transcoding is fault-tolerant (a preempted segment can be re-encoded on another machine). Use spot instances for 60-80% cost savings. Netflix runs ~90% of encoding on spot instances.
- Priority queues: live events and premium content go to the fast lane. User-generated 30-second clips go to the economy lane. Resource allocation follows priority.
- Autoscaling: scale the worker fleet based on queue depth and job wait time. Scale down during off-peak hours (uploads are diurnal — peak in evenings, low overnight).
- Checkpointing: for long-running transcodes (1-hour video at 4K), checkpoint progress so a preempted job resumes from the last completed segment, not from scratch.

**Interviewer follow-up**: "You have 15,000 GPUs and 50,000 CPU instances. A surge of uploads creates a queue of 100,000 pending transcode jobs. How do you decide which jobs go to GPU vs. CPU? H.265 on GPU is 5x faster than on CPU but GPU time is 3x more expensive. What's your scheduling strategy?"

**Interviewer follow-up**: "A spot instance is preempted mid-segment. The segment was 80% complete. Do you save the partial work, or re-encode the entire segment on another machine? What factors influence this decision?"

### 5. Storage Strategy

Think about: The pipeline produces massive amounts of data: source uploads, intermediate files (segments), transcoded outputs, manifests, and thumbnails. Each has different access patterns and lifecycle requirements.

Consider:
- Source storage: the original uploaded file is stored in blob storage (S3/GCS) for potential re-encoding. Retention: 30-90 days for re-encode capability, then delete (or keep permanently for premium content).
- Transcoded output storage: all resolution/codec variants stored in blob storage, served via CDN. This is the largest storage cost.
- CDN cache warming: popular videos (new uploads from popular creators) should be pre-warmed in CDN caches at PoPs near their audience before the publish notification goes out.
- Cold storage for unpopular content: 90% of views go to <1% of videos. Move rarely-accessed variants to cold storage (S3 Glacier) and transcode on-demand if accessed.
- Intermediate file cleanup: transcoded segments, probe outputs, and analysis files should be deleted after the pipeline completes. Lingering temp files are a significant cost at scale.
- Content-addressed storage: identical segments (from re-uploads or duplicate detection) can share storage via content-addressable keys (hash of segment content).

**Interviewer follow-up**: "A video has 18 transcoded variants. 3 variants (720p H.264, 1080p H.264, 480p H.264) account for 95% of views. The other 15 variants (4K, AV1, VP9) are rarely watched. How do you reduce storage costs without degrading the viewing experience for the rare user who needs 4K AV1?"

**Interviewer follow-up**: "You store transcoded videos in S3 with CDN in front. A viral video gets 10M views in 1 hour. The CDN cache hit rate is 99.5%. That's still 50,000 origin hits/hour. Is this acceptable, or do you need a different strategy for viral content?"

### 6. Quality Assurance and Monitoring

Think about: Encoding quality must be verified automatically. A bad encode (blocky artifacts, color shifts, audio sync issues) that reaches millions of viewers is a major quality incident. You need automated checks before any video goes live.

Consider:
- VMAF (Video Multimethod Assessment Fusion): Netflix's perceptual quality metric that predicts human perception of video quality (0-100). Compare each encoded variant against the source. Threshold: VMAF > 80 for 720p, > 85 for 1080p.
- SSIM/PSNR: simpler mathematical quality metrics. Useful as quick checks but less aligned with human perception than VMAF.
- Audio sync verification: check that audio and video streams remain synchronized (drift < 40ms).
- Bitrate compliance: verify that the encoded output matches the target bitrate within tolerance.
- Playback testing: automatically attempt to play a sample of segments from each variant to verify decodability.
- Pipeline monitoring: track per-stage latency (upload → probe → transcode → package → publish), failure rates, queue depths, GPU utilization, encode quality distributions.

**Interviewer follow-up**: "VMAF comparison requires decoding both the source and the encoded output, then comparing frame-by-frame. For a 2-hour 4K video with 18 variants, that's 36 hours of VMAF computation. How do you make quality verification fast enough to not be the bottleneck?"

**Interviewer follow-up**: "Your automated quality check passes (VMAF > threshold), but users report visible banding artifacts in dark scenes. VMAF missed it because it optimizes for average quality across frames, not worst-case frames. How do you detect per-scene quality issues?"

## Key Trade-offs

The non-obvious decisions where reasonable engineers disagree:

1. **Encoding speed vs. compression efficiency** — Fast encoding (single-pass, high CRF) gets the video to viewers quickly but uses more CDN bandwidth. Slow encoding (two-pass, low CRF, AV1) takes longer but saves 30-50% bandwidth, which compounds across millions of views. YouTube's approach: fast encode for initial availability (H.264, single-pass), then re-encode with better codecs (VP9, AV1) in the background for popular videos.

2. **Codec breadth vs. encoding cost** — Supporting more codecs (H.264 + H.265 + VP9 + AV1) provides better quality and bandwidth savings for users whose devices support newer codecs. But each additional codec multiplies encoding compute by 1x. AV1 alone costs 10-100x more compute than H.264. The pragmatic approach: H.264 as the universal baseline, VP9/AV1 only for popular content where bandwidth savings justify the encoding cost.

3. **Per-title encoding vs. fixed bitrate ladder** — Per-title encoding produces objectively better quality-per-bit but requires an analysis pass that adds time and compute cost. For a platform like YouTube with 500 hours/min of uploads, per-title analysis on every video is expensive. Netflix invests in per-title because their catalog is smaller (~15,000 titles) and each title gets millions of views, so the bandwidth savings are enormous. YouTube uses a fixed ladder for most content and per-title optimization for premium content.

4. **Segment duration: short (2s) vs. long (6s)** — Short segments enable faster ABR adaptation (the player can switch quality every 2 seconds) and lower startup latency. But short segments increase the number of HTTP requests, manifest size, and storage overhead (more segment files, more CDN cache entries). The industry has converged on 4-6 seconds as the sweet spot, with 2-second segments for low-latency scenarios.

5. **GPU vs. CPU vs. custom ASICs for encoding** — GPUs (NVENC) are fastest but produce lower quality per bit compared to CPU encoders (x264, x265, SVT-AV1). Custom ASICs (Google's VCU, Amazon's Nitro) offer fixed-function encoding at high throughput and low cost but limited codec flexibility. The best approach depends on volume: CPU for quality-critical content, GPU for throughput-critical pipelines, ASICs for cost optimization at extreme scale.

## Evaluation Rubric

What a strong answer addresses:

- [ ] Designs a resumable, chunked upload system for large files with deduplication
- [ ] Explains segment-parallel transcoding and why it makes large-file encoding tractable
- [ ] Describes the resolution/codec/bitrate matrix and how per-title encoding optimizes it
- [ ] Designs a job orchestration DAG with specific pipeline stages and dependency management
- [ ] Addresses GPU scheduling and the GPU vs. CPU encoding trade-off
- [ ] Discusses spot instance utilization with checkpointing and automatic retry
- [ ] Explains HLS/DASH manifest generation and adaptive bitrate segment packaging
- [ ] Designs a "fast path" for time to first play alongside the full encoding pipeline
- [ ] Addresses storage strategy with lifecycle policies and cold storage for unpopular content
- [ ] Includes automated quality verification (VMAF/SSIM) as a pipeline gate

## Key Insights

<details>
<summary>Click to reveal after attempting the exercise</summary>

1. **Segment-parallel transcoding transforms video encoding from a serial bottleneck into an embarrassingly parallel problem.** A 2-hour video split into 4-second segments produces ~1,800 segments. Each segment can be transcoded independently on a separate machine. With 100 machines, the 2-hour video is transcoded in ~72 seconds of wall-clock time (1,800 segments / 100 machines × processing overhead). This parallelism applies per variant — encoding 18 variants of 1,800 segments creates ~32,400 independent tasks. The key requirement: segments must be split on keyframe boundaries so each segment starts with a complete reference frame and can be decoded independently. Scene detection algorithms identify natural scene boundaries for optimal splitting. Netflix's Cosmos encoding system uses this approach to encode their entire catalog across thousands of machines.
   - *Pattern Tags*: [[../../part_1_foundations/04_distributed_systems/05_batch_processing/batch_processing|Batch Processing (embarrassingly parallel)]], [[../../part_1_foundations/01_operating_systems/01_processes/processes|Processes (GPU process scheduling)]], Scaling Writes

2. **Per-title encoding (Netflix's innovation) saves 20-50% CDN bandwidth by computing optimal bitrate ladders based on content complexity.** A fixed bitrate ladder assigns the same bitrate-per-resolution to all content. But an animated show with flat colors and simple motion looks perfect at 1.5 Mbps @ 1080p, while a dark action scene with rain and explosions needs 4+ Mbps at the same resolution. Per-title analysis encodes the source at many quality-bitrate combinations, measures VMAF for each, and selects the Pareto-optimal bitrate for each resolution — the lowest bitrate that achieves the quality target. Netflix reports that per-title encoding saved them billions in CDN costs. The trade-off: the analysis pass adds 50-100% compute cost, which is justified only when the content will be viewed enough times that bandwidth savings exceed the extra encoding cost.
   - *Pattern Tags*: [[../../part_3_building_blocks/07_building_blocks/06_cdns_edge|CDNs/Edge (bandwidth optimization)]], [[../../part_3_building_blocks/07_building_blocks/09_blob_storage|Blob Storage (storage efficiency)]], Scaling Reads

3. **The resolution/codec/bitrate matrix explosion is the central resource planning problem: 6 resolutions × 4 codecs × variable bitrate = hundreds of potential variants per video.** In practice, you don't encode all combinations. The ladder is constrained: H.264 for all resolutions (universal compatibility), VP9/AV1 for 720p+ only (newer codecs waste effort on low resolutions where quality gains are minimal), and per-title optimization selects the actual bitrate per resolution. YouTube encodes ~8-10 variants per video (H.264 at all resolutions + VP9 at 720p+). Netflix encodes ~12-18 variants (H.264 + H.265 + AV1 at resolutions from 240p to 4K). The decision of which codecs to support for which content is a business decision balancing device compatibility, encoding cost, and CDN bandwidth.
   - *Pattern Tags*: [[../../part_3_building_blocks/07_building_blocks/06_cdns_edge|CDNs/Edge (variant selection)]], [[../../part_3_building_blocks/07_building_blocks/04_databases_at_scale|Databases at Scale (metadata management)]], Handling Large Blobs

4. **GPU scheduling for transcoding is fundamentally different from CPU scheduling — GPUs are expensive, limited, and must be fully utilized.** A GPU can encode H.265 5-10x faster than a CPU but costs 3-5x more per hour. The cost-per-encode is similar, but the time-to-completion is drastically better. GPU scheduling must bin-pack jobs: match job VRAM requirements and compute intensity to available GPU models (T4 for H.264/H.265, A100/H100 for AV1). Multiple small encoding jobs can share a GPU (MPS/MIG partitioning). The scheduler must minimize GPU idle time — a GPU sitting idle for 30 seconds between jobs at $2/hour is wasting money. Netflix's approach: GPUs for time-critical encoding (new releases, per-title analysis), CPUs for catalog re-encoding (not time-sensitive, optimize for cost).
   - *Pattern Tags*: [[../../part_1_foundations/01_operating_systems/01_processes/processes|Processes (GPU scheduling, bin packing)]], [[../../part_3_building_blocks/07_building_blocks/03_message_queues|Message Queues (priority queues)]], Dealing with Contention

5. **Cost optimization via spot instances: transcoding is uniquely suited for preemptible compute because it's fault-tolerant at the segment level.** If a spot instance is preempted mid-segment, only that segment needs to be re-encoded — not the entire video. With 4-second segments, the maximum wasted compute per preemption is the encoding time for one segment (~10-60 seconds). Netflix runs ~90% of encoding on spot instances, achieving 60-80% cost savings. The architecture requirements: (a) job state must be externalized (not in the worker's memory), (b) segments must be independently retryable, (c) the orchestrator must detect preemption within seconds and reschedule. The remaining 10% on on-demand instances handles time-critical jobs (live event VOD, takedown re-encodes) that can't tolerate preemption delays.
   - *Pattern Tags*: [[../../part_1_foundations/04_distributed_systems/05_batch_processing/batch_processing|Batch Processing (fault-tolerant compute)]], [[../../part_3_building_blocks/07_building_blocks/03_message_queues|Message Queues (job queue, retry)]], Multi-Step Processes

6. **The "time to first play" metric drives a two-track architecture: a fast path produces a watchable version in seconds while the full encoding pipeline runs in the background.** Users expect to start watching immediately after upload. The fast path: (a) transcode a single low-resolution variant (360p or 480p, H.264, single-pass, fast preset) — this takes 10-30 seconds for a 10-minute video. (b) Generate the HLS manifest with only this variant. (c) Publish the video as "playable in low quality." Meanwhile, the full pipeline encodes all variants in parallel. As each variant completes, update the manifest. The player's ABR logic automatically switches to higher quality as variants become available. YouTube uses this approach — you've probably noticed videos start in low quality and improve within minutes. The challenge: the fast-path and full-pipeline manifests must be merged seamlessly, and the CDN must invalidate the manifest cache as new variants are added.
   - *Pattern Tags*: [[../../part_3_building_blocks/07_building_blocks/05_api_design|API Design (progressive enhancement)]], [[../../part_3_building_blocks/07_building_blocks/06_cdns_edge|CDNs/Edge (manifest caching)]], Scaling Reads

</details>

## Connections

- **Theory modules**:
  - [[../../part_1_foundations/04_distributed_systems/05_batch_processing/batch_processing|Batch Processing]] — DAG orchestration, MapReduce-style segment-parallel processing, fault-tolerant batch compute
  - [[../../part_1_foundations/01_operating_systems/04_persistence/persistence|Persistence]] — blob storage for video segments, checkpointing for long-running jobs
  - [[../../part_1_foundations/01_operating_systems/01_processes/processes|Processes]] — GPU process scheduling, worker process lifecycle, bin-packing
  - [[../../part_1_foundations/04_distributed_systems/03_partitioning/partitioning|Partitioning]] — temporal partitioning of video into segments, distributing segments across workers
- **Building blocks**:
  - [[../../part_3_building_blocks/07_building_blocks/03_message_queues|Message Queues]] — job queue for transcoding tasks, priority-based dispatch
  - [[../../part_3_building_blocks/07_building_blocks/09_blob_storage|Blob Storage]] — source video storage, transcoded output storage, segment intermediates
  - [[../../part_3_building_blocks/07_building_blocks/06_cdns_edge|CDNs/Edge]] — video delivery, ABR manifest serving, cache warming for popular content
  - [[../../part_3_building_blocks/07_building_blocks/04_databases_at_scale|Databases at Scale]] — video metadata, encoding job state, quality metrics storage
- **Related exercises**:
  - [[10_distributed_task_queue|Design: Distributed Task Queue]] — transcoding jobs are tasks with GPU resource requirements and DAG dependencies
  - [[12_cdn_design|Design: Content Delivery Network]] — CDN delivery is the downstream of the transcoding pipeline (HLS/DASH segment serving)
  - [[07_llm_inference_platform|Design: LLM Inference Platform]] — similar GPU scheduling and resource management challenges
- **systems-forge modules**:
  - DAGs — transcoding pipeline workflow as a directed acyclic graph of tasks
  - Priority queues / heaps — job priority scheduling (premium content vs. UGC)
  - Bin packing — scheduling transcoding jobs onto heterogeneous GPU/CPU resources
  - Hash maps — content-addressed segment storage, deduplication index
