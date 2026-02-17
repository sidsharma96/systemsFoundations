# Part 5: Estimation

Back-of-envelope estimation grounds system design in reality. Every architectural decision --- single server vs distributed, SQL vs NoSQL, CDN vs origin-serving --- depends on knowing the order of magnitude of your traffic, storage, and compute requirements.

This part provides:
1. **A structured methodology** for estimation (define → identify variables → calculate → sanity check)
2. **Reference numbers** every engineer should know (latency, throughput, GPU specs, cloud costs)
3. **17 practice drills** with detailed walk-throughs

## Module Map

| Module | Content | Purpose |
|--------|---------|---------|
| [[11_estimation/estimation\|Estimation Methodology]] | 4-step method, common mistakes, patterns | Learn HOW to estimate |
| [[11_estimation/reference_numbers\|Reference Numbers]] | Latency, throughput, GPU, storage/cost tables | The NUMBERS to use |
| [[11_estimation/availability\|Measuring Availability]] | Nines, SLOs, compound availability | Availability math |
| [[11_estimation/exercises/estimation_drills\|Estimation Drills]] | 17 practice problems with walk-throughs | PRACTICE estimation |

## How to Use This Part

1. **Read the methodology** to understand the 4-step approach
2. **Study the reference numbers** until you can recall key figures (±2×) from memory
3. **Work through the drills** on paper (cover the solutions, set a 3-5 minute timer per drill)
4. **Apply estimation** at the start of every design exercise in [[../part_4_design_practice/08_high_level_design/high_level_design|Part 4]]

## Connections

- **[[../part_4_design_practice/08_high_level_design/high_level_design|Part 4 — Design Practice]]** --- every design exercise starts with estimation
- **[[../part_2_modern_systems/05_ai_ml_systems/03_inference_serving/inference_serving|Module 05.03 — Inference Serving]]** --- GPU capacity planning
- **[[../part_2_modern_systems/06_observability_operations/01_monitoring_metrics/monitoring_metrics|Module 06.01 — Monitoring & Metrics]]** --- estimation numbers become SLO targets
