# Start a harness task

Create durable task state for the current objective. Do not implement yet unless the user already authorized implementation.

1. Classify the request: mechanical, bug, feature, refactor, performance, concurrency, investigation, review, or research.
2. If the request is investigation, explanation, review, or research, pass `--investigate` so writes are not authorized.
3. Run:

```bash
cursor-hub task start --objective "<objective>" --class <class> [--investigate] [--accept "<criterion>"]
```

4. Record the task id. Continue the appropriate methodology without waiting for another slash command.
5. Use `cursor-hub verify --task <id>` for evidence. Use `cursor-hub task evaluate <id>` before claiming readiness.
