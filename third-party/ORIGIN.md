# Model-neutral code-production adaptation

Adapted 2026-11-09 from Dracowyn/ai-music-video-skill at
`3d76b56945bb450e56fe79e4562498eb7558eb28`, preserving the existing local
`references/cases/dsh-pv-tui-code-mv.md` case and all license/credit notices.

The entry workflow, route guide, collaboration guide and character template were rewritten for
any current-client coding agent with local code rendering. Other templates, code-animation and
lyric-alignment guidance, and script documentation were updated to apply the same default.
`references/runtime-compatibility.md` defines the host/model boundaries; `agents/openai.yaml`
provides display metadata. Requirements comments mark acoustic inference as opt-in.

No executable Python script or JSON schema was changed. Existing script arguments, outputs and
return codes remain compatible. Historical generation-service references and case evidence are
retained as historical material, not default instructions or runtime dependencies.

This skill supplies analysis, shot-resolution and inspection tools, not a complete video engine.
The coding agent builds or reuses a renderer in the user's project. No fixed automatic renderer,
new production API, paid generation call, or model download was added.

Private standalone packaging: upstream LICENSE and CREDITS.md were moved byte-identically into this directory. Their references to CREDITS.md still resolve here.
The root README and shared installer describe the personal maintained distribution. Source annotations and case attribution remain retained.
