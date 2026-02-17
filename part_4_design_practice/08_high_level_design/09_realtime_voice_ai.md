# Design: Real-Time Voice AI System

## Brief

Design a real-time voice AI platform — like ElevenLabs, PlayHT, or Cartesia — that converts text to lifelike speech with ultra-low latency. The system supports voice cloning (generate speech in a custom voice from a few seconds of audio), streaming synthesis (audio starts playing before the full text is processed), and concurrent sessions for applications like AI phone agents, game NPCs, and accessibility tools. The core challenge: audio generation must be fast enough to feel conversational — any perceptible delay breaks the illusion.

## Before You Begin

Spend 5 minutes thinking about:
- What latency threshold makes speech feel "real-time"? (Hint: conversational turn-taking is ~200-500ms)
- How is streaming TTS different from batch TTS? What's the unit of streaming — words, sentences, audio chunks?
- Where does the GPU bottleneck shift for voice generation vs. text generation? (Hint: audio models produce many more output tokens per input token)
- How do you handle 10,000 concurrent synthesis sessions, each holding GPU memory?
- What's the role of voice cloning models — are they per-request or pre-computed?

## Requirements

### Functional Requirements
1. Text-to-speech synthesis with multiple pre-built voices and custom cloned voices
2. Streaming output: audio begins playing within 300ms of the first text input
3. Voice cloning: create a custom voice model from 10-30 seconds of reference audio
4. Support multiple output formats: raw PCM, MP3, Opus, WAV
5. SSML-like controls: speed, pitch, emphasis, pauses, pronunciation
6. Multi-language support (at least 10 languages) with accent and style control
7. WebSocket streaming API for real-time applications; REST API for batch synthesis

### Non-Functional Requirements
- **Latency**: Time-to-first-audio-byte <300ms (streaming mode), <500ms including network
- **Audio quality**: Indistinguishable from human speech for pre-built voices (MOS score >4.0)
- **Throughput**: Support 50,000 concurrent synthesis sessions at peak
- **Availability**: 99.9% uptime
- **Cost**: <$0.10 per minute of generated audio at scale

### Out of Scope
- Speech-to-text (ASR) — assume it's a separate service
- LLM text generation (the text input is already generated)
- Music generation
- Real-time voice conversion (changing voice during live speech)
- Audio post-processing (noise reduction, equalization)

## Scale Parameters

- **Concurrent synthesis sessions**: ~50,000 at peak
- **Audio minutes generated per day**: ~10M minutes
- **Average session duration**: 30 seconds (short-form) to 5 minutes (conversational agents)
- **Custom voice models**: ~500K cloned voices stored
- **TTS model size**: 500M-2B parameters (smaller than LLMs, but output is longer)
- **GPU fleet**: ~2,000 GPUs (mix of A100/H100, inference-optimized)
- **Audio output rate**: 24KHz sample rate, 16-bit — ~48KB/sec per stream uncompressed
- **Network bandwidth**: 50K concurrent × ~12KB/sec (Opus compressed) = ~600MB/sec aggregate

## Design Sections

### 1. TTS Model Architecture and Inference Pipeline

Think about: Modern TTS systems are typically multi-stage: a text encoder processes the input text, an acoustic model generates a mel-spectrogram (a time-frequency representation of audio), and a vocoder converts the spectrogram to a waveform. Each stage has different compute characteristics.

Consider:
- Pipeline stages: text normalization → phoneme conversion → acoustic model (mel-spectrogram) → vocoder (waveform)
- Autoregressive vs. non-autoregressive models: autoregressive (like Tacotron) generates spectrogram frames sequentially; non-autoregressive (like VITS, Matcha-TTS) generates in parallel — much faster
- Streaming generation: for autoregressive models, you can stream mel frames as they're produced; for non-autoregressive, you process in sentence chunks
- Voice conditioning: the voice identity is encoded as a speaker embedding vector (~256-512 dims) that conditions the acoustic model

**Interviewer follow-up**: "Your acoustic model is non-autoregressive — it generates the entire mel-spectrogram for a sentence in parallel, taking ~50ms. But the input arrives as a stream of tokens from an LLM. You don't know where the sentence ends. How do you chunk the input for parallel generation without adding perceptible latency?"

**Interviewer follow-up**: "The vocoder converts a mel-spectrogram (~100 frames/sec) to a waveform (24,000 samples/sec). This is a 240x expansion. What are the compute requirements? Can the vocoder run on CPU, or does it need GPU?"

### 2. Streaming Architecture and Chunk Strategy

Think about: The user (or their AI agent) sends text and expects audio to start playing almost immediately. But generating high-quality audio from a full sentence produces better results than generating from a few words. How do you balance latency with quality?

Consider:
- Sentence-level chunking: wait for a complete sentence, generate audio, stream the result. Latency = time to accumulate a sentence + generation time
- Sub-sentence chunking: generate audio for partial sentences (phrases, clauses). Lower latency but potential quality degradation at chunk boundaries (prosody breaks, unnatural pauses)
- Chunk overlap/crossfade: generate overlapping audio chunks and crossfade to eliminate boundary artifacts
- Buffering strategy: how much audio to buffer before starting playback (jitter buffer)
- End-to-end latency budget: text arrival → chunk accumulation (50-200ms) → GPU inference (30-100ms) → audio encoding (5-10ms) → network delivery (10-50ms)

**Interviewer follow-up**: "Your system chunks at sentence boundaries. An AI agent generates a long, complex sentence with 3 clauses. The sentence takes 2 seconds to generate from the LLM. Your TTS system waits for the full sentence before starting synthesis. The user perceives a 2-second pause. How do you fix this?"

**Interviewer follow-up**: "Two consecutive audio chunks have slightly different prosody at the boundary — the pitch drops unnaturally at the end of chunk 1 and resets at the beginning of chunk 2. This is audible as a 'glitch.' How do you handle chunk boundary artifacts?"

### 3. GPU Resource Management and Scheduling

Think about: Each synthesis session requires GPU compute. With 50,000 concurrent sessions and ~2,000 GPUs, you're running ~25 sessions per GPU. Unlike LLM inference, TTS models are smaller but generate output continuously for the session duration.

Consider:
- Session scheduling: how do you allocate sessions to GPUs? (Round-robin, least-loaded, voice-model-affinity)
- Model loading: base TTS model + voice embedding per session. Can multiple sessions share the same loaded model?
- GPU memory: the model weights are shared; per-session state (mel-spectrogram buffer, vocoder state) is small (~10-50MB per session)
- Session lifecycle: session starts (allocate), active synthesis (compute), idle (waiting for next text), session ends (deallocate)
- Batch inference: can you batch mel-spectrogram generation across multiple sessions? (Different text lengths make batching harder than LLM batching)

**Interviewer follow-up**: "You're running 25 concurrent sessions on one GPU. 20 sessions are idle (waiting for the next text chunk from the LLM), and 5 are actively generating audio. The GPU utilization is only 20%. How do you improve this? Can you apply continuous-batching ideas from LLM serving?"

**Interviewer follow-up**: "A GPU is serving 25 sessions. 5 sessions suddenly all need synthesis simultaneously (their LLMs all finished generating at the same time). The GPU can't handle all 5 within the latency budget. How do you handle this burst?"

### 4. Voice Cloning and Speaker Embedding Management

Think about: Voice cloning creates a custom voice from a short audio sample. The cloned voice is represented as a speaker embedding — a vector that conditions the TTS model to produce speech in that voice.

Consider:
- Voice cloning pipeline: user uploads audio → speaker encoder extracts embedding → embedding stored for future use
- Speaker embedding storage: 500K cloned voices × ~2KB per embedding = ~1GB total (easily cached)
- Embedding quality: more reference audio = better cloning. How do you handle low-quality input (noisy audio, short samples)?
- Voice warming: can you pre-load popular voice embeddings onto GPUs to avoid per-request loading?
- Fine-tuned voices vs. zero-shot cloning: fine-tuning the model on a voice produces higher quality but takes minutes/hours; zero-shot cloning uses a speaker encoder for instant cloning with lower quality

**Interviewer follow-up**: "A customer creates a voice clone and uses it for 100,000 API calls per day. Another customer creates a clone and uses it once. How does your system treat these differently? Should you pre-compute anything for the high-volume customer?"

**Interviewer follow-up**: "A user uploads a 10-second reference audio clip for voice cloning, but the audio has significant background noise, music, and overlapping speakers. Your speaker encoder extracts an embedding, but the cloned voice sounds robotic and distorted. How do you detect low-quality reference audio before embedding extraction, and what feedback do you give the user? At what quality threshold do you reject the sample entirely?"

### 5. Audio Transport and Client Integration

Think about: Generated audio must be delivered to the client in real-time. The transport must handle network jitter, compression, and synchronization.

Consider:
- WebSocket for streaming: bidirectional (text in, audio out) on a single connection
- Audio encoding: raw PCM (low latency, high bandwidth), Opus (good compression, low latency, ~12KB/sec at 24KHz), MP3 (wide compatibility, higher latency for encoding)
- Jitter buffer: the client buffers 50-200ms of audio before starting playback to smooth out network jitter
- Backpressure: if the client can't consume audio fast enough (slow network), how does the server handle the backlog?
- WebRTC vs. WebSocket: WebRTC provides built-in jitter buffering, echo cancellation, and UDP transport (lower latency) but is more complex to implement

**Interviewer follow-up**: "Your WebSocket connection drops for 500ms during an active synthesis session. The server has generated 500ms of audio that the client hasn't received. When the connection recovers, do you send the buffered audio (causing a burst of fast audio)? Skip it (causing a gap)? Resume from the current position? What does the user hear in each case?"

**Interviewer follow-up**: "A client is on a mobile network with highly variable bandwidth — swinging between 500Kbps and 5Mbps. Your Opus stream is encoded at a fixed 96Kbps. During bandwidth dips, packets are lost and the jitter buffer drains. How do you implement adaptive bitrate for audio streaming? Can you dynamically switch between Opus quality levels mid-stream without an audible artifact?"

### 6. Multi-Tenancy, Rate Limiting, and Cost Management

Think about: The platform serves many customers, from indie developers making a few API calls to enterprise customers processing millions of minutes per month. How do you manage resources and costs?

Consider:
- Per-customer rate limiting: max concurrent sessions, max audio minutes per billing period
- Priority tiers: enterprise customers get dedicated GPU capacity; free-tier users share a pool
- Cost per audio minute: GPU cost / audio minutes generated = cost floor; pricing must exceed this
- Abuse prevention: detect and block attempts to clone voices without authorization
- Usage metering: track audio minutes per customer per voice for billing

**Interviewer follow-up**: "Your GPU cost is $4/hr (H100). One GPU serves 25 concurrent sessions, each generating audio in real-time. In one hour, 25 sessions × 60 minutes = 1,500 audio minutes. Your GPU cost per audio minute is $4/1500 = $0.0027. Your pricing is $0.015/minute (5.6x markup). A customer discovers that by sending very long texts, they can monopolize a GPU session, bringing their effective cost down. How do you prevent this?"

**Interviewer follow-up**: "An enterprise customer has paid for a dedicated GPU pool with guaranteed capacity for 500 concurrent sessions. During off-peak hours, they're only using 50 sessions — 90% of their reserved GPUs are idle. Meanwhile, your shared pool is overloaded. Can you safely lend the idle dedicated capacity to the shared pool without violating the enterprise customer's SLA if they suddenly ramp up to 500 sessions?"

## Key Trade-offs

The non-obvious decisions where reasonable engineers disagree:

1. **Sentence-level chunking vs. sub-sentence streaming** — Sentence-level produces better prosody (the model sees the full sentence for intonation planning) but adds latency (wait for sentence boundary). Sub-sentence streaming (generate from partial phrases) reduces TTFA but can produce unnatural prosody at phrase boundaries. The best systems use a hybrid: stream at clause boundaries (commas, conjunctions) with prosody prediction for the unfinished sentence.

2. **Autoregressive vs. non-autoregressive TTS models** — Autoregressive models (Tortoise, XTTS) produce natural-sounding speech but are slow (each spectrogram frame depends on the previous one). Non-autoregressive models (VITS, Matcha-TTS, Voicebox) generate in parallel — 10-100x faster — but historically had lower quality. By 2025-2026, non-autoregressive models have largely closed the quality gap, making them the default for real-time applications.

3. **CPU vocoder vs. GPU vocoder** — The vocoder (mel-spectrogram → waveform) can run on CPU (HiFi-GAN variants) or GPU. CPU vocoders free GPU memory for the acoustic model and scale cheaply. GPU vocoders are faster and produce higher quality. For a real-time platform at 50K concurrent sessions, CPU vocoders reduce GPU requirements by 20-30%.

4. **Zero-shot voice cloning vs. fine-tuned voices** — Zero-shot cloning (extract speaker embedding from reference audio, condition the model) is instant but produces lower-fidelity voice matches. Fine-tuning the model on minutes of audio produces near-perfect voice clones but takes 15-60 minutes of GPU compute. The practical choice: zero-shot for most users, optional fine-tuning as a premium feature.

5. **WebSocket vs. WebRTC for audio delivery** — WebSocket over TCP is simpler to implement and works through firewalls/proxies. WebRTC over UDP provides lower latency, built-in jitter buffering, and handles network degradation more gracefully. For conversational AI agents (where sub-200ms latency matters), WebRTC is worth the complexity. For content creation (audiobook generation), WebSocket is sufficient.

## Evaluation Rubric

What a strong answer addresses:

- [ ] Describes the TTS inference pipeline stages (text processing → acoustic model → vocoder) with latency per stage
- [ ] Designs a streaming architecture with specific chunk strategy and boundary artifact mitigation
- [ ] Addresses GPU resource management for 50K concurrent sessions across 2K GPUs
- [ ] Calculates GPU memory budget per session and max sessions per GPU
- [ ] Discusses voice cloning architecture (speaker embedding extraction, storage, conditioning)
- [ ] Designs the audio transport layer with codec selection and jitter buffer strategy
- [ ] Addresses the latency budget breakdown: chunk accumulation + GPU inference + encoding + network
- [ ] Handles multi-tenancy with rate limiting and priority tiers
- [ ] Considers audio quality metrics (MOS score) and how architecture decisions affect quality
- [ ] Discusses cost per audio minute and GPU utilization optimization

## Key Insights

<details>
<summary>Click to reveal after attempting the exercise</summary>

1. **The latency budget for conversational voice AI is brutally tight — every millisecond matters.** In a voice AI agent scenario, the pipeline is: user speaks → ASR (200-500ms) → LLM generates text (500-2000ms for TTFT + streaming) → TTS generates audio (300-500ms TTFA). Total end-to-end: 1-3 seconds. Human conversational turn-taking is 200-500ms. To feel natural, you need to optimize every component. TTS latency is the most controllable: by streaming audio generation as LLM tokens arrive (pipelining), you can overlap TTS generation with LLM generation, effectively hiding TTS latency behind LLM streaming. The first audio byte plays while the LLM is still generating the rest of the response.
   - *Pattern Tags*: [[../../part_3_building_blocks/07_building_blocks/05_api_design|API Design (streaming/pipelining)]], [[../../part_2_modern_systems/05_ai_ml_systems/03_inference_serving/inference_serving|Inference Serving (TTFT optimization)]], Real-time Updates

2. **TTS GPU scheduling is the inverse of LLM scheduling — many small, continuous jobs instead of few large, bursty ones.** An LLM inference request is one large prefill + many decode steps. A TTS session is many small chunk inferences over the session duration (30 seconds to 5 minutes), with idle gaps between chunks. GPU utilization comes from multiplexing many sessions, not batching within a session. The scheduling challenge: TTS sessions are long-lived (seconds to minutes) but intermittently active. Continuous batching from LLM serving doesn't directly apply because TTS chunks have variable length and arrive unpredictably. The analog is more like a real-time audio mixer — multiplexing many streams onto shared hardware.
   - *Pattern Tags*: [[../../part_3_building_blocks/07_building_blocks/01_load_balancing|Load Balancing (session affinity)]], [[../../part_2_modern_systems/05_ai_ml_systems/03_inference_serving/inference_serving|Inference Serving (scheduling)]], Dealing with Contention

3. **Speaker embeddings are tiny (2-4KB) but their impact on routing is significant — voice-affinity routing reduces GPU memory churn.** Loading a voice embedding onto a GPU is fast (~microseconds), but if every request uses a different voice, the GPU cache for voice embeddings thrashes. Routing requests for the same voice to the same GPU (voice affinity) keeps the embedding warm and can pre-compute voice-specific caches (e.g., attention patterns that are voice-dependent). This is analogous to KV-cache-aware routing in LLM inference — the voice embedding is the "system prompt" of TTS.
   - *Pattern Tags*: [[../../part_3_building_blocks/07_building_blocks/01_load_balancing|Load Balancing (affinity routing)]], [[../../part_3_building_blocks/07_building_blocks/02_caching|Caching (embedding caching)]], Scaling Reads

4. **Audio chunk boundary artifacts are the "uncanny valley" of streaming TTS — they break naturalness more than slightly lower quality.** When you generate audio for "Hello, how are" and then separately for "you doing today?", the prosody (intonation, rhythm, energy) at the boundary can be discontinuous. Solutions: (a) generate overlapping chunks and crossfade (50-100ms overlap), (b) condition each chunk's generation on the mel-spectrogram ending of the previous chunk (context carryover), (c) use a lookahead buffer — delay output by 200ms to accumulate enough text for prosody planning. Option (c) is most effective: the model can plan intonation for the full phrase, not just the available fragment.
   - *Pattern Tags*: [[../../part_3_building_blocks/07_building_blocks/05_api_design|API Design (chunked streaming)]], Real-time Updates

5. **CPU vocoders are the practical scalability unlock for TTS platforms.** The vocoder (mel-spectrogram → waveform) is the final stage and can be 30-50% of total inference compute. Modern efficient vocoders (HiFi-GAN variants, iSTFT-based) can run on CPU at real-time speed (or faster) for a single stream. At 50K concurrent sessions, offloading vocoding to CPU saves 10,000-15,000 GPU-equivalent compute units. The trade-off: CPU vocoding has slightly higher latency per chunk (~20-30ms vs. ~5ms on GPU) and marginally lower audio quality at extreme sample rates. For 24KHz output (most voice applications), the quality difference is inaudible.
   - *Pattern Tags*: [[../../part_2_modern_systems/05_ai_ml_systems/01_gpu_fundamentals/gpu_fundamentals|GPU Fundamentals (compute offloading)]], [[../../part_3_building_blocks/07_building_blocks/01_load_balancing|Load Balancing (heterogeneous compute)]], Scaling Reads

6. **Voice cloning abuse prevention is a first-class product and engineering concern.** The ability to generate speech in anyone's voice creates risks: unauthorized impersonation, fraud (fake voice authorization for banks), deepfake content. Engineering mitigations: (a) require consent verification during voice cloning (proof of voice ownership), (b) embed inaudible watermarks in generated audio (for forensic detection), (c) rate-limit cloning to prevent bulk voice harvesting, (d) maintain a blocklist of known protected voices (public figures). This isn't optional — it's increasingly mandated by regulation (EU AI Act) and affects platform architecture (watermarking adds a pipeline stage, consent verification adds a workflow).
   - *Pattern Tags*: [[../../part_3_building_blocks/07_building_blocks/08_rate_limiting|Rate Limiting (abuse prevention)]], [[../../part_3_building_blocks/07_building_blocks/05_api_design|API Design (safety)]], Multi-Step Processes

</details>

## Connections

- **Theory modules**:
  - [[../../part_2_modern_systems/05_ai_ml_systems/03_inference_serving/inference_serving|Inference Serving]] — GPU scheduling, batching strategies, model serving architecture
  - [[../../part_2_modern_systems/05_ai_ml_systems/01_gpu_fundamentals/gpu_fundamentals|GPU Fundamentals]] — memory hierarchy, compute vs. bandwidth, GPU utilization
  - [[../../part_1_foundations/02_networking/02_transport/transport|Transport]] — WebSocket/WebRTC for audio streaming, UDP vs. TCP for real-time media
  - [[../../part_1_foundations/01_operating_systems/03_concurrency/concurrency|Concurrency]] — multiplexing 25 concurrent sessions on one GPU, real-time scheduling
- **Building blocks**:
  - [[../../part_3_building_blocks/07_building_blocks/01_load_balancing|Load Balancing]] — voice-affinity routing, GPU load balancing
  - [[../../part_3_building_blocks/07_building_blocks/05_api_design|API Design]] — WebSocket streaming API, REST for batch synthesis
  - [[../../part_3_building_blocks/07_building_blocks/08_rate_limiting|Rate Limiting]] — per-customer session limits, abuse prevention
  - [[../../part_3_building_blocks/07_building_blocks/09_blob_storage|Blob Storage]] — voice model storage, reference audio storage
- **Related exercises**:
  - [[07_llm_inference_platform|Design: LLM Inference Platform]] — shared GPU resource management and scheduling challenges
  - [[08_rag_enterprise_search|Design: RAG Enterprise Search]] — the text generation upstream of TTS in a voice AI agent pipeline
  - [[16_video_transcoding|Design: Video Transcoding Pipeline]] — similar media processing pipeline with GPU acceleration
- **systems-forge modules**:
  - Queues / ring buffers — audio jitter buffers, chunk output queues
  - Hash maps — voice embedding cache, session registry
