CRA engine contract
The external CRA engine receives `agent_inputs/engine_request.json` and this task
prompt. Preserve its own cohort, feature-extraction and assembly prompts, tool
calls, stage decisions and outputs below `outputs/cra/`. Record its implementation
revision and effective settings there. Finish by materializing the benchmark
submission at `outputs/final_cohort.csv`. The campaign's evaluator runs afterwards.
