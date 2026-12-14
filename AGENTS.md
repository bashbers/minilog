# Delivery workflow

Follow the canonical [delivery procedure](docs/DELIVERY.md) for owner authorization, validated task graph/capabilities, pinned base, same-task exact-SHA review, publication, native checks, merge and recovery. Dashboard defaults are not owner authorization. Do not push before independent review unless the explicitly approved hosted-only lane applies and the active runtime permits it; never bypass a native write gate.

Do not change global Hermes sources, another profile, repository settings/protections, credentials, or CI privileges. Never force-push, bypass protection, or put secrets in PR code.
